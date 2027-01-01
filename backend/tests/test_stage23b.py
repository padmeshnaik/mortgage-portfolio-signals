"""Synthetic outage, ownership, throttling and view-boundary regressions."""

import asyncio
import os
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from redis import Redis
from synthetic_auth import login, private_settings

from risklens.access import SESSION, fingerprint
from risklens.api import Settings, create_app
from risklens.experiments import api, dispatcher, lifecycle, tasks
from risklens.experiments.catalog import Catalog
from risklens.storage.connection import database
from risklens.storage.jobs_v1 import jobs
from risklens.storage.schema_current import sessions
from risklens.storage.schema_v1 import runs

pytestmark = pytest.mark.usefixtures("postgres")
PATH = "/api/experiments"


def browser(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    )


async def submit(client):
    return (
        (
            await client.post(
                PATH,
                headers={"Idempotency-Key": uuid4().hex},
                json=Catalog().default.model_dump(),
            )
        )
        .raise_for_status()
        .json()
    )


def overdue(key):
    with database("migrator").begin() as conn:
        conn.execute(
            jobs.update()
            .filter_by(run_id=key)
            .values(expires_at=sa.func.now() - timedelta(seconds=1))
        )


@pytest.mark.parametrize("running", [False, True])
@pytest.mark.parametrize("listing", [False, True])
def test_expiry_without_dispatcher(running, listing):
    async def check():
        app = create_app(private_settings())
        async with browser(app) as client, browser(app) as other:
            login(client)
            login(other)
            job = await submit(client)
            key = job["run_id"]
            if running:
                assert lifecycle.claim(key)
                lifecycle.advance(key, 1, "cohort")
            overdue(key)
            assert (await other.get(job["status_url"])).status_code == 404
            response = (
                (await client.get(PATH if listing else job["status_url"]))
                .raise_for_status()
                .json()
            )
            row = response[0] if listing else response
            assert row["status"] == "failed" and row["failure"] == "deadline_exceeded"
            assert row["finished_at"] and row["progress"]["cohort"] == (
                100 if running else 0
            )
            tasks.execute(key)
            assert (await client.get(job["status_url"])).json() == row
            with database().connect() as conn:
                assert (
                    conn.scalar(sa.select(jobs.c.status).filter_by(run_id=key))
                    == "failed"
                )
                assert not conn.scalar(sa.select(runs.c.run_id).filter_by(run_id=key))

    asyncio.run(check())


@pytest.mark.parametrize("detail", [True, False])
def test_throttle_recovers_and_is_owner_scoped(monkeypatch, detail):
    clock = [90.0]
    monkeypatch.setattr("risklens.security.monotonic", lambda: clock[0])

    async def check():
        app = create_app(private_settings(expensive_per_minute=2))
        async with browser(app) as a, browser(app) as b, browser(app) as same:
            login(same, subject=login(a))
            login(b)
            target = PATH + ("/" + uuid4().hex if detail else "")
            expected = 404 if detail else 200
            for _ in range(2):
                assert (await a.get(target)).status_code == expected
            denied = await same.get(target)
            assert denied.status_code == 429 and denied.headers["retry-after"] == "30"
            assert (await b.get(target)).status_code == expected
            clock[0] += 30
            assert (await a.get(target)).status_code == expected

    asyncio.run(check())


def test_snapshot_sorting_excludes_outcomes():
    async def check():
        async with browser(create_app(Settings())) as client:
            demo = (await client.get("/api/demo/runs")).json()[0]
            path = "/api/runs/" + demo["run_id"] + "/portfolios"
            original = (await client.get(path + "?page_size=100")).json()
            for field in (
                "net_loss_cents",
                "coverage",
                "unknown_loans",
                "unknown_balance_cents",
            ):
                for view in ("", "&view=snapshot", "&view=ranks", "&view=invalid"):
                    assert (
                        await client.get(path + "?sort=" + field + view)
                    ).status_code == 422
                result = (
                    (
                        await client.get(
                            path + "?page_size=100&view=outcomes&sort=" + field
                        )
                    )
                    .raise_for_status()
                    .json()
                )
                assert result["context"] == original["context"]
                assert sorted(
                    result["items"], key=lambda r: r["portfolio_id"]
                ) == sorted(original["items"], key=lambda r: r["portfolio_id"])

    asyncio.run(check())


