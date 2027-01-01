"""Reconstruct the pilot from the saved starting cohort and loan outcomes."""

import re
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from ..engine.evaluation import evaluate
from ..engine.metadata import RunMetadata
from ..engine.outcomes import OTHER, QUALIFYING, PortfolioOutcome
from ..engine.parameters import Parameters, add_months
from ..engine.preprocessing import Loan, Snapshot
from ..engine.ranking import METHODS, FrozenRun, rank
from .audit import Audit
from .inputs import (
    Inputs,
    Row,
    blank,
    cents,
    flag,
    integer,
    optional_cents,
    rate,
    require,
    text,
)

PILOT = Parameters()
OBSERVED = "observed_no_qualifying_exit"


@dataclass(frozen=True)
class SavedOutcome:
    status: str
    loss: int | None
    seen: bool | None
    event: tuple[str, str, int | None] | None


@dataclass(frozen=True)
class Saved:
    frozen: FrozenRun
    outcomes: dict[str, SavedOutcome]
    portfolios: tuple[PortfolioOutcome, ...]


def _snapshot(source: Inputs, audit: Audit) -> FrozenRun:
    loans = []
    ids: set[str] = set()
    columns = (
        "loan_id property_state current_upb bucket portfolio_id snapshot_month "
        "seriously_behind affected_balance"
    )
    for row in source.rows("snapshot", columns):
        key = text(row["loan_id"])
        require(key not in ids, "duplicate_snapshot_identity")
        ids.add(key)
        state = text(row["property_state"])
        balance = cents(row["current_upb"])
        bucket = integer(row["bucket"])
        require(
            bool(re.fullmatch("[A-Z]{2}", state)) and balance > 0 and bucket >= 0,
            "ineligible_saved_loan",
        )
        portfolio = f"{state}_{PILOT.vintage}"
        serious = bucket >= PILOT.serious_bucket
        audit.check("snapshot_month", text(row["snapshot_month"]), PILOT.snapshot)
        audit.check("snapshot_portfolio", text(row["portfolio_id"]), portfolio)
        audit.check("serious_flag", flag(row["seriously_behind"]), serious)
        audit.check(
            "affected_cents", cents(row["affected_balance"]), balance if serious else 0
        )
        loans.append(Loan(key, portfolio, balance, bucket))
    # A private in-memory run key is sufficient for the single fixed snapshot.
    metadata = RunMetadata(PILOT, "offline", "offline", "offline")
    require(
        len({loan.portfolio_id for loan in loans}) > PILOT.k,
        "insufficient_portfolios_for_cutoff",
    )
    frozen = rank(Snapshot(metadata, tuple(loans), ()))
    audit.counts.update(starting_loans=len(ids), portfolios=len(frozen.scores))
    audit.ties.update({r.method: r.cutoff_tie for r in frozen.rankings})
    audit.stricter(source, frozen, "saved")
    return frozen


def _outcome(row: Row, audit: Audit) -> SavedOutcome:
    status = text(row["outcome_status"])
    loss = optional_cents(row["known_loss"])
    seen = flag(row["seen_at_end"]) if "seen_at_end" in row else None
    if status == OBSERVED and seen is not None:
        audit.check("end_observation", seen, True)
    event = None
    if "exit_code" in row:
        code = "" if blank(row["exit_code"]) else text(row["exit_code"]).zfill(2)
        month = "" if blank(row["exit_month"]) else text(row["exit_month"])
        amount = optional_cents(row["actual_loss"])
        event = (code, month, amount)
        if code:
            first, last = PILOT.window
            require(first <= add_months(month) <= last, "invalid_saved_event_window")
            if code in QUALIFYING:
                expected = (
                    "disclosed_loss"
                    if amount is not None
                    else "qualifying_missing_loss"
                )
                expected_loss = amount
            elif code == "01":
                expected, expected_loss = "normal_payoff", 0
            else:
                expected, expected_loss = OTHER, None
            audit.check("event_class", status, expected)
            audit.check("event_loss_cents", loss, expected_loss)
        else:
            audit.check("orphan_event_fields", bool(month) or amount is not None, False)
            audit.check("no_event_class", status in (OBSERVED, OTHER), True)
            if status != OBSERVED and seen is not None:
                audit.check("end_observation", status == OBSERVED, seen)
    if status == "disclosed_loss":
        audit.check("disclosed_amount_present", loss is not None, True)
    elif status in (OBSERVED, "normal_payoff"):
        audit.check("known_zero", loss, 0)
    elif status in (OTHER, "qualifying_missing_loss"):
        audit.check("unknown_is_null", loss, None)
    else:
        require(False, "invalid_outcome_class")
    return SavedOutcome(status, loss, seen, event)


