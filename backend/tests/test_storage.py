from dataclasses import replace
from uuid import uuid4

import pytest
import sqlalchemy as sa

from risklens.engine.parameters import add_months
from risklens.engine.pipeline import run
from risklens.engine.synthetic import demo_runs
from risklens.storage import schema_v1 as t
from risklens.storage.connection import database
from risklens.storage.publish import publish_synthetic, seed_demo, source_revision
from risklens.storage.schema_current import availability

pytestmark = pytest.mark.usefixtures("postgres")


def stored() -> list[sa.Row]:
    with database().connect() as conn:
        return conn.execute(
            sa.select(t.runs)
            .where(t.runs.c.parameters["experiment"].astext.is_(None))
            .order_by(t.runs.c.snapshot_month)
        ).all()


def test_repeat_preserves_run_identity_and_times() -> None:
    before = stored()
    assert len(before) == 3
    assert seed_demo(42) == 0
    assert stored() == before
    with database("migrator").connect() as conn:
        for row in before:
            key = dict(run_id=row.run_id, snapshot_month=row.snapshot_month)
            assert row.status == "complete" and row.finished_at >= row.started_at
            dataset_cutoff = conn.scalar(
                sa.select(t.datasets.c.cutoff_month).filter_by(
                    dataset_id=row.dataset_id
                )
            )
            timing = conn.scalar(sa.select(availability.c.policy).filter_by(**key))
            assert timing["performance_cutoff"] == dataset_cutoff == "201212"
            assert timing["outcome_end"] == add_months(row.snapshot_month, 12)
            assert (
                row.source_revision.startswith("sha256:") and len(row.result_hash) == 64
            )
            for table, count in [
                (t.rankings, 64),
                (t.metrics, 16),
                (t.outcomes, 16),
                (t.events, 2),
                (t.validations, 2),
                (t.artifacts, 1),
            ]:
                assert (
                    len(conn.execute(sa.select(table).filter_by(**key)).all()) == count
                )
            assert (
                conn.scalar(
                    sa.select(sa.func.count())
                    .select_from(t.loans)
                    .filter_by(**key)
                    .where(t.loans.c.known_loss_cents.is_(None))
                )
                > 0
            )


def test_no_mutations_and_no_loan_access_for_reader() -> None:
    row = stored()[0]
    key = dict(run_id=row.run_id, snapshot_month=row.snapshot_month)
    for statement in [
        t.runs.update().filter_by(**key).values(result_hash="changed"),
        t.metrics.update().filter_by(**key).values(balance_cents=1),
        availability.update().filter_by(**key).values(policy={}),
        t.events.insert().values(**key, sequence=3, event="late", details={}),
    ]:
        with (
            database("migrator").connect() as conn,
            pytest.raises(sa.exc.DBAPIError, match="finalized"),
        ):
            conn.execute(statement)
    with (
        database().connect() as conn,
        pytest.raises(sa.exc.ProgrammingError, match="permission denied"),
    ):
        conn.execute(sa.select(t.loans.c.status))
    with (
        database().connect() as conn,
        pytest.raises(sa.exc.ProgrammingError, match="permission denied"),
    ):
        conn.execute(t.runs.update().filter_by(**key).values(result_hash="changed"))


def test_corrupt_summary_fails_before_reuse() -> None:
    result = next(demo_runs(42))
    first, *others = result.comparisons
    changed = replace(
        result, comparisons=(replace(first, selected_net_loss_cents=-42), *others)
    )
    with (
        database("writer").begin() as conn,
        pytest.raises(ValueError, match="Blocking validation"),
    ):
        publish_synthetic(conn, changed, source_revision())


def test_changed_history_cannot_replace_published_run() -> None:
    original = next(demo_runs(42))
    source = original.source
    revised = [
        replace(obs, loss_cents=obs.loss_cents + 1)
        if obs.loss_cents is not None
        else obs
        for obs in source.observations
    ]
    result = run(
        original.frozen.snapshot.metadata.params,
        source.origins,
        source.rows,
        lambda _: revised,
        capture_synthetic=True,
    )
    assert (
        result.frozen == original.frozen and result.comparisons != original.comparisons
    )
    with (
        database("writer").begin() as conn,
        pytest.raises(ValueError, match="already exists"),
    ):
        publish_synthetic(conn, result, source_revision())