def test_changed_role_expired_session_and_saved_report():
    async def check():
        app = create_app(private_settings())
        async with browser(app) as c, browser(app) as outsider:
            subject = login(c, "admin")
            login(outsider, "admin")
            job = await submit(c)
            key = job["run_id"]
            tasks.execute(key)
            base = "/api/runs/" + key
            files = (await c.post(base + "/exports")).raise_for_status().json()
            report = "/api/artifacts/" + files[0]["artifact_id"]
            options = base + "/portfolios/AK_2007/loans"
            choice = (await c.get(options)).raise_for_status().json()[0]
            loan = base + "/loans/" + choice["loan_id"]
            for path in (report, loan, job["status_url"]):
                assert (await c.get(path)).status_code == 200
                assert (await outsider.get(path)).status_code == 404
            assert (await c.post("/api/auth/logout")).status_code == 204
            c.cookies.clear()
            login(c, "viewer", subject)
            assert (await c.get("/api/admin/status")).status_code == 403
            assert (await c.get(report)).status_code == 200
            assert (await c.get(loan)).status_code == 404
            assert (await c.post(base + "/exports")).status_code == 403
            with database("migrator").begin() as conn:
                conn.execute(
                    sessions.update()
                    .filter_by(digest=fingerprint(c.cookies.get(SESSION)))
                    .values(expires_at=sa.func.now() - timedelta(seconds=1))
                )
            for path in (report, loan, job["status_url"]):
                assert (await c.get(path)).status_code == 401

    asyncio.run(check())


@pytest.mark.parametrize("dependency", ["postgres", "redis", "dispatcher", "worker"])
def test_readiness_outages(monkeypatch, dependency):
    # The unit stack deliberately starts neither a dispatcher nor a worker.
    # Use closed loopback ports for unavailable services, never production hosts.
    if dependency == "postgres":
        offline = sa.create_engine("postgresql+psycopg://127.0.0.1:1/risklens_test")
        monkeypatch.setattr(api, "database", lambda: offline)
    elif dependency == "redis":
        monkeypatch.setattr(
            dispatcher, "broker", lambda: Redis(host="127.0.0.1", port=1)
        )
    else:
        if os.environ.get("RISKLENS_BROKER_URL") != "redis://redis:6379/0":
            pytest.skip("Requires the unit stack's isolated Redis")
        monkeypatch.setattr(dispatcher, "HEARTBEAT", "test:" + uuid4().hex)
        with dispatcher.broker() as redis:
            assert redis.ping()
            if dependency == "worker":
                redis.set(dispatcher.HEARTBEAT, "ok", ex=10)
            else:
                assert redis.get(dispatcher.HEARTBEAT) is None

    async def check():
        async with browser(create_app(private_settings())) as c:
            assert (await c.get("/api/health")).status_code == 200
            response = await c.get("/api/ready")
            assert response.status_code == 503
            assert response.json() == {"detail": "Dependencies unavailable"}
        async with browser(create_app(Settings())) as c:
            assert (await c.get("/api/ready")).status_code == (
                503 if dependency == "postgres" else 200
            )

    asyncio.run(check())


def test_private_watchdog_expires_idle_jobs_without_polling():
    async def check():
        key = lifecycle.submit(uuid4().hex, "idle", Catalog().default)
        assert lifecycle.claim(key)
        overdue(key)
        app = create_app(private_settings())
        async with app.router.lifespan_context(app):
            async with asyncio.timeout(5):
                while True:
                    with database().connect() as conn:
                        if (
                            conn.scalar(sa.select(jobs.c.failure).filter_by(run_id=key))
                            == "deadline_exceeded"
                        ):
                            return
                    await asyncio.sleep(0.05)

    asyncio.run(check())


def test_normal_polling_has_separate_budget(monkeypatch):
    monkeypatch.setattr("risklens.security.monotonic", lambda: 30.0)

    async def check():
        async with browser(create_app(private_settings(expensive_per_minute=10))) as c:
            login(c)
            job = await submit(c)
            for _ in range(10):
                assert (await c.get(job["status_url"])).json()["status"] == "queued"
            assert (await c.get(job["status_url"])).status_code == 429
            assert (await c.get(PATH)).status_code == 200
            assert (await c.post(job["status_url"] + "/cancel")).status_code == 200

    asyncio.run(check())


def test_worker_loses_lease_during_publication(monkeypatch):
    key = lifecycle.submit(uuid4().hex, "late", Catalog().default)
    original = tasks.publish_synthetic

    def finish_too_late(conn, *args, **kw):
        original(conn, *args, **kw)
        conn.execute(
            jobs.update().filter_by(run_id=key).values(lease_until=sa.func.now())
        )

    monkeypatch.setattr(tasks, "publish_synthetic", finish_too_late)
    tasks.execute(key)
    with database().connect() as conn:
        assert not conn.scalar(sa.select(runs.c.run_id).filter_by(run_id=key))
    overdue(key)
    with database().begin() as conn:
        lifecycle.expire(conn)
    tasks.execute(key)
    with database().connect() as conn:
        assert (
            conn.scalar(sa.select(jobs.c.failure).filter_by(run_id=key))
            == "deadline_exceeded"
        )
