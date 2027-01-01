"""Run explicitly after the isolated worker and private API pass readiness."""

import asyncio
from uuid import uuid4

import httpx
from synthetic_auth import login

METHODS = {"count_rate", "balance_rate", "behind_balance", "total_balance"}


async def exercise():
    async with (
        httpx.AsyncClient(base_url="http://test:8000", trust_env=False) as client,
        httpx.AsyncClient(base_url="http://test:8000", trust_env=False) as stranger,
    ):
        assert (await client.get("/api/catalog")).status_code == 401
        login(client)
        login(stranger)
        catalog = (await client.get("/api/catalog")).raise_for_status().json()
        config = catalog["default"]
        headers = {"Idempotency-Key": uuid4().hex}

        async def submit():
            result = await client.post("/api/experiments", headers=headers, json=config)
            assert result.status_code == 202
            return result.json()

        job = await submit()
        assert await submit() == job
        url = job["status_url"]
        assert url == "/api/experiments/" + job["run_id"]
        assert (await stranger.get(url)).status_code == 404
        assert (await stranger.post(url + "/cancel")).status_code == 404
        while True:
            row = (await client.get(url)).raise_for_status().json()
            assert row["run_id"] == job["run_id"]
            if row["status"] == "completed":
                break
            assert row["status"] in ("queued", "running")
            await asyncio.sleep(0.5)
        assert row["parameters"] == config
        assert row["result_hash"] and row["attempts"] == 1
        assert row["progress"] and set(row["progress"].values()) == {100}
        assert len(row["summaries"]) == 4
        assert {m["method"] for m in row["summaries"]} == METHODS
        assert (await client.get("/api/experiments")).json() == [row]


def test_live_worker():
    asyncio.run(asyncio.wait_for(exercise(), timeout=75))
