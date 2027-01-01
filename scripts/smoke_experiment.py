r"""From the repository root in Windows CMD, with the local API running:

docker compose --env-file .env exec -T api python - < scripts\smoke_experiment.py
"""

import argparse
import ipaddress
import json
import re
import sys
import time
import uuid
from http.client import HTTPException
from http.cookiejar import CookieJar
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPCookieProcessor,
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)

METHODS = {"count_rate", "balance_rate", "behind_balance", "total_balance"}


class NoRedirects(HTTPRedirectHandler):
    """Keep the session and every request on the validated loopback origin."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def loopback_origin(url: str) -> str:
    parsed = urlsplit(url)
    host = parsed.hostname
    if (
        parsed.scheme not in ("http", "https")
        or not host
        or parsed.username is not None
    ):
        raise ValueError("Use the loopback demo API.")
    if host != "localhost":
        address = ipaddress.ip_address(host)
        if not address.is_loopback or "%" in host:
            raise ValueError("Use the loopback demo API.")
        host = f"[{address}]" if address.version == 6 else str(address)
    port = f":{parsed.port}" if parsed.port is not None else ""
    return f"{parsed.scheme}://{host}{port}"


def smoke(base_url: str, timeout_seconds: int) -> str:
    origin = loopback_origin(base_url)
    session = build_opener(
        ProxyHandler({}), NoRedirects(), HTTPCookieProcessor(CookieJar())
    )

    def request(path: str, *, body: bytes | None = None, timeout: float = 10) -> dict:
        req = Request(origin + path, data=body, headers={"Accept": "application/json"})
        if body is not None:
            req.add_header("Content-Type", "application/json")
            req.add_header("Idempotency-Key", uuid.uuid4().hex)
        with session.open(req, timeout=timeout) as response:
            if response.status != (202 if body is not None else 200):
                raise ValueError(f"Unexpected HTTP status {response.status} for {path}")
            data = json.load(response)
        if not isinstance(data, dict):
            raise ValueError(f"Expected a JSON object from {path}")
        return data

    catalog = request("/api/catalog")
    config = catalog.get("default")
    if (
        catalog.get("mode") != "bounded_demo"
        or not isinstance(config, dict)
        or not config
    ):
        raise ValueError("Bounded demo catalog unavailable.")
    accepted = request("/api/experiments", body=json.dumps(config).encode())
    run_id = accepted.get("run_id")
    if not isinstance(run_id, str) or not re.fullmatch("[a-f0-9]{32}", run_id):
        raise ValueError("Invalid experiment run ID.")
    path = f"/api/experiments/{run_id}"
    if accepted.get("status_url") != path:
        raise ValueError("Invalid experiment status URL.")

    deadline = time.monotonic() + timeout_seconds
    while (remaining := deadline - time.monotonic()) > 0:
        run = request(path, timeout=min(10, remaining))
        if time.monotonic() >= deadline:
            break
        if run.get("run_id") != run_id:
            raise ValueError("Status belongs to another run.")
        status = run.get("status")
        if status == "completed":
            rows = run.get("summaries")
            if not (
                isinstance(rows, list)
                and len(rows) == len(METHODS)
                and all(
                    isinstance(row, dict) and isinstance(row.get("method"), str)
                    for row in rows
                )
                and {row["method"] for row in rows} == METHODS
            ):
                raise ValueError("Expected four distinct method summaries.")
            return run_id
        if status not in ("queued", "running"):
            raise ValueError(
                f"Experiment {run_id} ended with status {status}: {run.get('failure')}"
            )
        time.sleep(max(0, min(0.5, deadline - time.monotonic())))
    raise TimeoutError(f"Timed out waiting for {run_id}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Smoke-test a bounded Mortgage Portfolio Signals demo run."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--timeout-seconds", type=int, default=120, help="5-300 seconds"
    )
    args = parser.parse_args()
    if not 5 <= args.timeout_seconds <= 300:
        parser.error("--timeout-seconds must be between 5 and 300")
    try:
        run_id = smoke(args.base_url, args.timeout_seconds)
    except HTTPError as exc:
        print(f"Smoke test failed: HTTP {exc.code} {exc.reason}", file=sys.stderr)
        return 1
    except (OSError, ValueError, HTTPException) as exc:
        print(f"Smoke test failed: {exc}", file=sys.stderr)
        return 1
    print(f"Completed run ID {run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
