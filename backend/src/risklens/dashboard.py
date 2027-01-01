"""Read-only aggregate projections of the synthetic demo."""

from datetime import datetime
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .engine.availability import Availability
from .engine.parameters import DEMO_RELEASE, add_months
from .engine.ranking import METHODS
from .engine.synthetic import SNAPSHOTS
from .storage import schema_v1 as t
from .storage.connection import database
from .storage.schema_current import availability_column

Method = Literal["count_rate", "balance_rate", "behind_balance", "total_balance"]


class Portfolio(BaseModel):
    portfolio_id: str
    state: str
    vintage: int
    loans: int
    behind_loans: int
    balance_cents: int
    behind_balance_cents: int
    count_rate: float
    balance_rate: float


class Selection(BaseModel):
    method: Method
    selected: tuple[str, ...]
    cutoff_tie: bool | None
    exposure_cents: int


class DemoRun(BaseModel):
    availability: Availability | None = None
    run_id: str
    vintage: int
    snapshot: str
    outcome_start: str
    outcome_end: str
    k: int
    serious_bucket: int
    portfolios: list[Portfolio]
    selections: list[Selection]


class MethodOutcome(BaseModel):
    method: Method
    capture_pct: float | None
    capture_unavailable_reason: str | None
    selected_net_loss_cents: int
    selected_unknown_balance_cents: int
    selected_unknown_balance_pct: float
    selected_unknown_loans: int
    selected_coverage_pct: float | None = None


class History(BaseModel):
    availability: Availability | None = None
    run_id: str
    total_net_loss_cents: int
    methods: list[MethodOutcome]
    portfolio_loss_cents: dict[str, int | None]
    portfolio_unknown_balance_cents: dict[str, int]


class PresetPortfolio(BaseModel):
    balance_cents: int
    net_loss_cents: int | None
    unknown_balance_cents: int
    unknown_loans: int


class Preset(BaseModel):
    availability: Availability | None = None
    run_id: str
    release: str
    result_hash: str
    created_at: datetime
    finished_at: datetime
    snapshot_month: str
    vintage: int
    horizon_months: int
    dpd: int
    min_active: int
    k: int
    orders: dict[Method, list[str]]
    portfolios: dict[str, PresetPortfolio]


def _preset(conn: sa.Connection, run: sa.Row) -> Preset:
    key = dict(run_id=run.run_id, snapshot_month=run.snapshot_month)
    ranked = conn.execute(
        sa.select(t.rankings).filter_by(**key).order_by(t.rankings.c.rank)
    ).all()
    outcomes = conn.execute(sa.select(t.outcomes).filter_by(**key))
    balances = {
        p.portfolio_id: p.balance_cents
        for p in conn.execute(sa.select(t.metrics).filter_by(**key))
    }
    params = run.parameters
    return Preset(
        availability=run.availability,
        **key,
        release=params["release"]["name"],
        result_hash=run.result_hash,
        created_at=run.started_at,
        finished_at=run.finished_at,
        vintage=params["vintage"],
        horizon_months=params["horizon"],
        dpd=params["serious_bucket"] * 30,
        min_active=params["min_active"],
        k=params["k"],
        orders={
            method: [r.portfolio_id for r in ranked if r.method == method]
            for method in METHODS
        },
        portfolios={
            p.portfolio_id: PresetPortfolio(
                balance_cents=balances[p.portfolio_id],
                net_loss_cents=p.net_loss_cents,
                unknown_balance_cents=p.unknown_balance_cents,
                unknown_loans=p.unknown_loans,
            )
            for p in outcomes
        },
    )


def _published() -> sa.Select:
    return (
        sa.select(t.runs, availability_column())
        .join(t.datasets)
        .where(
            t.datasets.c.mode == "synthetic",
            t.datasets.c.release == DEMO_RELEASE.name,
            t.runs.c.snapshot_month.in_(SNAPSHOTS),
            t.runs.c.parameters["vintage"].astext == "2007",
            t.runs.c.parameters["horizon"].astext == "12",
            t.runs.c.parameters["serious_bucket"].astext == "3",
            t.runs.c.parameters["min_active"].astext == "1",
            t.runs.c.parameters["k"].astext == "10",
            t.runs.c.status == "complete",
            t.runs.c.parameters["seed"].astext == "42",
            t.runs.c.parameters["experiment"].astext.is_(None),
        )
        .order_by(t.runs.c.snapshot_month, t.runs.c.run_id)
    )


