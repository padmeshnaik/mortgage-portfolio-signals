"""Read-only, run-scoped history index for the fixed public synthetic panel."""

import re
from collections import defaultdict
from dataclasses import dataclass, replace
from functools import cache, lru_cache
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .dashboard import _published
from .engine.availability import Availability
from .engine.metadata import RunMetadata
from .engine.outcomes import LoanOutcome
from .engine.parameters import DEMO_RELEASE, add_months
from .engine.pipeline import run
from .engine.synthetic import demo_runs, experiment_inputs, history
from .experiments.catalog import Configuration
from .portfolios import _context
from .storage import schema_v1 as t
from .storage.connection import database
from .storage.jobs_v1 import jobs
from .storage.publish import synthetic_result_hash

SYNTHETIC_ID = re.compile(r"SYN-[A-Z]{2}-[0-9]{4}")


class MonthlyPoint(BaseModel):
    month: str
    source: Literal["snapshot", "illustration", "observation", "gap", "after_exit"]
    principal_cents: int | None = None
    status: str | None = None


class Contribution(BaseModel):
    loans: int
    behind_loans: int
    balance_cents: int
    behind_balance_cents: int


class LoanHistory(BaseModel):
    run_id: str
    loan_id: str
    portfolio_id: str
    release: str
    state: str
    vintage: int
    snapshot_month: str
    serious_bucket: int
    contribution: Contribution
    through_snapshot: list[MonthlyPoint]
    outcome_start: str
    outcome_end: str
    follow_up: list[MonthlyPoint]
    exit_code: str | None
    effective_month: str | None
    reporting_month: str | None = None
    disclosure_month: str | None = None
    availability: Availability | None = None
    known_loss_cents: int | None
    reason: str
    seen_at_end: bool


class LoanOption(BaseModel):
    loan_id: str
    reason: str


@dataclass(frozen=True)
class Panel:
    snapshot: str
    result_hash: str
    loans: dict[str, LoanHistory]
    portfolios: dict[str, list[LoanOption]]
    availability: Availability | None = None


def _point(month: str, balance: int, status: str) -> MonthlyPoint:
    return MonthlyPoint(
        month=month, source="illustration", principal_cents=balance, status=status
    )


def _detail(
    meta: RunMetadata,
    outcome: LoanOutcome,
    observed: set[str],
) -> LoanHistory:
    params = meta.params
    loan = outcome.loan
    if params.release != DEMO_RELEASE or not SYNTHETIC_ID.fullmatch(loan.loan_id):
        raise ValueError("Only the synthetic release is supported")
    state, vintage = loan.portfolio_id.split("_")
    if state not in DEMO_RELEASE.jurisdictions or int(vintage) != params.vintage:
        raise ValueError("Invalid demo portfolio")
    balance = loan.balance_cents
    behind = loan.bucket >= params.serious_bucket
    # Separate display-only fixtures. They never enter the engine or fill in
    # missing follow-up observations. RA and XX are literal special statuses.
    special = loan.loan_id.endswith("-0000")
    prior = [
        _point(add_months(params.snapshot, -offset), balance + offset * 14525, status)
        for offset, status in zip(
            (5, 4, 3, 2, 1),
            (
                "0",
                "RA" if special else "0",
                "XX" if special else "0",
                str(max(0, loan.bucket - 2)),
                str(max(0, loan.bucket - 1)),
            ),
            strict=True,
        )
    ]
    prior.append(
        MonthlyPoint(
            month=params.snapshot,
            source="snapshot",
            principal_cents=balance,
            status=str(loan.bucket),
        )
    )
    first, last = params.window
    later = []
    for offset in range(1, params.horizon + 1):
        month = add_months(params.snapshot, offset)
        if month in observed:
            point = MonthlyPoint(month=month, source="observation")
        elif outcome.effective_month and month > outcome.effective_month:
            point = MonthlyPoint(month=month, source="after_exit")
        else:
            point = MonthlyPoint(month=month, source="gap")
        later.append(point)
    return LoanHistory(
        run_id=meta.run_id,
        loan_id=loan.loan_id,
        portfolio_id=loan.portfolio_id,
        release=params.release.name,
        state=state,
        vintage=params.vintage,
        snapshot_month=params.snapshot,
        serious_bucket=params.serious_bucket,
        contribution=Contribution(
            loans=1,
            behind_loans=int(behind),
            balance_cents=balance,
            behind_balance_cents=balance if behind else 0,
        ),
        through_snapshot=prior,
        outcome_start=first,
        outcome_end=last,
        follow_up=later,
        exit_code=outcome.exit_code,
        effective_month=outcome.effective_month,
        reporting_month=outcome.reporting_month,
        disclosure_month=outcome.disclosure_month,
        known_loss_cents=outcome.known_loss_cents,
        reason=outcome.reason,
        seen_at_end=outcome.seen_at_end,
    )


