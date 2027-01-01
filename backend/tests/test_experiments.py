import asyncio
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from synthetic_auth import login, private_settings

from risklens.api import create_app
from risklens.experiments import dispatcher, lifecycle, tasks
from risklens.experiments.catalog import Catalog
from risklens.storage.connection import database
from risklens.storage.jobs_v1 import jobs
from risklens.storage.schema_v1 import runs

pytestmark = pytest.mark.usefixtures("postgres")


def submit() -> str:
    return lifecycle.submit(uuid4().hex, "test", Catalog().default)


def read(run_id: str) -> sa.Row:
    with database().connect() as conn:
        return conn.execute(sa.select(jobs).filter_by(run_id=run_id)).one()


def elapsed(run_id: str, field: str) -> None:
    with database("migrator").begin() as conn:
        conn.execute(
            jobs.update()
            .filter_by(run_id=run_id)
            .values({field: sa.func.now() - timedelta(seconds=1)})
        )


def test_owner_deduplication_and_cancellation() -> None:
    async def check() -> None:
        app = create_app(private_settings())
        transport = httpx.ASGITransport(app=app)
        url = "/api/experiments"
        headers = {"Idempotency-Key": "same-request"}
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://test") as a,
            httpx.AsyncClient(transport=transport, base_url="http://test") as b,
        ):
            login(a)
            params = (await a.get("/api/catalog")).json()["default"]
            assert (await b.post(url, json=params, headers=headers)).status_code == 401
            login(b)
            bad = await a.post(
                url, json=params | {"snapshot_month": "201112"}, headers=headers
            )
            assert bad.status_code == 422
            assert (await a.get(url)).json() == []
            defaultless = {
                k: v
                for k, v in params.items()
                if k in ("dataset_version", "snapshot_month")
            }
            first, second = await asyncio.gather(
                a.post(url, json=params, headers=headers),
                a.post(url, json=defaultless, headers=headers),
            )
            assert first.status_code == second.status_code == 202
            assert first.json() == second.json()
            assert (
                await a.post(url, json=params | {"dpd": 60}, headers=headers)
            ).status_code == 409
            other = (await b.post(url, json=params, headers=headers)).json()
            assert other["run_id"] != first.json()["run_id"]
            path = first.json()["status_url"]
            assert (await b.get(path)).status_code == 404
            assert (await b.post(path + "/cancel")).status_code == 404
            assert (await a.get(path)).json()["status"] == "queued"
            assert (await a.get(path)).json()["result_hash"] is None
            assert (await a.post(path + "/cancel")).json()["status"] == "cancelled"
            tasks.execute(first.json()["run_id"])
            assert (await a.post(path + "/cancel")).json()["status"] == "cancelled"
            run_id = other["run_id"]
            assert lifecycle.claim(run_id)
            assert (await b.post(other["status_url"] + "/cancel")).json()[
                "status"
            ] == "cancelled"
            with pytest.raises(lifecycle.LostLease):
                lifecycle.advance(run_id, 1, "cohort")
            assert len((await a.get(url)).json()) == 1
            with database().connect() as conn:
                assert not conn.scalar(
                    sa.select(runs.c.run_id).where(
                        runs.c.run_id.in_([run_id, first.json()["run_id"]])
                    )
                )

    asyncio.run(check())


