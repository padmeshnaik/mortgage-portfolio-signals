"""Retrospective December comparisons on a fixed synthetic release."""

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Literal

from .annual_panel import MISSING_SNAPSHOTS, PANEL, annual_history, annual_snapshot
from .availability import Availability
from .evaluation import evaluate
from .outcomes import measure
from .parameters import DEMO_RELEASE, Parameters, add_months
from .preprocessing import preprocess
from .ranking import METHODS, Ranking, rank
from .synthetic import (
    BUCKETS,
    BUFFER,
    CUTOFF,
    HORIZON,
    demo_origins,
    demo_rows,
    history,
)


@dataclass(frozen=True)
class Plan:
    cohort: Literal["preceding_five", "fixed", "pilot"]
    first_year: int
    last_year: int
    holdout_start: int | None
    first_vintage: int | None
    last_vintage: int | None
    k: int
    min_active: int
    dpd: int
    method_a: str
    method_b: str

    def __post_init__(self) -> None:
        if not 2004 <= self.first_year <= self.last_year <= 2012:
            raise ValueError("unsupported annual range")
        if self.holdout_start is not None and not (
            self.first_year < self.holdout_start <= self.last_year
        ):
            raise ValueError("holdout must follow development")
        if not (
            1 <= self.k <= 100 and 1 <= self.min_active <= 60 and self.dpd in BUCKETS
        ):
            raise ValueError("unsupported thresholds")
        if self.method_a == self.method_b or not {self.method_a, self.method_b} <= set(
            METHODS
        ):
            raise ValueError("expected two distinct methods")
        if self.cohort == "preceding_five":
            if self.first_vintage is not None or self.last_vintage is not None:
                raise ValueError("rolling years are derived at each snapshot")
        elif self.cohort in ("fixed", "pilot"):
            if (
                self.first_vintage is None
                or self.last_vintage is None
                or not 1999 <= self.first_vintage <= self.last_vintage <= 2011
            ):
                raise ValueError("unsupported vintage range")
            if self.cohort == "pilot" and (
                self.first_year,
                self.last_year,
                self.first_vintage,
                self.last_vintage,
                self.k,
                self.min_active,
                self.dpd,
            ) != (2009, 2009, 2007, 2007, 10, 1, 90):
                raise ValueError("pilot settings are fixed")
        else:
            raise ValueError("unsupported cohort")

    def vintages(self, year: int) -> tuple[int, int]:
        if self.first_vintage is None or self.last_vintage is None:
            return year - 5, year - 1
        return self.first_vintage, self.last_vintage


DEFAULT = Plan("preceding_five", 2004, 2012, 2009, None, None, 10, 1, 90, *METHODS[:2])
PILOT = Plan("pilot", 2009, 2009, None, 2007, 2007, 10, 1, 90, *METHODS[:2])


@dataclass(frozen=True)
class Policy:
    dataset: str
    release: str
    cutoff: str
    delay_months: int
    horizon_months: int
    seed: int
    retrospective: bool
    information_cutoff: str | None = None


def policy(plan: Plan) -> Policy:
    dataset = "synthetic-pilot-v1" if plan.cohort == "pilot" else PANEL
    return Policy(dataset, DEMO_RELEASE.name, CUTOFF, BUFFER, HORIZON, 42, True, CUTOFF)


@dataclass(frozen=True)
class AnnualMethod:
    ranking: Ranking
    selected_loss_cents: int
    capture_pct: float | None
    stability_pct: float | None


@dataclass(frozen=True)
class Year:
    run_id: str
    snapshot: str
    first_vintage: int
    last_vintage: int
    window_start: str
    horizon_end: str
    required_through: str
    exclusion: str | None
    population: int | None
    loans: int | None
    trivial: bool
    input_digest: str | None
    total_loss_cents: int | None
    unknown_balance_cents: int | None
    coverage_pct: float | None
    difference_cents: int | None
    overlap_pct: float | None
    methods: list[AnnualMethod]


@dataclass(frozen=True)
class Summary:
    method: str
    mean_capture_pct: float | None
    pooled_capture_pct: float | None
    pooled_selected_cents: int | None


@dataclass(frozen=True)
class Period:
    years: list[Year]
    included: list[str]
    pooled_total_cents: int | None
    summaries: list[Summary]


def _overlap(a: Ranking, b: Ranking) -> float:
    return 100 * len(set(a.selected).intersection(b.selected)) / len(a.selected)


