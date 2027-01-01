import asyncio
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa

from risklens.api import create_app
from risklens.engine.loader import Observation, Origination, SnapshotRow
from risklens.engine.parameters import Parameters
from risklens.engine.pipeline import run
from risklens.engine.quality import (
    REGISTRY,
    PublicationBlocked,
    assess,
    require_publishable,
)
from risklens.engine.quality_example import invalid_example, invalid_result
from risklens.engine.synthetic import demo_runs
from risklens.experiments import tasks
from risklens.experiments.catalog import Catalog
from risklens.experiments.lifecycle import submit
from risklens.storage import publish
from risklens.storage.connection import database
from risklens.storage.quality import checks
from risklens.storage.quality_replay import replay_experiments
from risklens.storage.schema_v1 import runs


def evidence():
    ids = ["SYN-AK-0000", "SYN-AK-0001", "SYN-AK-0002", "SYN-AK-0003"]
    return run(
        Parameters(seed=42, k=1),
        [Origination(key, "AK") for key in ids],
        [SnapshotRow(key, "200912", 100 + i, "0") for i, key in enumerate(ids)]
        + [SnapshotRow("SYN-XX-0000", "200912", 0, "RA")],
        lambda keys: [
            Observation(ids[0], "201012"),
            Observation(ids[1], "201002", "09", "201003", None),
            Observation(ids[2], "201004", "09", "201004", 0, "201005"),
        ],
        capture_synthetic=True,
    )


def test_checked_evidence_and_overlap():
    result = evidence()
    report = assess(result, "test")
    require_publishable(report)
    rows = {c.name: c for c in report}
    assert set(rows) == set(REGISTRY)
    assert all(c.rule_version and c.phase and c.run_id == "test" for c in report)
    assert rows["distinct_excluded"].count == 1
    assert rows["overlapping_exclusions"].count == 1
    for name in (
        "unmatched_joins",
        "status_dictionary",
        "state_dictionary",
        "defects",
        "horizon_follow_up",
        "reporting_differences",
        "qualifying_missing",
    ):
        assert rows[name].status == "failed" and rows[name].count == 1
    assert rows["qualifying_missing"].denominator == 2
    assert rows["final_month_observed"].count == 1
    assert rows["continuous_reporting"].count == 0
    assert rows["unknown_count"].count == 2
    assert rows["unknown_balance"].numerator == 204
    assert rows["unknown_balance"].denominator == 406
    assert rows["cutoff_ties"].status == "skipped"
    assert rows["modification_history"].status == "unavailable"
    assert rows["modification_history"].passed is None
    assert "SYN-" not in str(report)


def test_defensive_checks_reject_source_corruption():
    original = evidence()
    source = original.source
    invalid = replace(
        source,
        rows=source.rows + (source.rows[0],),
        observations=source.observations
        + (
            source.observations[1],
            Observation("SYN-AK-0000", "201003", "09", "201013"),
        ),
    )
    rows = assess(replace(original, source=invalid), "test")
    failed = {c.name for c in rows if c.status == "failed"}
    assert {
        "duplicate_exits",
        "malformed_months",
        "unique_loan_ids",
        "input_hash",
    } <= failed
    with pytest.raises(PublicationBlocked):
        require_publishable(rows)
    with pytest.raises(PublicationBlocked):
        require_publishable(assess(replace(original, source=None), "test"))


def test_rejects_fourfold_denominator_and_corrupt_top_k():
    original = next(demo_runs())
    first, *rest = original.frozen.rankings
    bad = replace(first, selected=first.selected[:-1] + (first.selected[0],))
    result = replace(
        original,
        frozen=replace(original.frozen, rankings=(bad, *rest)),
        comparisons=tuple(
            replace(c, total_net_loss_cents=4 * c.total_net_loss_cents)
            for c in original.comparisons
        ),
    )
    report = assess(result, "test")
    assert {
        c.name for c in report if c.severity == "blocking" and c.passed is False
    } == {"denominator", "unique_top_k"}
    with pytest.raises(PublicationBlocked):
        require_publishable(report)


