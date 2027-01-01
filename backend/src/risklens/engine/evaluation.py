"""Evaluate a single frozen run against exactly one outcome per portfolio."""

from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction

from .outcomes import PortfolioOutcome
from .ranking import METHODS, FrozenRun


@dataclass(frozen=True)
class Comparison:
    method: str
    portfolios_reviewed: int
    selected_net_loss_cents: int
    total_net_loss_cents: int
    capture_pct: Fraction | None
    capture_unavailable_reason: str | None
    selected_balance_cents: int
    selected_unknown_balance_cents: int
    selected_unknown_loans: int
    selected_unknown_balance_pct: Fraction
    selected_coverage_pct: Fraction


def evaluate(
    run: FrozenRun, portfolios: Iterable[PortfolioOutcome]
) -> tuple[Comparison, ...]:
    meta = run.snapshot.metadata
    scores = {s.portfolio_id: s for s in run.scores}
    by_id: dict[str, PortfolioOutcome] = {}
    losses: dict[str, int] = {}
    for row in portfolios:
        if (row.run_id, row.snapshot) != (meta.run_id, meta.params.snapshot):
            raise ValueError("foreign run or snapshot")
        key = row.portfolio_id
        if key in by_id:
            raise ValueError("duplicate portfolio outcome")
        if key not in scores:
            raise ValueError("unexpected portfolio outcome")
        if (row.starting_loans, row.starting_balance_cents) != (
            scores[key].n,
            scores[key].b,
        ):
            raise ValueError("starting population mismatch")
        if (
            row.disclosed_net_loss_cents is None
            or row.unknown_loans == row.starting_loans
        ):
            raise ValueError("entirely unknown portfolio")
        by_id[key] = row
        losses[key] = row.disclosed_net_loss_cents
    if by_id.keys() != scores.keys():
        raise ValueError("missing portfolio outcomes")

    # Sum the unique right side before expanding to the four selection methods.
    total = sum(losses.values())
    if tuple(r.method for r in run.rankings) != METHODS:
        raise ValueError("missing or repeated ranking method")
    results = []
    for ranking in run.rankings:
        if (
            len(ranking.ordered) != len(scores)
            or set(ranking.ordered) != scores.keys()
            or ranking.selected != ranking.ordered[: meta.params.k]
        ):
            raise ValueError("ranking universe or selection mismatch")
        selected = [by_id[key] for key in ranking.selected]
        loss = sum(losses[key] for key in ranking.selected)
        balance = sum(row.starting_balance_cents for row in selected)
        unknown = sum(row.unknown_balance_cents for row in selected)
        results.append(
            Comparison(
                ranking.method,
                len(selected),
                loss,
                total,
                Fraction(100 * loss, total) if total > 0 else None,
                None if total > 0 else "total disclosed net loss is nonpositive",
                balance,
                unknown,
                sum(row.unknown_loans for row in selected),
                Fraction(100 * unknown, balance),
                Fraction(100 * (balance - unknown), balance),
            )
        )
    return tuple(results)
