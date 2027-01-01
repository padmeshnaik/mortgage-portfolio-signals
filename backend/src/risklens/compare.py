"""Read aggregate results in frozen order for all feasible review budgets."""

from dataclasses import dataclass

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .dashboard import Method
from .engine.ranking import METHODS
from .portfolios import PortfolioContext, _context, _scope
from .storage import schema_v1 as t
from .storage.connection import database


@dataclass(frozen=True)
class PortfolioTotals:
    portfolio_id: str
    balance_cents: int
    net_loss_cents: int
    unknown_balance_cents: int
    qualifying_events: int
    disclosed_events: int


class Disclosure(BaseModel):
    qualifying_events: int
    disclosed_events: int
    disclosure_pct: float | None


class BudgetPoint(Disclosure):
    k: int
    selected_balance_cents: int
    selected_net_loss_cents: int
    capture_pct: float | None
    unknown_balance_cents: int
    unknown_share_pct: float


class MethodCurve(BaseModel):
    method: Method
    curve: list[BudgetPoint]


class RunComparison(Disclosure):
    context: PortfolioContext
    capture_unavailable_reason: str | None
    methods: list[MethodCurve]


def _disclosure(known: int, events: int) -> Disclosure:
    return Disclosure(
        disclosed_events=known,
        qualifying_events=events,
        disclosure_pct=100 * known / events if events else None,
    )


def compare(
    context: PortfolioContext,
    portfolios: list[PortfolioTotals],
    orders: dict[str, list[str]],
) -> RunComparison:
    by_id = {p.portfolio_id: p for p in portfolios}
    if (
        len(by_id) != len(portfolios)
        or len(by_id) != context.population
        or not 1 <= context.k <= context.population
        or set(orders) != set(METHODS)
    ):
        raise ValueError("Invalid comparison population")

    # Each portfolio counts once, including when two loss amounts happen to match.
    total = sum(p.net_loss_cents for p in by_id.values())
    if total != context.total_net_loss_cents:
        raise ValueError("Published denominator does not reconcile")
    curves = []
    for method in METHODS:
        order = orders[method]
        if len(order) != len(by_id) or set(order) != by_id.keys():
            raise ValueError("Incomplete ranking universe")
        loss = balance = unknown = events = known = 0
        curve = []
        for k, key in enumerate(order, 1):
            p = by_id[key]
            loss += p.net_loss_cents
            balance += p.balance_cents
            unknown += p.unknown_balance_cents
            events += p.qualifying_events
            known += p.disclosed_events
            curve.append(
                BudgetPoint(
                    k=k,
                    selected_balance_cents=balance,
                    selected_net_loss_cents=loss,
                    capture_pct=100 * loss / total if total > 0 else None,
                    unknown_balance_cents=unknown,
                    unknown_share_pct=100 * unknown / balance,
                    **_disclosure(known, events).model_dump(),
                )
            )
        curves.append(MethodCurve(method=method, curve=curve))
    return RunComparison(
        context=context,
        methods=curves,
        capture_unavailable_reason=(
            None if total > 0 else "Total disclosed net loss is zero or negative."
        ),
        **_disclosure(
            sum(p.disclosed_events for p in portfolios),
            sum(p.qualifying_events for p in portfolios),
        ).model_dump(),
    )


def frozen_comparison(
    conn: sa.Connection, ctx: PortfolioContext
) -> tuple[RunComparison, dict[str, list[str]]]:
    rows = conn.execute(
        sa.text("""
        SELECT m.portfolio_id, m.balance_cents, o.net_loss_cents,
               o.unknown_balance_cents, d.qualifying_events, d.disclosed_events
        FROM portfolio_metrics m
        JOIN portfolio_outcomes o USING (run_id, snapshot_month, portfolio_id)
        JOIN portfolio_disclosures d
          USING (run_id, snapshot_month, portfolio_id)
        WHERE m.run_id = :run AND m.snapshot_month = :snapshot
          AND o.net_loss_cents IS NOT NULL AND d.classified = m.loans
    """),
        {"run": ctx.run_id, "snapshot": ctx.snapshot_month},
    )
    totals = [PortfolioTotals(**r) for r in rows.mappings()]
    ranks = t.rankings.c
    orders: dict[str, list[str]] = {m: [] for m in METHODS}
    for row in conn.execute(
        sa.select(ranks.method, ranks.portfolio_id, ranks.rank, ranks.selected)
        .where(_scope(t.rankings, ctx))
        .order_by(ranks.method, ranks.rank)
    ):
        if row.rank != len(orders[row.method]) + 1 or row.selected != (
            row.rank <= ctx.k
        ):
            raise HTTPException(409, "Invalid frozen selection")
        orders[row.method].append(row.portfolio_id)
    try:
        return compare(ctx, totals, orders), orders
    except ValueError as exc:
        raise HTTPException(409, "Inconsistent published results") from exc


def comparison_router(enabled: bool) -> APIRouter:
    router = APIRouter()

    @router.get("/api/runs/{run_id}/compare")
    def comparison(run_id: str, request: Request, response: Response) -> RunComparison:
        response.headers["Cache-Control"] = "private, no-store"
        with database().connect() as conn:
            ctx = _context(conn, request, run_id, enabled)
            return frozen_comparison(conn, ctx)[0]

    return router