def test_failed_panel_rolls_back_all_rows() -> None:
    result = next(demo_runs(314))
    before = stored()
    with (
        pytest.raises(RuntimeError, match="simulated"),
        database("writer").begin() as conn,
    ):
        assert publish_synthetic(conn, result, source_revision())
        assert stored() == before
        raise RuntimeError("simulated later snapshot failure")
    assert stored() == before


def test_incomplete_and_duplicate_records_rejected() -> None:
    first = stored()[0]
    key = dict(run_id=uuid4().hex, snapshot_month=first.snapshot_month)
    with database("migrator").connect() as conn:
        conn.execute(
            t.runs.insert().values(
                **key,
                dataset_id=first.dataset_id,
                source_revision="test",
                engine_version="fixture",
                input_digest="test",
                parameters={"k": 1},
                status="running",
            )
        )
        p = key | {"portfolio_id": "AL_2007"}
        metric = dict(
            loans=2, behind_loans=0, balance_cents=100, behind_balance_cents=0
        )
        conn.execute(t.metrics.insert().values(**p, **metric))
        conn.execute(t.metrics.insert().values(**key, portfolio_id="CA_2007", **metric))
        rank = dict(
            method="count_rate", rank=1, selected=True, numerator=0, denominator=2
        )
        conn.execute(t.rankings.insert().values(**p, **rank))
        loan = dict(
            loan_id="SYN",
            balance_cents=50,
            status="disclosed_loss",
            known_loss_cents=-50,
            seen_at_end=True,
            reason="disclosed_loss",
        )
        conn.execute(t.loans.insert().values(**p, **loan))
        assert (
            conn.scalar(sa.select(t.loans.c.known_loss_cents).filter_by(**key)) == -50
        )
        for stmt in [
            t.loans.insert().values(**p, **loan),
            t.rankings.insert().values(**p, **(rank | {"rank": 2})),
            t.rankings.insert().values(**key, portfolio_id="CA_2007", **rank),
            t.metrics.update().filter_by(**p).values(balance_cents=-1),
        ]:
            with pytest.raises(sa.exc.IntegrityError), conn.begin_nested():
                conn.execute(stmt)
        with pytest.raises(sa.exc.DBAPIError, match="Incomplete"), conn.begin_nested():
            conn.execute(
                t.runs.update()
                .filter_by(**key)
                .values(
                    status="complete", result_hash="invalid", finished_at=sa.func.now()
                )
            )
        # The outer connection rolls back the isolated fixture on close.


def test_dataset_authorization_and_null_loss() -> None:
    first = stored()[0]
    key = dict(run_id=uuid4().hex, snapshot_month=first.snapshot_month)
    with database("migrator").connect() as conn:
        dataset_id = uuid4().hex
        conn.execute(
            t.datasets.insert().values(
                dataset_id=dataset_id,
                mode="synthetic",
                release="aggregate-fixture",
                cutoff_month="201012",
                checksum="fixture",
                schema={"version": 1},
                allow_loan_storage=False,
            )
        )
        conn.execute(
            t.runs.insert().values(
                **key,
                dataset_id=dataset_id,
                source_revision="fixture",
                engine_version="test",
                input_digest="test",
                parameters={"k": 1},
                status="running",
            )
        )
        p = key | {"portfolio_id": "AL_2007"}
        conn.execute(
            t.metrics.insert().values(
                **p,
                loans=1,
                behind_loans=0,
                balance_cents=100,
                behind_balance_cents=0,
            )
        )
        conn.execute(
            t.outcomes.insert().values(
                **p,
                net_loss_cents=None,
                unknown_loans=1,
                unknown_balance_cents=100,
            )
        )
        assert (
            conn.execute(
                sa.select(t.outcomes.c.net_loss_cents).filter_by(**p)
            ).scalar_one()
            is None
        )
        with (
            pytest.raises(sa.exc.DBAPIError, match="not authorized"),
            conn.begin_nested(),
        ):
            conn.execute(
                t.loans.insert().values(
                    **p,
                    loan_id="synthetic",
                    status="qualifying_missing_loss",
                    reason="qualifying_missing_loss",
                    balance_cents=100,
                    known_loss_cents=None,
                    seen_at_end=False,
                )
            )
