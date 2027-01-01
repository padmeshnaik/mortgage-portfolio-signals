"""PostgreSQL owns all transitions. Redis deliveries are only a wakeup signal."""

from datetime import timedelta
from uuid import uuid4

import sqlalchemy as sa

from ..engine.metadata import digest
from ..storage.connection import database
from ..storage.jobs_v1 import jobs
from .catalog import Configuration

PHASES = ("cohort", "ranking", "outcomes", "evaluation", "publication")
ACTIVE = ("queued", "running")
MAX_ATTEMPTS = 2
MAX_DELIVERIES = 5
DEADLINE = timedelta(seconds=180)
LEASE = timedelta(seconds=60)
now = sa.func.clock_timestamp
j = jobs.c


class Conflict(Exception):
    pass


class Capacity(Exception):
    pass


def terminal(status: str, failure: str | None = None) -> dict:
    return dict(status=status, finished_at=now(), lease_until=None, failure=failure)


def expire(
    conn: sa.Connection, owner: str | None = None, run_id: str | None = None
) -> None:
    query = jobs.update()
    if owner is not None:
        query = query.where(j.owner_hash == owner)
    if run_id is not None:
        query = query.where(j.run_id == run_id)
    conn.execute(
        query.where(j.status.in_(ACTIVE), j.expires_at <= now()).values(
            **terminal("failed", "deadline_exceeded")
        )
    )


def submit(owner: str, key: str, config: Configuration) -> str:
    data = config.model_dump()
    # A minimum of one was implicit on submissions made before this field existed.
    normalized = (
        config.model_dump(exclude={"min_active"}) if config.min_active == 1 else data
    )
    fingerprint = digest([config.dataset_version, normalized])
    with database().begin() as conn:
        # Serialize the small local admission window, including duplicate requests.
        conn.execute(sa.text("SELECT pg_advisory_xact_lock(741061)"))
        previous = conn.execute(
            sa.select(j.run_id, j.fingerprint).where(
                j.owner_hash == owner, j.idempotency_key == key
            )
        ).one_or_none()
        if previous:
            if previous.fingerprint != fingerprint:
                raise Conflict
            return previous.run_id
        expire(conn)
        active = j.status.in_(ACTIVE)
        totals = conn.execute(
            sa.select(
                sa.func.count().filter(active),
                sa.func.count().filter(active & (j.owner_hash == owner)),
                sa.func.count().filter(j.created_at > now() - timedelta(minutes=1)),
            ).select_from(jobs)
        ).one()
        if totals[0] >= 16 or totals[1] >= 4 or totals[2] >= 60:
            raise Capacity
        run_id = uuid4().hex
        conn.execute(
            jobs.insert().values(
                run_id=run_id,
                owner_hash=owner,
                idempotency_key=key,
                fingerprint=fingerprint,
                parameters=data,
                dataset_version=config.dataset_version,
                snapshot_month=config.snapshot_month,
                status="queued",
                progress=dict.fromkeys(PHASES, 0),
                expires_at=now() + DEADLINE,
            )
        )
        return run_id


def reserve() -> str | None:
    """Reserve one delivery with a finite retry budget, outside broker I/O."""
    with database("writer").begin() as conn:
        expire(conn)
        stale = (j.status == "running") & (j.lease_until <= now())
        conn.execute(
            jobs.update()
            .where(stale, j.attempts >= MAX_ATTEMPTS)
            .values(**terminal("failed", "worker_interrupted"))
        )
        conn.execute(
            jobs.update()
            .where(stale)
            .values(
                status="queued",
                lease_until=None,
                next_delivery=now(),
                progress=dict.fromkeys(PHASES, 0),
            )
        )
        due = (j.status == "queued") & (j.next_delivery <= now())
        conn.execute(
            jobs.update()
            .where(due, j.deliveries >= MAX_DELIVERIES)
            .values(**terminal("failed", "delivery_exhausted"))
        )
        row = conn.execute(
            sa.select(j.run_id, j.deliveries)
            .where(due)
            .order_by(j.next_delivery)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).one_or_none()
        if not row:
            return None
        wait = timedelta(seconds=min(10 * 2**row.deliveries, 30))
        conn.execute(
            jobs.update()
            .where(j.run_id == row.run_id)
            .values(deliveries=row.deliveries + 1, next_delivery=now() + wait)
        )
        return row.run_id


def claim(run_id: str) -> sa.Row | None:
    with database("writer").begin() as conn:
        expire(conn, run_id=run_id)
        return conn.execute(
            jobs.update()
            .where(
                j.run_id == run_id,
                j.status == "queued",
                j.expires_at > now(),
                j.attempts < MAX_ATTEMPTS,
            )
            .values(
                status="running", attempts=j.attempts + 1, lease_until=now() + LEASE
            )
            .returning(j.parameters, j.attempts)
        ).one_or_none()


def owns(run_id: str, attempt: int) -> sa.ColumnElement[bool]:
    return sa.and_(
        j.run_id == run_id,
        j.status == "running",
        j.attempts == attempt,
        j.lease_until > now(),
        j.expires_at > now(),
    )


class LostLease(Exception):
    pass


def advance(run_id: str, attempt: int, phase: str) -> None:
    with database("writer").begin() as conn:
        changed = conn.scalar(
            jobs.update()
            .where(owns(run_id, attempt))
            .values(
                progress=j.progress.op("||")(sa.cast({phase: 100}, j.progress.type))
            )
            .returning(j.run_id)
        )
        if not changed:
            raise LostLease
