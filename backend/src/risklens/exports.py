"""Authorize every source run again on every download, including cached bytes."""

from hashlib import sha256

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response

from .portfolios import PortfolioContext, _context
from .reports import HistoryComparison, differences
from .storage.connection import database
from .storage.exports import Artifact, bundle, files, project

HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
MEDIA = {"csv": "text/csv", "json": "application/json", "pdf": "application/pdf"}


def export_router(enabled: bool) -> APIRouter:
    router = APIRouter(tags=["Run history"])

    def authorize(
        conn: sa.Connection, request: Request, run_id: str, compare: str | None
    ) -> list[PortfolioContext]:
        a = _context(conn, request, run_id, enabled)
        if compare is None:
            return [a]
        b = _context(conn, request, compare, enabled)
        if a.run_id == b.run_id or a.experiment != b.experiment:
            raise HTTPException(422, "Choose distinct runs from the same history")
        return [a, b]

    @router.get("/api/runs/{run_id}/history-comparison")
    def comparison(
        run_id: str, compare: str, request: Request, response: Response
    ) -> HistoryComparison:
        response.headers.update(HEADERS)
        with database().connect() as conn:
            a, b = authorize(conn, request, run_id, compare)
            return differences(project(conn, a)[0], project(conn, b)[0])

    @router.get("/api/runs/{run_id}/exports")
    @router.post("/api/runs/{run_id}/exports")
    def prepare(
        run_id: str, request: Request, response: Response, compare: str | None = None
    ) -> list[Artifact]:
        response.headers.update(HEADERS)
        with database().begin() as conn:
            contexts = authorize(conn, request, run_id, compare)
            # Public presets always resolve writer-prebuilt files, even in development.
            result = bundle(
                conn,
                contexts,
                build=enabled and contexts[0].experiment and request.method == "POST",
            )
            if len(result) != 3:
                raise HTTPException(404, "No published exports")
            return result

    @router.get(
        "/api/artifacts/{artifact_id}",
        response_class=Response,
        responses={
            200: {
                "content": {
                    value: {"schema": {"type": "string", "format": "binary"}}
                    for value in MEDIA.values()
                }
            }
        },
    )
    def download(artifact_id: str, request: Request) -> Response:
        missing = HTTPException(404, "Artifact unavailable")
        c = files.c
        with database().connect() as conn:
            row = conn.execute(
                sa.select(
                    c.run_id,
                    c.snapshot_month,
                    c.other_id,
                    c.other_month,
                    c.prebuilt,
                    c.kind,
                    c.checksum,
                ).where(c.artifact_id == artifact_id)
            ).one_or_none()
            if row is None or (not enabled and not row.prebuilt):
                raise missing
            try:
                contexts = authorize(conn, request, row.run_id, row.other_id)
            except HTTPException:
                raise missing from None
            if (
                row.prebuilt == contexts[0].experiment
                or contexts[0].snapshot_month != row.snapshot_month
                or len(contexts) == 2
                and contexts[1].snapshot_month != row.other_month
            ):
                raise missing
            content = bytes(
                conn.scalar(sa.select(c.payload).where(c.artifact_id == artifact_id))
            )
            if sha256(content).hexdigest() != row.checksum:
                raise HTTPException(409, "Artifact integrity check failed")
        filename = f"mortgage-portfolio-signals-{artifact_id}.{row.kind}"
        headers = dict(HEADERS)
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
        return Response(content, media_type=MEDIA[row.kind], headers=headers)

    return router