def _loans(source: Inputs, frozen: FrozenRun, audit: Audit) -> dict[str, SavedOutcome]:
    starting = {loan.loan_id: loan for loan in frozen.snapshot.loans}
    outcomes: dict[str, SavedOutcome] = {}
    required = (
        "loan_id portfolio_id current_upb outcome_status known_loss "
        "unknown unknown_start_balance"
    )
    optional = "exit_code exit_month actual_loss seen_at_end snapshot_month"
    for row in source.rows("loans", required, optional):
        key = text(row["loan_id"])
        require(key not in outcomes, "duplicate_outcome_identity")
        event_fields = {"exit_code", "exit_month", "actual_loss"} & row.keys()
        require(len(event_fields) in (0, 3), "partial_saved_event_schema")
        item = _outcome(row, audit)
        outcomes[key] = item
        if key not in starting:
            continue
        loan = starting[key]
        if "snapshot_month" in row:
            audit.check("outcome_month", text(row["snapshot_month"]), PILOT.snapshot)
        audit.check("loan_portfolio", text(row["portfolio_id"]), loan.portfolio_id)
        audit.check("loan_balance_cents", cents(row["current_upb"]), loan.balance_cents)
        audit.check("loan_unknown", flag(row["unknown"]), item.loss is None)
        audit.check(
            "loan_unknown_cents",
            cents(row["unknown_start_balance"]),
            loan.balance_cents if item.loss is None else 0,
        )
        audit.counts["saved_rows_with_event_columns"] += item.event is not None
        audit.counts["saved_rows_with_followup_flag"] += item.seen is not None
        audit.counts["unknown_loans"] += item.loss is None
    audit.keys("loan_outcomes", outcomes.keys(), starting.keys())
    require(starting.keys() == outcomes.keys(), "loan_universe_mismatch")
    return outcomes


def _totals(
    frozen: FrozenRun, outcomes: dict[str, SavedOutcome]
) -> tuple[PortfolioOutcome, ...]:
    groups: dict[str, list[Loan]] = defaultdict(list)
    for loan in frozen.snapshot.loans:
        groups[loan.portfolio_id].append(loan)
    totals = []
    for portfolio, loans in groups.items():
        known = [v for loan in loans if (v := outcomes[loan.loan_id].loss) is not None]
        unknown = [loan for loan in loans if outcomes[loan.loan_id].loss is None]
        totals.append(
            PortfolioOutcome(
                "offline",
                PILOT.snapshot,
                portfolio,
                len(loans),
                sum(loan.balance_cents for loan in loans),
                sum(known) if known else None,
                len(unknown),
                sum(loan.balance_cents for loan in unknown),
            )
        )
    return tuple(totals)


def _compare_table(
    source: Inputs,
    audit: Audit,
    table: str,
    expected: dict[str, dict[str, Any]],
    parsers: dict,
    optional: str = "",
) -> None:
    key = "method" if table == "comparison" else "portfolio_id"
    seen: set[str] = set()
    required = [key] + [field for field in parsers if field not in optional.split()]
    for row in source.rows(table, " ".join(required), optional):
        name = text(row[key])
        require(name not in seen, "duplicate_" + table + "_key")
        seen.add(name)
        if name in expected:
            for field, parse in parsers.items():
                if field in row:
                    audit.check(
                        table + "_" + field, parse(row[field]), expected[name][field]
                    )
    audit.keys(table, seen, expected.keys())


