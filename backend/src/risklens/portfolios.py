"""Read-only SQL projections of complete, authorized synthetic runs."""

from decimal import Decimal
from typing import Annotated, Literal, get_args

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .access import owner, token
from .dashboard import Method, _published
from .engine.availability import Availability
from .engine.parameters import add_months
from .engine.ranking import METHODS
from .storage import schema_v1 as t
from .storage.connection import database
from .storage.jobs_v1 import jobs
from .storage.schema_current import availability_column

SnapshotSort = Literal[
    "rank",
    "portfolio_id",
    "loans",
    "behind_loans",
    "balance_cents",
    "behind_balance_cents",
    "count_rate",
    "balance_rate",
]
OutcomeSort = Literal[
    "net_loss_cents",
    "unknown_loans",
    "unknown_balance_cents",
    "coverage",
]
Cents = Annotated[int, Field(ge=0, le=9007199254740991)]
Percent = Annotated[Decimal, Field(ge=0, le=100, allow_inf_nan=False)]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    state: str | None = Field(None, pattern="^[A-Za-z]{2}$")
    vintage: int | None = Field(None, ge=1000, le=9999)
    min_balance_cents: Cents | None = None
    max_balance_cents: Cents | None = None
    min_rate_pct: Percent | None = None
    max_rate_pct: Percent | None = None
    min_loans: int | None = Field(None, ge=1, le=2147483647)
    method: Method = "balance_rate"
    selected_only: bool = False
    search: str = Field("", max_length=64)
    view: Literal["snapshot", "ranks", "outcomes"] = "snapshot"
    sort: SnapshotSort | OutcomeSort = "rank"
    direction: Literal["asc", "desc"] = "asc"
    page: int = Field(1, ge=1, le=1000000)
    page_size: int = Field(10, ge=1, le=100)

    @model_validator(mode="after")
    def intervals(self) -> "Filters":
        if self.view != "outcomes" and self.sort in get_args(OutcomeSort):
            raise ValueError("Outcome sorting requires the outcomes view")
        for lower, upper in [
            (self.min_balance_cents, self.max_balance_cents),
            (self.min_rate_pct, self.max_rate_pct),
        ]:
            if lower is not None and upper is not None and lower > upper:
                raise ValueError("Minimum exceeds maximum")
        return self


class FrozenRank(BaseModel):
    method: Method
    rank: int
    selected: bool
    tied: bool
    cutoff_tie: bool | None


class PortfolioRow(BaseModel):
    portfolio_id: str
    state: str
    vintage: int
    loans: int
    behind_loans: int
    balance_cents: int
    behind_balance_cents: int
    count_rate: float
    balance_rate: float
    ranks: list[FrozenRank]
    net_loss_cents: int | None
    unknown_loans: int | None
    unknown_balance_cents: int | None
    coverage: float | None


class PortfolioContext(BaseModel):
    availability: Availability | None = None
    run_id: str
    experiment: bool
    snapshot_month: str
    outcome_start: str
    outcome_end: str
    vintage: int
    dpd: int
    k: int
    min_active: int
    population: int
    total_net_loss_cents: int | None


class PortfolioPage(BaseModel):
    context: PortfolioContext
    states: list[str]
    items: list[PortfolioRow]
    total: int
    page: int
    page_size: int


class PortfolioDetail(BaseModel):
    context: PortfolioContext
    portfolio: PortfolioRow


def _context(
    conn: sa.Connection, request: Request, run_id: str, enabled: bool
) -> PortfolioContext:
    runs = t.runs.c
    query = _published().where(runs.run_id == run_id)
    run = conn.execute(query).one_or_none()
    if run is None and enabled and token(request):
        job = jobs.c
        run = conn.execute(
            sa.select(t.runs, availability_column())
            .join(t.datasets)
            .join(
                jobs,
                sa.and_(
                    runs.run_id == job.run_id, runs.snapshot_month == job.snapshot_month
                ),
            )
            .where(
                runs.run_id == run_id,
                runs.status == "complete",
                t.datasets.c.mode == "synthetic",
                runs.parameters["experiment"].astext == "true",
                job.status == "completed",
                job.owner_hash == owner(request),
            )
        ).one_or_none()
    if run is None:
        raise HTTPException(404, "Unknown run")
    return published_context(conn, run)


def published_context(conn: sa.Connection, run: sa.Row) -> PortfolioContext:
    """Project an already authorized and published result."""
    run_id = run.run_id
    params = run.parameters
    key = dict(run_id=run_id, snapshot_month=run.snapshot_month)
    population = conn.scalar(
        sa.select(sa.func.count()).select_from(t.metrics).filter_by(**key)
    )
    # Read the already published denominator once, outside the filtered query.
    loss = conn.scalar(
        sa.select(t.comparisons.c.total_net_loss_cents).filter_by(
            **key, method=METHODS[0]
        )
    )
    return PortfolioContext(
        availability=run.availability,
        **key,
        experiment=bool(params.get("experiment")),
        population=population,
        total_net_loss_cents=loss,
        vintage=params["vintage"],
        k=params["k"],
        min_active=params["min_active"],
        dpd=params["serious_bucket"] * 30,
        outcome_start=add_months(run.snapshot_month, 1),
        outcome_end=add_months(run.snapshot_month, params["horizon"]),
    )


def _scope(table: sa.Table, ctx: PortfolioContext) -> sa.ColumnElement:
    return sa.and_(
        table.c.run_id == ctx.run_id, table.c.snapshot_month == ctx.snapshot_month
    )