@cache
def _index() -> dict[str, Panel]:
    """Build once per process at app setup, never on a loan or dashboard read."""
    panels = {}
    for result in demo_runs(seed=42):
        meta = result.frozen.snapshot.metadata
        months: dict[str, set[str]] = defaultdict(set)
        for row in history(result.frozen.starting_ids, meta.params):
            if result.outcomes.availability.visible(row.reporting_month):
                months[row.loan_id].add(row.reporting_month)
        loans = {}
        portfolios: dict[str, list[LoanOption]] = defaultdict(list)
        for outcome in result.outcomes.loans:
            key = outcome.loan.loan_id
            loans[key] = _detail(meta, outcome, months[key])
            portfolios[outcome.loan.portfolio_id].append(
                LoanOption(loan_id=key, reason=outcome.reason)
            )
        panels[meta.run_id] = Panel(
            meta.params.snapshot, synthetic_result_hash(result), loans, dict(portfolios)
        )
    return panels


@lru_cache(maxsize=8)
def _owned_index(run_id: str, config: Configuration, expected: str) -> Panel:
    """Build once from the authorized synthetic version, rejecting replay drift."""
    params = config.parameters()
    origins, rows = experiment_inputs(params)
    observations = tuple(history(frozenset(r.loan_id for r in rows), params))
    result = run(params, origins, rows, lambda _: observations)
    if synthetic_result_hash(result) != expected:
        raise HTTPException(404, "History unavailable")
    meta = replace(result.frozen.snapshot.metadata, run_id=run_id)
    months: dict[str, set[str]] = defaultdict(set)
    for obs in observations:
        if result.outcomes.availability.visible(obs.reporting_month):
            months[obs.loan_id].add(obs.reporting_month)
    loans = {}
    portfolios: dict[str, list[LoanOption]] = defaultdict(list)
    for outcome in result.outcomes.loans:
        key = outcome.loan.loan_id
        loans[key] = _detail(meta, outcome, months[key])
        portfolios[outcome.loan.portfolio_id].append(
            LoanOption(loan_id=key, reason=outcome.reason)
        )
    return Panel(params.snapshot, expected, loans, dict(portfolios))


def loan_router(enabled: bool = False) -> APIRouter:
    router = APIRouter(prefix="/api/runs/{run_id}")
    panels = _index()

    def authorized(run_id: str, request: Request, response: Response) -> Panel:
        panel = panels.get(run_id)
        if request.query_params:
            raise HTTPException(404, "History unavailable")
        if panel is None and enabled and request.state.principal.role != "viewer":
            with database().connect() as conn:
                ctx = _context(conn, request, run_id, enabled)
                if not ctx.experiment:
                    raise HTTPException(404, "History unavailable")
                row = conn.execute(
                    sa.select(jobs.c.parameters, t.runs.c.result_hash)
                    .select_from(t.runs)
                    .join(t.datasets)
                    .join(
                        jobs,
                        sa.and_(
                            jobs.c.run_id == t.runs.c.run_id,
                            jobs.c.snapshot_month == t.runs.c.snapshot_month,
                        ),
                    )
                    .where(
                        t.runs.c.run_id == run_id,
                        t.runs.c.snapshot_month == ctx.snapshot_month,
                        t.datasets.c.allow_loan_storage.is_(True),
                        t.datasets.c.release == DEMO_RELEASE.name,
                        jobs.c.owner_hash == request.state.principal.owner_hash,
                    )
                ).one_or_none()
            if row:
                try:
                    owned = _owned_index(
                        run_id,
                        Configuration.model_validate(row.parameters),
                        row.result_hash,
                    )
                    return replace(owned, availability=ctx.availability)
                except ValueError:
                    raise HTTPException(404, "History unavailable") from None
        if panel is None:
            raise HTTPException(404, "History unavailable")
        statement = _published().where(
            t.runs.c.run_id == run_id,
            t.runs.c.snapshot_month == panel.snapshot,
            t.runs.c.result_hash == panel.result_hash,
            t.runs.c.parameters["release"]["name"].astext == DEMO_RELEASE.name,
            t.datasets.c.release == DEMO_RELEASE.name,
            t.datasets.c.allow_loan_storage.is_(True),
        )
        with database().connect() as conn:
            saved = conn.execute(statement).first()
            if saved is None:
                raise HTTPException(404, "History unavailable")
        response.headers["Cache-Control"] = "private, no-store"
        return replace(
            panel,
            availability=Availability(**saved.availability)
            if saved.availability
            else None,
        )

    @router.get("/portfolios/{portfolio_id}/loans")
    def options(
        run_id: str, portfolio_id: str, request: Request, response: Response
    ) -> list[LoanOption]:
        rows = authorized(run_id, request, response).portfolios.get(portfolio_id)
        if not rows:
            raise HTTPException(404, "History unavailable")
        return rows

    @router.get("/loans/{loan_id}")
    def detail(
        run_id: str, loan_id: str, request: Request, response: Response
    ) -> LoanHistory:
        if not SYNTHETIC_ID.fullmatch(loan_id):
            raise HTTPException(404, "History unavailable")
        panel = authorized(run_id, request, response)
        row = panel.loans.get(loan_id)
        if row is None:
            raise HTTPException(404, "History unavailable")
        timing = panel.availability
        return row.model_copy(
            update={
                "availability": timing,
                "disclosure_month": row.disclosure_month
                if timing and timing.information_cutoff
                else None,
            }
        )

    return router
