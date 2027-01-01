"""Run with the disposable history workload only. No public HTTP or real sessions."""

from datetime import timedelta
from statistics import median
from time import perf_counter_ns
from uuid import uuid4

import pytest
import sqlalchemy as sa

from risklens.dashboard import _history
from risklens.engine.metadata import digest
from risklens.experiments.api import router
from risklens.experiments.catalog import Catalog
from risklens.experiments.lifecycle import PHASES
from risklens.experiments.tasks import execute
from risklens.storage.connection import database
from risklens.storage.jobs_v1 import jobs


def populate(owner: str, start: int, stop: int) -> None:
    # Use a fixed timestamp to exercise tie-breaking, without consuming admission slots.
    configs = Catalog()
    for i in range(start, stop):
        p = configs.default.model_copy(
            update={
                "snapshot_month": configs.snapshots[i % 2],
                "dpd": (60, 90, 120)[i % 3],
                "k": (1, 5, 10)[i % 3],
            }
        )
        key = uuid4().hex
        with database("migrator").begin() as conn:
            conn.execute(
                jobs.insert().values(
                    run_id=key,
                    owner_hash=owner,
                    idempotency_key=str(i),
                    fingerprint=digest([p.dataset_version, p.model_dump()]),
                    parameters=p.model_dump(),
                    dataset_version=p.dataset_version,
                    snapshot_month=p.snapshot_month,
                    status="queued",
                    progress=dict.fromkeys(PHASES, 0),
                    created_at=sa.text(
                        "timestamp with time zone '2020-01-01 00:00:00+00'"
                    ),
                    expires_at=sa.func.now() + timedelta(minutes=3),
                )
            )
        execute(key)


@pytest.mark.usefixtures("postgres")
def test_bounded_history():
    endpoints = {r.name: r.endpoint for r in router(True).routes}
    listing = endpoints["listing"]
    owner = uuid4().hex
    engine = database()
    statements = 0

    def count(*args):
        nonlocal statements
        statements += 1

    previous = 0
    counts = []
    for size in (1, 10, 50):
        populate(owner, previous, size)
        previous = size
        warm = listing(owner)
        assert len(warm) == size and all(len(r.summaries) == 4 for r in warm)
        times = []
        sa.event.listen(engine, "before_cursor_execute", count)
        try:
            for _ in range(7):
                statements = 0
                start = perf_counter_ns()
                results = listing(owner)
                times.append((perf_counter_ns() - start) / 1e6)
                counts.append(statements)
                assert results == warm
        finally:
            sa.event.remove(engine, "before_cursor_execute", count)
        print(f"history size={size} SQL={statements} median_ms={median(times):.3f}")
    assert max(counts) <= 3
    assert [r.run_id for r in warm] == sorted(r.run_id for r in warm)
    for row in warm[::9]:
        assert row == endpoints["status"](row.run_id, owner)
        with database().connect() as conn:
            job = conn.execute(sa.select(jobs).filter_by(run_id=row.run_id)).one()
            assert row.summaries == _history(conn, job).methods
    populate(owner, 50, 51)
    assert len(listing(owner)) == 50
    assert listing(uuid4().hex) == []