def annual(run_id: str, plan: Plan, year: int) -> Year:
    if not plan.first_year <= year <= plan.last_year:
        raise ValueError("snapshot outside protocol")
    first, last = plan.vintages(year)
    month = f"{year}12"
    release = policy(plan)
    end = add_months(month, release.horizon_months)
    row = Year(
        run_id,
        month,
        first,
        last,
        add_months(month, 1),
        end,
        add_months(end, release.delay_months),
        exclusion=None,
        population=None,
        loans=None,
        trivial=False,
        input_digest=None,
        total_loss_cents=None,
        unknown_balance_cents=None,
        coverage_pct=None,
        difference_cents=None,
        overlap_pct=None,
        methods=[],
    )
    if end > release.cutoff:
        return replace(row, exclusion="Incomplete performance window")
    if (
        not release.information_cutoff
        or row.required_through > release.information_cutoff
    ):
        return replace(row, exclusion="Disclosure delay extends beyond cutoff")
    if last >= year:
        return replace(row, exclusion="Vintage range includes an unfinished year")
    if month in MISSING_SNAPSHOTS:
        return replace(row, exclusion="Missing December snapshot coverage")

    params = Parameters(
        vintage=first,
        snapshot=month,
        horizon=release.horizon_months,
        serious_bucket=BUCKETS[plan.dpd],
        min_active=plan.min_active,
        k=plan.k,
        seed=release.seed,
    )
    if plan.cohort == "pilot":
        origins = demo_origins()
        snapshot = preprocess(
            params, origins, demo_rows(params, {o.loan_id for o in origins})
        )
        snapshot = replace(snapshot, metadata=replace(snapshot.metadata, run_id=run_id))
        load = history
    else:
        snapshot = annual_snapshot(run_id, params, last)
        load = annual_history

    population = len({loan.portfolio_id for loan in snapshot.loans})
    row = replace(
        row,
        population=population,
        loans=len(snapshot.loans),
        trivial=population == plan.k,
        input_digest=snapshot.metadata.input_digest,
    )
    if population < plan.k:
        return replace(row, exclusion="Fewer eligible portfolios than K")
    frozen = rank(snapshot)
    timing = Availability(
        "synthetic_as_of",
        end,
        release.cutoff,
        release.information_cutoff,
        row.required_through,
        True,
    )
    outcomes = measure(
        frozen, load(frozen.starting_ids, params), availability=timing
    ).portfolios
    unknown = sum(item.unknown_balance_cents for item in outcomes)
    balance = sum(item.starting_balance_cents for item in outcomes)
    row = replace(
        row,
        unknown_balance_cents=unknown,
        coverage_pct=100 * (balance - unknown) / balance,
    )
    if any(item.disclosed_net_loss_cents is None for item in outcomes):
        return replace(row, exclusion="Entirely unknown portfolio outcome")

    comparisons = evaluate(frozen, outcomes)
    by_method = {r.method: r for r in frozen.rankings}
    methods = [
        AnnualMethod(
            by_method[c.method],
            c.selected_net_loss_cents,
            float(c.capture_pct) if c.capture_pct is not None else None,
            None,
        )
        for c in comparisons
    ]
    losses = {m.ranking.method: m.selected_loss_cents for m in methods}
    return replace(
        row,
        total_loss_cents=comparisons[0].total_net_loss_cents,
        exclusion=comparisons[0].capture_unavailable_reason,
        difference_cents=losses[plan.method_b] - losses[plan.method_a],
        overlap_pct=_overlap(by_method[plan.method_a], by_method[plan.method_b]),
        methods=methods,
    )


def summarize(years: list[Year]) -> Period:
    """Keep the earliest usable window when later windows risk repeating outcomes."""
    if len({y.run_id for y in years}) > 1 or len({y.snapshot for y in years}) != len(
        years
    ):
        raise ValueError("expected distinct snapshots within one run")
    rows: list[Year] = []
    included: list[str] = []
    totals = {method: [] for method in METHODS}
    previous: dict[str, Ranking] = {}
    prior_snapshot = last_end = ""
    denominator = 0
    budget = None
    for row in sorted(years, key=lambda y: y.snapshot):
        total = row.total_loss_cents
        if row.exclusion is not None:
            rows.append(row)
            continue
        if total is None or total <= 0:
            raise ValueError("expected explicit exclusion for unavailable capture")
        if row.window_start <= last_end:
            rows.append(
                replace(
                    row, exclusion="Overlapping horizon • possible repeated outcomes"
                )
            )
            continue
        if tuple(m.ranking.method for m in row.methods) != METHODS:
            raise ValueError("inconsistent comparison methods")
        adjacent = prior_snapshot and add_months(prior_snapshot, 12) == row.snapshot
        updated = []
        for item in row.methods:
            ranking = item.ranking
            method = ranking.method
            budget = budget or len(ranking.selected)
            if (
                not budget
                or len(ranking.selected) != budget
                or item.capture_pct is None
            ):
                raise ValueError("inconsistent K or missing capture")
            stability = _overlap(ranking, previous[method]) if adjacent else None
            updated.append(replace(item, stability_pct=stability))
            previous[method] = ranking
            totals[method].append((item.selected_loss_cents, total))
        denominator += total
        included.append(row.snapshot)
        rows.append(replace(row, methods=updated))
        last_end, prior_snapshot = row.horizon_end, row.snapshot

    summaries = []
    for method, pairs in totals.items():
        if denominator <= 0 or not pairs:
            summaries.append(Summary(method, None, None, None))
            continue
        selected = sum(n for n, _ in pairs)
        mean = sum(Fraction(100 * n, d) for n, d in pairs) / len(pairs)
        summaries.append(
            Summary(method, float(mean), 100 * selected / denominator, selected)
        )
    return Period(rows, included, denominator or None, summaries)


def evaluate_period(run_id: str, plan: Plan, *, holdout: bool = False) -> Period:
    boundary = plan.holdout_start or plan.last_year + 1
    years = (
        range(boundary, plan.last_year + 1)
        if holdout
        else range(plan.first_year, boundary)
    )
    if not years:
        raise ValueError("period not configured")
    return summarize([annual(run_id, plan, y) for y in years])