def _snapshots(conn: sa.Connection) -> tuple[DemoRun, ...]:
    # Fetch the two frozen inputs once each. Outcomes require a separate reveal.
    rows = conn.execute(_published()).all()
    keys = [(row.run_id, row.snapshot_month) for row in rows]
    if not keys:
        return ()

    def grouped(
        table: sa.Table, query: sa.Select
    ) -> dict[tuple[str, str], list[sa.Row]]:
        groups: dict[tuple[str, str], list[sa.Row]] = {key: [] for key in keys}
        scope = sa.tuple_(table.c.run_id, table.c.snapshot_month).in_(keys)
        for row in conn.execute(query.where(scope)):
            groups[row.run_id, row.snapshot_month].append(row)
        return groups

    metrics = grouped(
        t.metrics, sa.select(t.metrics).order_by(t.metrics.c.portfolio_id)
    )
    top = grouped(
        t.rankings,
        sa.select(t.rankings).where(t.rankings.c.selected).order_by(t.rankings.c.rank),
    )
    return tuple(
        _snapshot(row, metrics[k], top[k]) for row, k in zip(rows, keys, strict=True)
    )


def _snapshot(run: sa.Row, metrics: list[sa.Row], top: list[sa.Row]) -> DemoRun:
    params = run.parameters
    balances = {p.portfolio_id: p.balance_cents for p in metrics}
    selections = []
    for method in METHODS:
        rows = [r for r in top if r.method == method]
        selections.append(
            Selection(
                method=method,
                selected=tuple(r.portfolio_id for r in rows),
                cutoff_tie=rows[0].cutoff_tie,
                exposure_cents=sum(balances[r.portfolio_id] for r in rows),
            )
        )
    return DemoRun(
        availability=run.availability,
        run_id=run.run_id,
        vintage=params["vintage"],
        snapshot=run.snapshot_month,
        outcome_start=add_months(run.snapshot_month, 1),
        outcome_end=add_months(run.snapshot_month, params["horizon"]),
        k=params["k"],
        serious_bucket=params["serious_bucket"],
        portfolios=[
            Portfolio(
                portfolio_id=p.portfolio_id,
                state=p.portfolio_id.split("_")[0],
                vintage=int(p.portfolio_id.split("_")[1]),
                loans=p.loans,
                behind_loans=p.behind_loans,
                balance_cents=p.balance_cents,
                behind_balance_cents=p.behind_balance_cents,
                count_rate=p.behind_loans / p.loans,
                balance_rate=p.behind_balance_cents / p.balance_cents,
            )
            for p in metrics
        ],
        selections=selections,
    )


def method_summaries(rows: dict[str, sa.Row]) -> list[MethodOutcome]:
    total = rows[METHODS[0]].total_net_loss_cents
    methods = []
    for method in METHODS:
        r = rows[method]
        methods.append(
            MethodOutcome(
                method=method,
                selected_net_loss_cents=r.selected_net_loss_cents,
                selected_unknown_balance_cents=r.selected_unknown_balance_cents,
                selected_unknown_loans=r.selected_unknown_loans,
                selected_coverage_pct=100
                * (r.selected_balance_cents - r.selected_unknown_balance_cents)
                / r.selected_balance_cents,
                selected_unknown_balance_pct=100
                * r.selected_unknown_balance_cents
                / r.selected_balance_cents,
                capture_pct=100 * r.selected_net_loss_cents / total
                if total > 0
                else None,
                capture_unavailable_reason=None
                if total > 0
                else "total disclosed net loss is nonpositive",
            )
        )
    return methods


def _history(conn: sa.Connection, run: sa.Row) -> History:
    key = dict(run_id=run.run_id, snapshot_month=run.snapshot_month)
    rows = {
        r.method: r for r in conn.execute(sa.select(t.comparisons).filter_by(**key))
    }
    outcomes = conn.execute(sa.select(t.outcomes).filter_by(**key)).all()
    return History(
        availability=getattr(run, "availability", None),
        run_id=run.run_id,
        total_net_loss_cents=rows[METHODS[0]].total_net_loss_cents,
        methods=method_summaries(rows),
        portfolio_loss_cents={p.portfolio_id: p.net_loss_cents for p in outcomes},
        portfolio_unknown_balance_cents={
            p.portfolio_id: p.unknown_balance_cents for p in outcomes
        },
    )


def demo_router() -> APIRouter:
    router = APIRouter(prefix="/api/demo", tags=["Synthetic demo"])

    @router.get("/presets")
    def presets() -> list[Preset]:
        with database().connect() as conn:
            return [_preset(conn, row) for row in conn.execute(_published()).all()]

    @router.get("/runs")
    def list_runs() -> tuple[DemoRun, ...]:
        with database().connect() as conn:
            return _snapshots(conn)

    @router.get("/runs/{run_id}/outcomes")
    def outcomes(run_id: str) -> History:
        with database().connect() as conn:
            run = conn.execute(
                _published().where(t.runs.c.run_id == run_id)
            ).one_or_none()
            if run is None:
                raise HTTPException(status_code=404, detail="Unknown synthetic run")
            return _history(conn, run)

    return router