def _same_portfolio(table: sa.Table) -> sa.ColumnElement:
    return sa.and_(*(t.metrics.c[key] == table.c[key] for key in t.PORTFOLIO))


def _ranks(
    conn: sa.Connection, ctx: PortfolioContext, ids: list[str]
) -> dict[str, list[FrozenRank]]:
    groups: dict[str, list[FrozenRank]] = {key: [] for key in ids}
    if not ids:
        return groups
    r = t.rankings.c
    peer = t.rankings.alias("peer")
    # Stored fractions are reduced. Compare peers across the entire frozen run.
    tied = sa.exists(
        sa.select(1)
        .select_from(peer)
        .where(
            _scope(peer, ctx),
            peer.c.method == r.method,
            peer.c.numerator == r.numerator,
            peer.c.denominator == r.denominator,
            peer.c.portfolio_id != r.portfolio_id,
        )
    ).correlate(t.rankings)
    for row in conn.execute(
        sa.select(t.rankings, tied.label("tied"))
        .where(_scope(t.rankings, ctx), r.portfolio_id.in_(ids))
        .order_by(r.method)
    ):
        groups[row.portfolio_id].append(FrozenRank(**row._mapping))
    return groups


def _ratio(a: sa.Column, b: sa.Column) -> sa.ColumnElement:
    return sa.cast(a, sa.Numeric(60, 40)) / b


def _state() -> sa.ColumnElement:
    return sa.func.split_part(t.metrics.c.portfolio_id, "_", 1)


def _page(
    conn: sa.Connection,
    ctx: PortfolioContext,
    f: Filters,
    portfolio_id: str | None = None,
) -> PortfolioPage:
    m, r, o = t.metrics.c, t.rankings.c, t.outcomes.c
    coverage = 1 - _ratio(o.unknown_balance_cents, m.balance_cents)
    query = (
        sa.select(
            t.metrics,
            _state().label("state"),
            o.net_loss_cents,
            o.unknown_loans,
            o.unknown_balance_cents,
            coverage.label("coverage"),
            _ratio(m.behind_loans, m.loans).label("count_rate"),
            _ratio(m.behind_balance_cents, m.balance_cents).label("balance_rate"),
        )
        .select_from(t.metrics)
        .outerjoin(
            t.rankings, sa.and_(_same_portfolio(t.rankings), r.method == f.method)
        )
        .outerjoin(t.outcomes, _same_portfolio(t.outcomes))
        .where(_scope(t.metrics, ctx))
    )
    if portfolio_id is not None:
        query = query.where(m.portfolio_id == portfolio_id)
    if f.state:
        query = query.where(_state() == f.state.upper())
    if f.vintage is not None:
        query = query.where(
            sa.func.split_part(m.portfolio_id, "_", 2) == str(f.vintage)
        )
    if f.search:
        query = query.where(m.portfolio_id.icontains(f.search, autoescape=True))
    if f.selected_only:
        query = query.where(r.selected.is_(True))
    for column, lower, upper in [
        (m.balance_cents, f.min_balance_cents, f.max_balance_cents),
        (m.loans, f.min_loans, None),
        (query.selected_columns.count_rate * 100, f.min_rate_pct, f.max_rate_pct),
    ]:
        if lower is not None:
            query = query.where(column >= lower)
        if upper is not None:
            query = query.where(column <= upper)

    total = conn.scalar(sa.select(sa.func.count()).select_from(query.subquery()))
    sort = r.rank if f.sort == "rank" else query.selected_columns[f.sort]
    order = sort.asc() if f.direction == "asc" else sort.desc()
    rows = conn.execute(
        query.order_by(order.nulls_last(), m.portfolio_id.asc())
        .offset((f.page - 1) * f.page_size)
        .limit(f.page_size)
    ).all()
    ranks = _ranks(conn, ctx, [row.portfolio_id for row in rows])
    items = [
        PortfolioRow(**row._mapping, vintage=ctx.vintage, ranks=ranks[row.portfolio_id])
        for row in rows
    ]
    states = conn.scalars(
        sa.select(_state().label("state"))
        .where(_scope(t.metrics, ctx))
        .distinct()
        .order_by("state")
    ).all()
    return PortfolioPage(
        context=ctx,
        states=list(states),
        items=items,
        total=total,
        page=f.page,
        page_size=f.page_size,
    )


def portfolio_router(enabled: bool) -> APIRouter:
    router = APIRouter(prefix="/api/runs/{run_id}/portfolios", tags=["Portfolios"])

    @router.get("")
    def listing(
        run_id: str,
        request: Request,
        response: Response,
        filters: Annotated[Filters, Query()],
    ) -> PortfolioPage:
        response.headers["Cache-Control"] = "private, no-store"
        with database().connect() as conn:
            ctx = _context(conn, request, run_id, enabled)
            return _page(conn, ctx, filters)

    @router.get("/{portfolio_id}")
    def detail(
        run_id: str, portfolio_id: str, request: Request, response: Response
    ) -> PortfolioDetail:
        response.headers["Cache-Control"] = "private, no-store"
        with database().connect() as conn:
            ctx = _context(conn, request, run_id, enabled)
            page = _page(conn, ctx, Filters(), portfolio_id)
            if not page.items:
                raise HTTPException(404, "Unknown portfolio")
            return PortfolioDetail(context=ctx, portfolio=page.items[0])

    return router
