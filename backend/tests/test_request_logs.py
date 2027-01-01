import asyncio
import json

import httpx
import pytest
from synthetic_auth import login, private_settings

from risklens.api import create_app
from risklens.experiments.catalog import Catalog
from risklens.security import request_event


@pytest.mark.parametrize(
    ("status", "value", "expected"),
    [
        (200, "a" * 64, "a" * 64),
        (202, "b" * 32, "b" * 32),
        (404, "a" * 64, None),
        (200, "fictional-loan", None),
        (200, "a" * 32 + "\n", None),
        (403, None, None),
    ],
)
def test_event_allowlist(status, value, expected):
    assert json.loads(request_event("test", status, 1_234_000, value)) == {
        "event": "http_request",
        "request_id": "test",
        "elapsed_ms": 1.234,
        "status": status,
        "run_id": expected,
    }


@pytest.mark.usefixtures("postgres")
def test_correlate_submission_and_status_without_request_data(caplog):
    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(private_settings())),
            base_url="http://test",
        ) as client:
            login(client)
            client.headers["X-Request-ID"] = "fictional-client-value"
            first = await client.post(
                "/api/experiments",
                headers={"Idempotency-Key": "fictional-key"},
                json=Catalog().default.model_dump(),
            )
            assert first.status_code == 202
            path = first.json()["status_url"]
            read = await client.get(path + "?loan=fictional-loan")
            cancel = await client.post(path + "/cancel")
            assert read.status_code == cancel.status_code == 200
            records = [
                json.loads(r.message)
                for r in caplog.records
                if r.name == "risklens.requests"
            ]
            assert [r["request_id"] for r in records] == [
                r.headers["x-request-id"] for r in (first, read, cancel)
            ]
            assert len({r["request_id"] for r in records}) == 3
            assert all(r["run_id"] == first.json()["run_id"] for r in records)
            assert all(r["elapsed_ms"] >= 0 for r in records)
            assert "fictional" not in caplog.text
            assert client.headers["X-CSRF-Token"] not in caplog.text

    asyncio.run(exercise())