def _rankings(source: Inputs, frozen: FrozenRun, audit: Audit) -> None:
    scores = {s.portfolio_id: s for s in frozen.scores}
    expected = {
        (r.method, name): i
        for r in frozen.rankings
        for i, name in enumerate(r.ordered, 1)
    }
    seen: set[tuple[str, str]] = set()
    cutoff: dict[tuple[str, int], int | Fraction] = {}
    positions: set[tuple[str, int]] = set()
    fields = "snapshot_month portfolio_id method score rank selected"
    for row in source.rows("rankings", fields, "cutoff_tie"):
        method, name = text(row["method"]), text(row["portfolio_id"])
        key = (method, name)
        require(key not in seen, "duplicate_ranking_key")
        seen.add(key)
        if key not in expected:
            continue
        pos = integer(row["rank"])
        audit.check("duplicate_position", (method, pos) in positions, False)
        positions.add((method, pos))
        audit.check("ranking_month", text(row["snapshot_month"]), PILOT.snapshot)
        audit.check("rank", pos, expected[key])
        audit.check("membership", flag(row["selected"]), expected[key] <= PILOT.k)
        audit.check("rank_membership", pos <= PILOT.k, expected[key] <= PILOT.k)
        value = rate(row["score"]) if method.endswith("_rate") else cents(row["score"])
        require(value is not None, "missing_ranking_score")
        audit.check("ranking_score", value, getattr(scores[name], method))
        if pos in (PILOT.k, PILOT.k + 1):
            cutoff[method, pos] = value
        if "cutoff_tie" in row:
            audit.check("reported_tie", flag(row["cutoff_tie"]), audit.ties[method])
    audit.keys("rankings", seen, expected.keys())
    for method in METHODS:
        left, right = cutoff.get((method, PILOT.k)), cutoff.get((method, PILOT.k + 1))
        observed = None if left is None or right is None else left == right
        audit.check("cutoff_tie", observed, audit.ties[method])


def reconcile(source: Inputs, audit: Audit) -> Saved:
    frozen = _snapshot(source, audit)
    scores = {
        s.portfolio_id: dict(
            snapshot_month=PILOT.snapshot,
            loan_count=s.n,
            behind_count=s.d,
            total_balance=s.b,
            behind_balance=s.u,
            count_rate=s.count_rate,
            balance_rate=s.balance_rate,
        )
        for s in frozen.scores
    }
    _compare_table(
        source,
        audit,
        "scores",
        scores,
        dict(
            snapshot_month=text,
            loan_count=integer,
            behind_count=integer,
            total_balance=cents,
            behind_balance=cents,
            count_rate=rate,
            balance_rate=rate,
        ),
    )
    _rankings(source, frozen, audit)
    outcomes = _loans(source, frozen, audit)
    totals = _totals(frozen, outcomes)
    portfolios = {
        p.portfolio_id: dict(
            starting_loans=p.starting_loans,
            starting_balance=p.starting_balance_cents,
            unknown_loans=p.unknown_loans,
            unknown_start_balance=p.unknown_balance_cents,
            unknown_balance_share=p.unknown_balance_share,
            disclosed_net_loss=p.disclosed_net_loss_cents,
            snapshot_month=PILOT.snapshot,
        )
        for p in totals
    }
    _compare_table(
        source,
        audit,
        "portfolios",
        portfolios,
        dict(
            starting_loans=integer,
            starting_balance=cents,
            unknown_loans=integer,
            unknown_start_balance=cents,
            unknown_balance_share=rate,
            disclosed_net_loss=optional_cents,
            snapshot_month=text,
        ),
        "snapshot_month",
    )
    require(
        all(p.disclosed_net_loss_cents is not None for p in totals),
        "entirely_unknown_portfolio",
    )
    comparisons = {
        r.method: dict(
            portfolios_reviewed=r.portfolios_reviewed,
            selected_net_loss=r.selected_net_loss_cents,
            selected_balance=r.selected_balance_cents,
            selected_unknown_balance=r.selected_unknown_balance_cents,
            selected_unknown_balance_pct=r.selected_unknown_balance_pct,
            selected_unknown_loans=r.selected_unknown_loans,
            capture_pct=r.capture_pct,
            total_net_loss=r.total_net_loss_cents,
            snapshot_month=PILOT.snapshot,
        )
        for r in evaluate(frozen, totals)
    }
    _compare_table(
        source,
        audit,
        "comparison",
        comparisons,
        dict(
            portfolios_reviewed=integer,
            selected_net_loss=cents,
            selected_balance=cents,
            selected_unknown_balance=cents,
            selected_unknown_balance_pct=rate,
            capture_pct=rate,
            selected_unknown_loans=integer,
            total_net_loss=cents,
            snapshot_month=text,
        ),
        "selected_unknown_loans total_net_loss snapshot_month",
    )
    return Saved(frozen, outcomes, totals)
