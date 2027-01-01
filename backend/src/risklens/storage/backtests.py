"""Append-only synthetic archive. Session locks serialize retries across processes."""

from dataclasses import asdict
from datetime import datetime
from uuid import uuid4

import sqlalchemy as sa
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import JSONB

from ..engine.backtest import Period, Plan, Policy, evaluate_period, policy
from ..engine.metadata import digest
from .connection import database
from .publish import source_revision


class MissingProtocol(Exception):
    pass


class ProtocolConflict(Exception):
    pass


class ProtocolLimit(Exception):
    pass


protocols = sa.table(
    "backtest_protocols",
    sa.column("run_id"),
    sa.column("owner_hash"),
    sa.column("protocol_hash"),
    sa.column("plan", JSONB),
    sa.column("policy", JSONB),
    sa.column("revision"),
    sa.column("development", JSONB),
    sa.column("created_at"),
)
freezes = sa.table("backtest_freezes", sa.column("run_id"), sa.column("frozen_at"))
holdouts = sa.table(
    "backtest_holdouts",
    sa.column("run_id"),
    sa.column("holdout", JSONB),
    sa.column("evaluated_at"),
)


class SavedProtocol(BaseModel):
    run_id: str
    plan: Plan
    protocol_hash: str
    created_at: datetime | None
    frozen_at: datetime | None
    evaluated_at: datetime | None


class BacktestReport(SavedProtocol):
    revision: str
    policy: Policy
    development: Period
    holdout: Period | None


def fingerprint(plan: Plan, revision: str) -> str:
    return digest([asdict(plan), asdict(policy(plan)), revision])


def _query(session: str) -> sa.Select:
    return (
        sa.select(
            protocols.c.run_id,
            protocols.c.plan,
            protocols.c.protocol_hash,
            protocols.c.created_at,
            freezes.c.frozen_at,
            holdouts.c.evaluated_at,
        )
        .select_from(
            protocols.outerjoin(
                freezes, protocols.c.run_id == freezes.c.run_id
            ).outerjoin(holdouts, protocols.c.run_id == holdouts.c.run_id)
        )
        .where(protocols.c.owner_hash == session)
    )


def _read(conn: sa.Connection, session: str, run_id: str) -> BacktestReport:
    query = _query(session).add_columns(
        protocols.c.policy,
        protocols.c.revision,
        protocols.c.development,
        holdouts.c.holdout,
    )
    row = (
        conn.execute(query.where(protocols.c.run_id == run_id)).mappings().one_or_none()
    )
    if row is None:
        raise MissingProtocol("Backtest unavailable in this session")
    return BacktestReport.model_validate(row)


def _lock(conn: sa.Connection, session: str) -> None:
    # Serialize concurrent submissions and holdout retries for the same owner.
    conn.execute(sa.select(sa.func.pg_advisory_xact_lock(int(session[:15], 16))))


def listing(session: str) -> list[SavedProtocol]:
    with database().connect() as conn:
        query = _query(session).order_by(protocols.c.created_at.desc())
        return [SavedProtocol.model_validate(r) for r in conn.execute(query).mappings()]


def report(run_id: str, session: str) -> BacktestReport:
    with database().connect() as conn:
        return _read(conn, session, run_id)


def save(plan: Plan, session: str) -> BacktestReport:
    revision = source_revision()
    key_hash = fingerprint(plan, revision)
    with database().begin() as conn:
        _lock(conn, session)
        existing = conn.scalar(
            sa.select(protocols.c.run_id).where(
                protocols.c.owner_hash == session,
                protocols.c.protocol_hash == key_hash,
            )
        )
        if existing:
            return _read(conn, session, existing)
        if (
            conn.scalar(
                sa.select(sa.func.count())
                .select_from(protocols)
                .where(protocols.c.owner_hash == session)
            )
            >= 50
        ):
            raise ProtocolLimit("Demo protocol limit reached")
        key = uuid4().hex
        period = evaluate_period(key, plan)
        conn.execute(
            protocols.insert().values(
                run_id=key,
                owner_hash=session,
                protocol_hash=key_hash,
                plan=asdict(plan),
                policy=asdict(policy(plan)),
                revision=revision,
                development=asdict(period),
            )
        )
        return _read(conn, session, key)


def freeze(run_id: str, session: str) -> BacktestReport:
    with database().begin() as conn:
        _lock(conn, session)
        saved = _read(conn, session, run_id)
        if saved.plan.holdout_start is None:
            raise ProtocolConflict("Protocol has no held-out years")
        if not saved.frozen_at:
            conn.execute(freezes.insert().values(run_id=run_id))
        return _read(conn, session, run_id)


def holdout(run_id: str, session: str) -> BacktestReport:
    with database().begin() as conn:
        _lock(conn, session)
        saved = _read(conn, session, run_id)
        if not saved.frozen_at:
            raise ProtocolConflict("Freeze the protocol first")
        if saved.holdout is not None:
            return saved
        if saved.policy != policy(saved.plan) or saved.protocol_hash != fingerprint(
            saved.plan, source_revision()
        ):
            raise ProtocolConflict("Release or code changed. Save a new protocol.")
        period = evaluate_period(run_id, saved.plan, holdout=True)
        conn.execute(holdouts.insert().values(run_id=run_id, holdout=asdict(period)))
        return _read(conn, session, run_id)
