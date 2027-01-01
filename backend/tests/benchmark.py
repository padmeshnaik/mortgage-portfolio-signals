"""Bounded loopback measurement in a disposable, seeded test container."""

import json
import math
import os
import platform
import resource
import statistics
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException

WARM_REQUESTS = 20
ROUTE = "/api/demo/runs"


def read(path: str) -> bytes:
    # No proxy, DNS, redirect following, user-specified URL or persistent socket.
    client = HTTPConnection("127.0.0.1", 18765, timeout=2)
    try:
        client.request("GET", path)
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Unexpected status")
        body = response.read(1_000_001)
        if not body or len(body) > 1_000_000:
            raise ValueError("Unexpected response size")
        return body
    finally:
        client.close()


def percentile_ms(samples: list[float], probability: float) -> float | None:
    if not samples:
        return None
    return round(sorted(samples)[math.ceil(len(samples) * probability) - 1], 3)


def measure(server: subprocess.Popen) -> dict:
    deadline = time.monotonic() + 30
    for _ in range(75):
        if server.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError("API startup failed")
        try:
            if json.loads(read("/api/health")) == {"status": "ok"}:
                break
        except (OSError, HTTPException):
            time.sleep(0.2)
    else:
        raise RuntimeError("API startup timed out")
    warm = []
    cold = None
    expected = None
    failures = 0
    rows = portfolios = None
    for index in range(WARM_REQUESTS + 1):
        if time.monotonic() >= deadline:
            failures += WARM_REQUESTS + 1 - index
            break
        try:
            start = time.perf_counter_ns()
            body = read(ROUTE)
            elapsed = (time.perf_counter_ns() - start) / 1_000_000
            if expected is None:
                runs = json.loads(body)
                items = [item for run in runs for item in run["portfolios"]]
                if len(runs) != 3 or not all(len(r["selections"]) == 4 for r in runs):
                    raise ValueError("Unexpected synthetic demo")
                portfolios = len(items)
                rows = sum(item["loans"] for item in items)
                if rows < 1:
                    raise ValueError("Empty cohort")
                expected = body
            if body != expected:
                raise ValueError("Response changed")
            if index == 0:
                cold = round(elapsed, 3)
            else:
                warm.append(elapsed)
        except (OSError, HTTPException, ValueError, KeyError, TypeError):
            failures += 1
    return {
        "workload": "GET " + ROUTE,
        "seed": 42,
        "concurrency": 1,
        "loan_snapshot_rows": rows,
        "portfolio_snapshot_rows": portfolios,
        "cold_ms": cold,
        "warm_successes": len(warm),
        "warm_mean_ms": round(statistics.mean(warm), 3) if warm else None,
        "warm_p50_ms": percentile_ms(warm, 0.5),
        "warm_p95_ms": percentile_ms(warm, 0.95),
        "failures": failures,
        "python": platform.python_version(),
        "container_arch": platform.machine(),
        "containers": ["checks (Uvicorn + client)", "PostgreSQL 17", "Redis 7.4 idle"],
    }


def main() -> int:
    if (
        os.getenv("RISKLENS_DB_HOST") != "db-test"
        or os.getenv("RISKLENS_DB_NAME") != "risklens_test"
        or os.getenv("RISKLENS_MODE", "public") != "public"
    ):
        raise SystemExit("Only the isolated synthetic test stack is supported")
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "risklens.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            "18765",
            "--no-access-log",
            "--no-proxy-headers",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as server:
        try:
            report = measure(server)
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
    # Linux reports KiB for the only child, the single Uvicorn API process.
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    report["api_peak_rss_mib"] = round(peak / 1024, 2) if peak else None
    print(json.dumps(report, sort_keys=True))
    return int(report["failures"] != 0)


if __name__ == "__main__":
    sys.exit(main())
