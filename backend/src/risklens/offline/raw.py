"""Scan the declared performance layout twice, without a date filter."""

import csv
from collections.abc import Iterator
from itertools import batched
from pathlib import Path

from ..engine.availability import retrospective
from ..engine.evaluation import evaluate
from ..engine.loader import Observation, Origination, SnapshotRow
from ..engine.outcomes import measure
from ..engine.parameters import add_months
from ..engine.preprocessing import preprocess
from ..engine.ranking import FrozenRun, rank
from .audit import Audit
from .inputs import Inputs, Invalid, location, optional_cents, require, text
from .saved import PILOT, Saved

CHUNK_SIZE = 200_000
BASE = "data/raw/2007/"


def _records(path: Path, width: int) -> Iterator[tuple[str, ...]]:
    def project(row: list[str]) -> tuple[str, ...]:
        require(len(row) == width, "raw_field_count_mismatch")
        return tuple(field.strip() for field in row)

    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter="|", quoting=csv.QUOTE_NONE, strict=True)
        for chunk in batched(map(project, reader), CHUNK_SIZE):
            yield from chunk


def _paths(source: Inputs, override: str | None) -> tuple[Path, Path]:
    origin = location(source.root, BASE + "originations.psv")
    require(origin.is_file(), "missing_origination")
    choices = {"svcg": "servicing.psv", "perf": "performance.psv"}
    if override:
        require(override in choices, "invalid_performance_choice")
        path = location(source.root, BASE + choices[override])
        require(path.is_file(), "missing_chosen_performance")
        return origin, path
    paths = [location(source.root, BASE + filename) for filename in choices.values()]
    found = [path for path in paths if path.is_file()]
    require(bool(found), "missing_performance")
    require(len(found) == 1, "ambiguous_performance")
    return origin, found[0]


def _starting(path: Path, width: int, audit: Audit) -> Iterator[SnapshotRow]:
    seen: set[str] = set()
    for key, month, upb, status, code, effective, _, _ in _records(path, width):
        text(key)
        add_months(month)
        if month != PILOT.snapshot:
            continue
        require(key not in seen, "duplicate_raw_snapshot_identity")
        seen.add(key)
        audit.counts["raw_snapshot_rows"] += 1
        if status in ("RA", "XX"):
            audit.counts["special_status_excluded"] += 1
        yield SnapshotRow(key, month, optional_cents(upb), status, code, effective)


def _freeze(source: Inputs, origin: Path, path: Path, audit: Audit) -> FrozenRun:
    if source.widths is None:
        raise Invalid("missing_widths")
    a, b = source.widths
    origins = {}
    for key, state in _records(origin, a):
        text(key)
        require(key not in origins, "duplicate_origination_identity")
        origins[key] = Origination(key, state)
    require(bool(origins), "empty_origination")
    audit.counts["originations"] = len(origins)
    cohort = preprocess(PILOT, origins.values(), _starting(path, b, audit))
    audit.counts.update(cohort.exclusion_counts)
    audit.counts["excluded_total"] = cohort.excluded
    audit.counts["excluded_multiple_reasons"] = sum(cohort.overlapping.values())
    audit.counts["eligible"] = len(cohort.loans)
    require(
        len({loan.portfolio_id for loan in cohort.loans}) > PILOT.k,
        "insufficient_raw_portfolios",
    )
    frozen = rank(cohort)
    audit.stricter(source, frozen, "raw")
    return frozen


def _timeline(
    path: Path,
    width: int,
    ids: frozenset[str],
    events: dict[str, tuple[str, str, int | None]],
    audit: Audit,
) -> Iterator[Observation]:
    first, last = PILOT.window
    for key, month, _, _, code, effective, loss, defect in _records(path, width):
        if key not in ids:
            continue
        # Validate every coded exit before windowing, even after the last horizon month.
        if code:
            try:
                add_months(effective)
            except ValueError:
                raise Invalid("invalid_exit_month") from None
        elif effective:
            audit.strict["date_without_exit_code"] = (
                int(audit.strict.get("date_without_exit_code", 0)) + 1
            )
        if month != last and not (code or defect or effective or loss):
            continue
        amount = optional_cents(loss)
        if code and first <= effective <= last:
            require(key not in events, "repeated_window_exit")
            events[key] = (code.zfill(2), effective, amount)
        yield Observation(key, month, code, effective, amount, defect, None)


def reconcile_raw(
    source: Inputs, saved: Saved, audit: Audit, override: str | None
) -> None:
    origin, path = _paths(source, override)
    raw = _freeze(source, origin, path, audit)
    raw_loans = {loan.loan_id: loan for loan in raw.snapshot.loans}
    saved_loans = {loan.loan_id: loan for loan in saved.frozen.snapshot.loans}
    audit.keys("raw_cohort", raw_loans.keys(), saved_loans.keys())
    for key in raw_loans.keys() & saved_loans.keys():
        audit.check("raw_starting_loan", raw_loans[key], saved_loans[key])
    audit.check("raw_scores", raw.scores, saved.frozen.scores)
    for a, b in zip(raw.rankings, saved.frozen.rankings, strict=True):
        audit.check("raw_ranks", a.ordered, b.ordered)
        audit.check("raw_top_ten", set(a.selected), set(b.selected))
        audit.check("raw_cutoff_ties", a.cutoff_tie, b.cutoff_tie)

    events: dict[str, tuple[str, str, int | None]] = {}
    if source.widths is None:
        raise Invalid("missing_widths")
    outcomes = measure(
        raw,
        _timeline(path, source.widths[1], raw.starting_ids, events, audit),
        availability=retrospective(PILOT),
    )
    audit.counts["reporting_effective_mismatch"] = sum(
        a.reporting_mismatch for a in outcomes.audit
    )
    audit.counts["defect_with_amount"] = sum(
        a.defect_with_amount for a in outcomes.audit
    )
    audit.counts["observed_final_month"] = sum(r.seen_at_end for r in outcomes.loans)
    audit.counts["window_exits"] = len(events)
    for item in outcomes.loans:
        audit.counts["reason_" + item.reason] += 1
        audit.check(
            "consistent_exit_evidence",
            item.reason != "inconsistent_exit_evidence",
            True,
        )
        key = item.loan.loan_id
        original = saved.outcomes.get(key)
        if original is None:
            continue
        audit.check("raw_outcome_class", item.status, original.status)
        audit.check("raw_known_loss_cents", item.known_loss_cents, original.loss)
        if original.seen is not None:
            audit.check("raw_end_observation", item.seen_at_end, original.seen)
        if original.event is not None:
            audit.check("raw_event", events.get(key, ("", "", None)), original.event)

    saved_totals = {p.portfolio_id: p for p in saved.portfolios}
    audit.keys(
        "raw_portfolios",
        {p.portfolio_id for p in outcomes.portfolios},
        saved_totals.keys(),
    )
    for portfolio in outcomes.portfolios:
        match = saved_totals.get(portfolio.portfolio_id)
        if match:
            for field in (
                "starting_loans",
                "starting_balance_cents",
                "unknown_loans",
                "unknown_balance_cents",
                "disclosed_net_loss_cents",
            ):
                audit.check(
                    "raw_" + field, getattr(portfolio, field), getattr(match, field)
                )
    require(
        all(p.disclosed_net_loss_cents is not None for p in outcomes.portfolios),
        "entirely_unknown_raw_portfolio",
    )
    for observed, expected in zip(
        evaluate(raw, outcomes.portfolios),
        evaluate(saved.frozen, saved.portfolios),
        strict=True,
    ):
        audit.check("raw_comparison", observed, expected)
