"""Request policy applied before route dispatch or body parsing."""

import json
import logging
import re
import secrets
from collections import OrderedDict
from math import ceil
from threading import Lock
from time import monotonic, perf_counter_ns
from uuid import uuid4

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from .access import CALLBACK, SESSION, Settings, researcher

log = logging.getLogger("risklens.requests")
log.setLevel(logging.INFO)
if not log.hasHandlers():
    log.addHandler(logging.StreamHandler())


def request_event(
    request_id: str, status: int, elapsed_ns: int, run_id: str | None
) -> str:
    # Only successful, authorized routes may contribute a run identifier.
    # Never serialize the scope, path, query, headers, principal or exceptions.
    if not 200 <= status < 300 or not re.fullmatch(
        r"(?:[0-9a-f]{32}|[0-9a-f]{64})", run_id or ""
    ):
        run_id = None
    return json.dumps(
        {
            "event": "http_request",
            "request_id": request_id,
            "status": status,
            "elapsed_ms": round(elapsed_ns / 1_000_000, 3),
            "run_id": run_id,
        },
        separators=(",", ":"),
    )


OPEN = {"/api/health", "/api/ready", "/api/auth/login", CALLBACK, "/api/auth/session"}
READ = {"GET", "HEAD"}
ALLOWED_HEADERS = {"accept", "content-type", "x-csrf-token", "idempotency-key"}


class Limit:
    """Fixed one-minute windows, bounded per API process."""

    def __init__(self, maximum: int):
        self.maximum = maximum
        self.buckets: OrderedDict[str, tuple[int, int]] = OrderedDict()
        self.lock = Lock()

    def retry_after(self, key: str) -> int:
        with self.lock:
            instant = monotonic()
            minute = int(instant // 60)
            previous, count = self.buckets.get(key, (minute, 0))
            if minute != previous:
                count = 0
            if count >= self.maximum:
                return ceil(60 - instant % 60)
            self.buckets[key] = (minute, count + 1)
            self.buckets.move_to_end(key)
            if len(self.buckets) > 8192:
                self.buckets.popitem(last=False)
            return 0


class Boundary:
    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.config = settings
        self.limit = Limit(settings.expensive_per_minute)
        self.history = Limit(settings.expensive_per_minute)
        self.polling = Limit(settings.expensive_per_minute)
        self.origins = {settings.origin} if settings.origin else set()
        if settings.development and not settings.private:
            self.origins.update({"http://localhost:5173", "http://127.0.0.1:5173"})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = self.config
        request = Request(scope, receive)
        request_id = uuid4().hex
        start_ns = perf_counter_ns()
        status_code = 500
        origin = request.headers.get("origin")
        path = scope["path"]
        method = request.method
        started = False

        async def output(message):
            nonlocal started, status_code
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Cache-Control"] = "private, no-store"
                if origin in self.origins:
                    headers["Access-Control-Allow-Origin"] = origin
                    headers["Access-Control-Allow-Credentials"] = "true"
                    headers["Vary"] = "Origin"
                    headers["Access-Control-Expose-Headers"] = "Retry-After"
                status_code = message["status"]
            await send(message)

        async def reject(status: int, detail: str, wait: int = 0):
            headers = {"Retry-After": str(wait)} if wait else {}
            await JSONResponse(
                {"detail": detail, "request_id": request_id}, status, headers=headers
            )(scope, receive, output)

        try:
            if (
                len(request.headers.getlist("origin")) > 1
                or origin is not None
                and origin not in self.origins
            ):
                return await reject(403, "Origin denied")
            if method == "OPTIONS" and origin:
                requested = {
                    h.strip().lower()
                    for h in request.headers.get(
                        "access-control-request-headers", "accept"
                    ).split(",")
                }
                allowed = READ | ({"POST"} if settings.private else set())
                if (
                    request.headers.get("access-control-request-method") not in allowed
                    or not requested <= ALLOWED_HEADERS
                ):
                    return await reject(403, "Preflight denied")
                response = Response(
                    status_code=204,
                    headers={
                        "Access-Control-Allow-Methods": ", ".join(sorted(allowed)),
                        "Access-Control-Allow-Headers": ", ".join(
                            sorted(ALLOWED_HEADERS)
                        ),
                    },
                )
                return await response(scope, receive, output)
            if method not in READ and (not settings.private or method != "POST"):
                return await reject(403, "Read-only API")
            if len(scope["query_string"]) > 8192:
                return await reject(414, "Query too large")
            length = request.headers.get("content-length", "0")
            if (
                not length.isdecimal()
                or len(length) > 9
                or len(request.headers.getlist("content-length")) > 1
                or int(length) > settings.max_request_bytes
            ):
                return await reject(413, "Request too large")
            if request.headers.get("content-encoding", "identity") != "identity":
                return await reject(415, "Unsupported encoding")

            user = None
            if settings.private and (path not in OPEN or path == "/api/auth/session"):
                user = await run_in_threadpool(
                    researcher, settings, request.cookies.get(SESSION, "")
                )
                if not user and path not in OPEN:
                    return await reject(401, "Sign in required")
            request.state.principal = user
            if method not in READ:
                if not user:
                    return await reject(401, "Sign in required")
                csrf = request.headers.get("x-csrf-token", "")
                if (
                    origin != settings.origin
                    or not csrf.isascii()
                    or not secrets.compare_digest(csrf, user.csrf)
                ):
                    return await reject(403, "CSRF validation failed")
                if user.role == "viewer" and path != "/api/auth/logout":
                    return await reject(403, "Analyst role required")
                if (
                    int(length) > 0
                    and request.headers.get("content-type", "").split(";")[0]
                    != "application/json"
                ):
                    return await reject(415, "JSON required")

            limiter = None
            if method in READ and user and path == "/api/experiments":
                limiter = self.history
            elif method in READ and user and path.startswith("/api/experiments/"):
                limiter = self.polling
            elif (method not in READ and path != "/api/auth/logout") or path.startswith(
                (
                    "/api/runs/",
                    "/api/artifacts/",
                    "/api/auth/login",
                    CALLBACK,
                    "/api/backtests",
                    "/api/quality/",
                    "/api/demo/",
                    "/api/ready",
                )
            ):
                limiter = self.limit
            if limiter:
                key = (
                    user.owner_hash
                    if user
                    else (request.client.host if request.client else "anonymous")
                )
                wait = limiter.retry_after(key)
                if wait:
                    return await reject(429, "Request limit reached", wait)

            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > settings.max_request_bytes:
                    return await reject(413, "Request too large")
            if body and (
                method in READ
                or request.headers.get("content-type", "").split(";")[0]
                != "application/json"
            ):
                return await reject(415, "Unexpected request body")
            sent = False

            async def buffered():
                nonlocal sent
                if sent:
                    return await receive()
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            await self.app(scope, buffered, output)
        except Exception:
            status_code = 500
            if not started:
                await reject(500, "Request failed")
        finally:
            run_id = getattr(request.state, "submitted_run_id", None)
            log.log(
                logging.ERROR if status_code >= 500 else logging.INFO,
                request_event(
                    request_id,
                    status_code,
                    perf_counter_ns() - start_ns,
                    run_id or request.path_params.get("run_id"),
                ),
            )