@pytest.mark.usefixtures("postgres")
def test_real_publisher_and_database_both_block_failure(monkeypatch):
    run_id = uuid4().hex
    with pytest.raises(PublicationBlocked), database("writer").begin() as conn:
        publish.publish_synthetic(conn, invalid_result(), "test", experiment_id=run_id)
    with database().connect() as conn:
        assert conn.scalar(sa.select(runs).filter_by(run_id=run_id)) is None
    # Bypass the Python guard only in this test and force a failed stored rule.
    original = publish.assess

    def fail(result, run_id):
        return [
            replace(c, status="failed", passed=False) if c.name == "input_hash" else c
            for c in original(result, run_id)
        ]

    monkeypatch.setattr(publish, "assess", fail)
    monkeypatch.setattr(publish, "require_publishable", lambda rows: None)
    with (
        pytest.raises(sa.exc.DBAPIError, match="blocking quality"),
        database("writer").begin() as conn,
    ):
        publish.publish_synthetic(conn, next(demo_runs()), "test", experiment_id=run_id)
    with database().connect() as conn:
        assert conn.scalar(sa.select(runs).filter_by(run_id=run_id)) is None
        assert conn.scalar(sa.select(checks).filter_by(run_id=run_id)) is None


@pytest.mark.usefixtures("postgres")
def test_quality_api_and_failed_owner(monkeypatch):
    async def check():
        from synthetic_auth import login, private_settings

        app = create_app(private_settings())
        transport = httpx.ASGITransport(app=app)
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://test") as client,
            httpx.AsyncClient(transport=transport, base_url="http://test") as other,
        ):
            login(client)
            login(other)
            demo = (await client.get("/api/demo/runs")).json()[0]
            response = await client.get(f"/api/runs/{demo['run_id']}/quality")
            data = response.raise_for_status().json()
            assert response.headers["cache-control"] == "private, no-store"
            assert data["source_revision"].startswith("sha256:")
            assert data["release"] == "risklens-synthetic-v1"
            assert data["origin"] in ("replay", "publication")
            assert data["schema_version"] == 1
            assert len(data["input_digest"]) == 64
            assert len(data["checks"]) == len(REGISTRY)
            assert all(r["run_id"] == demo["run_id"] for r in data["checks"])
            assert "SYN-" not in response.text
            sample = (
                await client.get("/api/quality/synthetic-example")
            ).raise_for_status()
            assert "SYN-" not in sample.text
            assert any(
                c["name"] == "counts" and c["passed"] is False for c in sample.json()
            )
            config = (await client.get("/api/catalog")).json()["default"]
            submitted = (
                await client.post(
                    "/api/experiments",
                    json=config,
                    headers={"Idempotency-Key": uuid4().hex},
                )
            ).json()
            run_id = submitted["run_id"]
            monkeypatch.setattr(tasks, "compute", lambda *args: invalid_result())
            with pytest.raises(RuntimeError, match="Experiment computation failed"):
                tasks.execute(run_id)
            url = f"/api/runs/{run_id}/quality"
            report = (await client.get(url)).raise_for_status().json()
            assert report["origin"] == "rejected" and report["context"] is None
            assert any(
                c["severity"] == "blocking" and c["passed"] is False
                for c in report["checks"]
            )
            assert (await other.get(url)).status_code == 404
            assert (
                await client.get(f"/api/runs/{run_id}/portfolios")
            ).status_code == 404

    asyncio.run(check())


def test_invalid_example_uses_real_gate():
    assert any(c.name == "counts" and c.status == "failed" for c in invalid_example())


@pytest.mark.usefixtures("postgres")
def test_replay_is_idempotent():
    added, skipped = replay_experiments()
    assert added >= 0 and skipped == 0
    assert replay_experiments() == (0, 0)


@pytest.mark.usefixtures("postgres")
@pytest.mark.parametrize("malformed", [False, True])
def test_early_event_rejections_keep_safe_findings(monkeypatch, malformed):
    run_id = submit(uuid4().hex, "quality", Catalog().default)

    def events(ids, params):
        key = min(ids)
        event = Observation(
            key, params.window[0], "09", None if malformed else params.window[0], 100
        )
        return [event, event]

    monkeypatch.setattr(tasks, "history", events)
    with pytest.raises(RuntimeError, match="^Experiment computation failed$"):
        tasks.execute(run_id)
    with database().connect() as conn:
        failure = conn.execute(
            sa.select(checks).filter_by(
                run_id=run_id,
                name="malformed_months" if malformed else "duplicate_exits",
            )
        ).one()
        assert failure.status == "failed" and failure.origin == "rejected"
        assert conn.scalar(sa.select(runs).filter_by(run_id=run_id)) is None
