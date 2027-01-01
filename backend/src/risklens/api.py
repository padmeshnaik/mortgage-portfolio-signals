"""HTTP interface for Mortgage Portfolio Signals."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .access import Settings
from .backtests import backtest_router
from .compare import comparison_router
from .dashboard import demo_router
from .experiments.api import readiness, router
from .experiments.lifecycle import expire
from .exports import export_router
from .loans import loan_router
from .oidc import auth_router
from .portfolios import portfolio_router
from .quality import quality_router
from .security import Boundary
from .storage.connection import database


def sweep_deadlines() -> None:
    with database().begin() as conn:
        expire(conn)


async def deadline_watch() -> None:
    """Fallback while the private dispatcher is down, including idle histories."""
    while True:
        try:
            await asyncio.to_thread(sweep_deadlines)
        except Exception:
            logging.getLogger(__name__).warning("Deadline sweep unavailable")
        await asyncio.sleep(15)


def create_app(settings: Settings) -> FastAPI:
    # Request paths can include loan IDs, authorization codes or state.
    for name in (
        "uvicorn.access",
        "httpx",
        "httpcore",
        "httpx2",
        "httpcore2",
        "authlib",
    ):
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)
    docs = settings.development and not settings.private

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = asyncio.create_task(deadline_watch()) if settings.private else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(
        lifespan=lifespan,
        title="Mortgage Portfolio Signals",
        description=(
            "Mortgage Credit Risk Analytics Platform. Compare frozen portfolio "
            "rankings with subsequent disclosed losses on synthetic cohorts."
        ),
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
        redirect_slashes=False,
    )
    app.add_middleware(Boundary, settings=settings)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    enabled = settings.private

    @app.get("/api/ready")
    def ready() -> dict[str, str]:
        return readiness(enabled)

    @app.get("/api/admin/status")
    def admin_status(request: Request) -> dict[str, int]:
        principal = request.state.principal
        if not principal or principal.role != "admin":
            raise HTTPException(403, "Admin role required")
        return {
            "max_request_bytes": settings.max_request_bytes,
            "expensive_per_minute": settings.expensive_per_minute,
        }

    app.include_router(auth_router(settings))
    app.include_router(demo_router())
    app.include_router(router(enabled))
    app.include_router(portfolio_router(enabled))
    app.include_router(comparison_router(enabled))
    app.include_router(loan_router(enabled))
    app.include_router(quality_router(enabled))
    app.include_router(backtest_router(enabled))
    app.include_router(export_router(enabled))
    return app


app = create_app(Settings())