def test_completed_private_results_excluded_from_dashboard() -> None:
    async def check() -> None:
        transport = httpx.ASGITransport(app=create_app(private_settings()))
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
            httpx.AsyncClient(transport=transport, base_url="http://test") as other,
        ):
            login(client)
            login(other)
            catalog = (await client.get("/api/catalog")).json()
            params = catalog["default"] | {"min_active": 50}
            await other.get("/api/catalog")
            accepted = (
                await client.post(
                    "/api/experiments",
                    json=params,
                    headers={"Idempotency-Key": "published"},
                )
            ).json()
            run_id = accepted["run_id"]
            path = accepted["status_url"]
            tasks.execute(run_id)
            tasks.execute(run_id)
            body = (await client.get(path)).json()
            assert body["attempts"] == 1 and body["status"] == "completed"
            assert body["release"] == catalog["release"]
            assert body["result_hash"] and body["parameters"] == params
            portfolios = f"/api/runs/{run_id}/portfolios"
            page = (await client.get(portfolios)).raise_for_status().json()
            assert page["context"]["experiment"] is True
            assert page["context"]["min_active"] == params["min_active"]
            detail = portfolios + "/" + page["items"][0]["portfolio_id"]
            assert (await client.get(detail)).status_code == 200
            assert (await other.get(portfolios)).status_code == 404
            comparison = f"/api/runs/{run_id}/compare"
            assert (await other.get(comparison)).status_code == 404
            curves = (await client.get(comparison)).raise_for_status().json()
            assert curves["context"] == page["context"]
            quality = f"/api/runs/{run_id}/quality"
            assert (await other.get(quality)).status_code == 404
            evidence = (await client.get(quality)).raise_for_status().json()
            assert evidence["context"] == page["context"]
            assert evidence["origin"] == "publication"
            assert len(curves["methods"]) == 4
            choices = (await client.get(detail + "/loans")).raise_for_status().json()
            loan = f"/api/runs/{run_id}/loans/" + choices[0]["loan_id"]
            assert (await client.get(loan)).raise_for_status().json()[
                "run_id"
            ] == run_id
            assert (await other.get(detail + "/loans")).status_code == 404
            assert (await other.get(loan)).status_code == 404
            assert (await other.get(detail)).status_code == 404
            presets = (await other.get("/api/demo/presets")).json()
            assert len(presets) == 3 and run_id not in str(presets)
            assert len(body["summaries"]) == 4
            assert set(body["progress"].values()) == {100}
            assert (await client.post(path + "/cancel")).status_code == 409
            assert (await other.get(path)).status_code == 404
            assert (await other.get("/api/experiments")).json() == []
            assert (
                await other.get(f"/api/demo/runs/{run_id}/outcomes")
            ).status_code == 404
            assert len((await other.get("/api/demo/runs")).json()) == 3

    asyncio.run(check())


def test_failure_is_durable_and_publication_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = submit()
    original = tasks.publish_synthetic

    def fail_after_writes(*args, **kwargs) -> None:
        original(*args, **kwargs)
        raise RuntimeError("private error text")

    monkeypatch.setattr(tasks, "publish_synthetic", fail_after_writes)
    with pytest.raises(RuntimeError, match="^Experiment computation failed$"):
        tasks.execute(run_id)
    assert read(run_id).status == "failed"
    assert read(run_id).failure == "computation_failed"
    with database().connect() as conn:
        assert conn.scalar(sa.select(runs.c.run_id).filter_by(run_id=run_id)) is None


def test_interrupted_worker_and_stale_attempt() -> None:
    run_id = submit()
    assert lifecycle.claim(run_id).attempts == 1
    elapsed(run_id, "lease_until")
    assert lifecycle.reserve() == run_id
    assert lifecycle.claim(run_id).attempts == 2
    with pytest.raises(lifecycle.LostLease):
        lifecycle.advance(run_id, 1, "ranking")
    elapsed(run_id, "lease_until")
    lifecycle.reserve()
    assert read(run_id).failure == "worker_interrupted"


def test_dispatch_outage_is_bounded_and_messages_only_contain_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run_id = submit()

    def broken(*, args: list[str], expires: int, retry: bool) -> None:
        assert args == [run_id] and expires == 60 and not retry
        raise ConnectionError

    monkeypatch.setattr(dispatcher.execute, "apply_async", broken)
    for _ in range(lifecycle.MAX_DELIVERIES):
        elapsed(run_id, "next_delivery")
        with pytest.raises(ConnectionError):
            dispatcher.dispatch_once()
    elapsed(run_id, "next_delivery")
    lifecycle.reserve()
    assert read(run_id).failure == "delivery_exhausted"


def test_deadline_expires_even_without_dispatcher() -> None:
    run_id = submit()
    lifecycle.claim(run_id)
    elapsed(run_id, "expires_at")
    with database().begin() as conn:
        lifecycle.expire(conn)
    assert read(run_id).status == "failed"
    assert read(run_id).failure == "deadline_exceeded"
