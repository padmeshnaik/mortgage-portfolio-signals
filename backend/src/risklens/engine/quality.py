"""Versioned aggregate checks. No input values or exception messages in findings."""

from collections import Counter, defaultdict
from dataclasses import dataclass, fields, replace
from fractions import Fraction
from typing import Literal

from .availability import Availability, synthetic_policy
from .loader import Observation, Origination, SnapshotRow
from .outcomes import QUALIFYING, measure
from .parameters import DEMO_RELEASE, Parameters, add_months
from .pipeline import Result, SyntheticSource
from .preprocessing import Loan, preprocess
from .ranking import METHODS

VERSION = "2.0"
Severity = Literal["blocking", "warning", "info"]
Status = Literal["passed", "failed", "skipped", "unavailable"]


@dataclass(frozen=True)
class Rule:
    name: str
    phase: str
    severity: Severity
    explanation: str
    unit: Literal["rows", "cents"] = "rows"


RULES = (
    Rule(
        "selected_financials",
        "evaluation",
        "blocking",
        "Reconcile selections to signed cents, counts, capture and coverage.",
    ),
    Rule(
        "availability",
        "outcomes",
        "blocking",
        "Require the synthetic release policy or the legacy preset exception.",
    ),
    Rule(
        "inconsistent_exit_evidence",
        "outcomes",
        "blocking",
        "An amount or date without a matching exit code cannot establish zero.",
    ),
    Rule(
        "disclosure_unavailable",
        "outcomes",
        "warning",
        "Qualifying amounts without disclosure evidence by the information cutoff.",
    ),
    Rule(
        "input_layout",
        "input",
        "blocking",
        "Typed origination, snapshot and monthly fields match the synthetic layout.",
    ),
    Rule(
        "release_version",
        "input",
        "blocking",
        "The release and engine version match the supported synthetic dictionaries.",
    ),
    Rule(
        "input_hash",
        "input",
        "blocking",
        "Rebuild the snapshot digest from ordered inputs and "
        "verify the frozen cohort and audit.",
    ),
    Rule(
        "unique_loan_ids",
        "cohort",
        "blocking",
        "Count duplicate IDs within each origination and snapshot "
        "file. Repeated monthly IDs are expected.",
    ),
    Rule(
        "unmatched_joins",
        "cohort",
        "warning",
        "Snapshot rows without a matching origination are excluded.",
    ),
    Rule(
        "distinct_excluded",
        "cohort",
        "info",
        "Distinct snapshot rows removed by one or more eligibility rules.",
    ),
    Rule(
        "overlapping_exclusions",
        "cohort",
        "info",
        "Excluded rows with multiple reasons, counted once per row.",
    ),
    Rule(
        "state_dictionary",
        "cohort",
        "warning",
        "Rows with malformed or unrecognized jurisdictions under "
        "the synthetic release.",
    ),
    Rule(
        "status_dictionary",
        "cohort",
        "warning",
        "Nonnumeric and out-of-dictionary statuses, including excluded RA and XX.",
    ),
    Rule(
        "counts",
        "ranking",
        "blocking",
        "Portfolios violating N ≥ D ≥ 0 or having no active loans.",
    ),
    Rule(
        "balances",
        "ranking",
        "blocking",
        "Portfolios violating B ≥ U ≥ 0 or having no positive starting balance.",
    ),
    Rule(
        "ranking_inputs",
        "ranking",
        "blocking",
        "Ranking uses only the snapshot loan projection. Verify "
        "scores and order without outcome fields.",
    ),
    Rule(
        "balance_reconciliation",
        "ranking",
        "blocking",
        "Reconcile portfolio N, D, B and U to the starting loans "
        "and outcome population.",
    ),
    Rule(
        "rank_ties",
        "ranking",
        "info",
        "Portfolio-method scores shared by at least two "
        "portfolios, compared before rounding.",
    ),
    Rule(
        "cutoff_ties",
        "ranking",
        "info",
        "Methods with equal scores at K and K+1. Skip when K covers the population.",
    ),
    Rule(
        "unique_top_k",
        "ranking",
        "blocking",
        "Each of the four methods must select exactly K distinct "
        "eligible portfolios in frozen order.",
    ),
    Rule(
        "duplicate_exits",
        "outcomes",
        "blocking",
        "Excess terminations per starting loan inside the effective-month window.",
    ),
    Rule(
        "malformed_months",
        "outcomes",
        "blocking",
        "Invalid reporting months or missing or malformed effective months on exits.",
    ),
    Rule(
        "reporting_differences",
        "outcomes",
        "warning",
        "Exits whose reporting and effective months differ. "
        "Effective month defines inclusion.",
    ),
    Rule(
        "defects",
        "outcomes",
        "warning",
        "Observations with both a populated defect date and a "
        "reported amount, including zero.",
    ),
    Rule(
        "horizon_follow_up",
        "outcomes",
        "warning",
        "Loans without an in-window exit or a final-month observation.",
    ),
    Rule(
        "final_month_observed",
        "outcomes",
        "info",
        "Starting loans observed in the final horizon month, "
        "regardless of earlier gaps.",
    ),
    Rule(
        "continuous_reporting",
        "outcomes",
        "info",
        "Starting loans observed in every horizon month. Early "
        "exits may shorten histories.",
    ),
    Rule(
        "unknown_count",
        "outcomes",
        "info",
        "Starting loans with unknown disposition loss. Missing amounts remain unknown.",
    ),
    Rule(
        "unknown_balance",
        "outcomes",
        "info",
        "Starting principal with unknown outcomes divided by all "
        "starting principal, in cents.",
        "cents",
    ),
    Rule(
        "qualifying_missing",
        "outcomes",
        "warning",
        "Qualifying exits without a signed amount. A reported zero is known.",
    ),
    Rule(
        "modification_history",
        "outcomes",
        "info",
        "No modification history is mapped in this synthetic release.",
    ),
    Rule(
        "outcome_reconciliation",
        "evaluation",
        "blocking",
        "Reconcile classifications, observations, unknown "
        "exposure and signed portfolio totals.",
    ),
    Rule(
        "denominator",
        "evaluation",
        "blocking",
        "All four denominators must equal signed loss summed once "
        "per distinct eligible portfolio.",
    ),
)
REGISTRY = {rule.name: rule for rule in RULES}


@dataclass(frozen=True)
class Check(Rule):
    run_id: str = ""
    snapshot_month: str = ""
    rule_version: str = VERSION
    status: Status = "unavailable"
    passed: bool | None = None
    numerator: int | None = None
    denominator: int | None = None
    count: int | None = None


def unavailable(run_id: str, snapshot: str) -> dict[str, Check]:
    return {
        r.name: Check(**vars(r), run_id=run_id, snapshot_month=snapshot) for r in RULES
    }


class PublicationBlocked(ValueError):
    def __init__(self, checks: list[Check]):
        super().__init__("Blocking validation prevented publication")
        self.checks = checks


def require_publishable(checks: list[Check]) -> None:
    by_name = {c.name: c for c in checks}
    if (
        len(checks) != len(REGISTRY)
        or by_name.keys() != REGISTRY.keys()
        or any(
            by_name[r.name].status != "passed" or by_name[r.name].passed is not True
            for r in RULES
            if r.severity == "blocking"
        )
    ):
        raise PublicationBlocked(checks)


def valid_month(value: str | None) -> bool:
    try:
        return value is not None and add_months(value) == value
    except ValueError:
        return False


class Findings(dict[str, Check]):
    def __init__(self, run_id: str, snapshot: str):
        super().__init__(unavailable(run_id, snapshot))

    def record(
        self,
        name: str,
        count: int,
        denominator: int,
        *,
        passed: bool | None = None,
        numerator: int | None = None,
        skip: bool = False,
    ) -> None:
        check = self[name]
        if skip:
            self[name] = replace(check, status="skipped")
            return
        ok = (check.severity == "info" or count == 0) if passed is None else passed
        self[name] = replace(
            check,
            status="passed" if ok else "failed",
            passed=ok,
            count=count,
            denominator=denominator,
            numerator=count if numerator is None else numerator,
        )

    def verify(self, name: str, ok: bool) -> None:
        self.record(name, int(not ok), 1)


def inspect_source(
    run_id: str,
    params: Parameters,
    source: SyntheticSource,
    ids: frozenset[str] | None,
    availability: Availability | None = None,
) -> Findings:
    """Can also diagnose rejected inputs before a complete Result exists."""
    checks = Findings(run_id, params.snapshot)
    record = checks.record
    verify = checks.verify
    layout = bool(source.origins and source.rows) and all(
        type(r) is kind
        for rows, kind in (
            (source.origins, Origination),
            (source.rows, SnapshotRow),
            (source.observations, Observation),
        )
        for r in rows
    )
    verify("input_layout", layout)
    if not layout:
        return checks
    rows = [r for r in source.rows if r.reporting_month == params.snapshot]
    duplicates = sum(
        len(group) - len({r.loan_id for r in group}) for group in (source.origins, rows)
    )
    record("unique_loan_ids", duplicates, len(source.origins) + len(rows))
    if ids is None:
        record(
            "malformed_months",
            sum(not valid_month(r.reporting_month) for r in source.rows),
            len(source.rows),
        )
        return checks
    first, last = params.window
    timeline = defaultdict(set)
    exits = Counter()
    malformed = sum(not valid_month(r.reporting_month) for r in source.rows)
    differences = defects = events = observations = 0
    for row in source.observations:
        if row.loan_id not in ids or (
            availability and not availability.visible(row.reporting_month)
        ):
            continue
        observations += 1
        if not valid_month(row.reporting_month):
            malformed += 1
        elif first <= row.reporting_month <= last:
            timeline[row.loan_id].add(row.reporting_month)
        defects += bool(row.defect_date.strip()) and row.loss_cents is not None
        if not row.exit_code.strip():
            continue
        events += 1
        if not valid_month(row.exit_month):
            malformed += 1
            continue
        differences += row.exit_month != row.reporting_month
        if first <= row.exit_month <= last:
            exits[row.loan_id] += 1
    record("duplicate_exits", sum(v - 1 for v in exits.values()), events)
    record("malformed_months", malformed, len(source.rows) + observations + events)
    record("reporting_differences", differences, events, skip=events == 0)
    record("defects", defects, observations)
    record(
        "continuous_reporting",
        sum(len(v) == params.horizon for v in timeline.values()),
        len(ids),
    )
    return checks


def _financial_errors(result: Result, total: int) -> int:
    """Rebuild from set membership, independently of evaluate and its joins."""
    by_method = {c.method: c for c in result.comparisons}
    errors = 0
    for ranking in result.frozen.rankings:
        keys = frozenset(ranking.selected)
        rows = [p for p in result.outcomes.portfolios if p.portfolio_id in keys]
        balance = sum(p.starting_balance_cents for p in rows)
        unknown = sum(p.unknown_balance_cents for p in rows)
        count = sum(p.unknown_loans for p in rows)
        loss = sum(
            p.disclosed_net_loss_cents
            for p in rows
            if p.disclosed_net_loss_cents is not None
        )
        actual = by_method[ranking.method]
        valid = (
            len(rows) == len(keys) == actual.portfolios_reviewed
            and 0 <= unknown <= balance
            and balance > 0
            and actual.selected_net_loss_cents == loss
            and actual.selected_balance_cents == balance
            and actual.selected_unknown_balance_cents == unknown
            and actual.selected_unknown_loans == count
            and actual.selected_unknown_balance_pct == Fraction(unknown * 100, balance)
            and actual.selected_coverage_pct
            == Fraction((balance - unknown) * 100, balance)
            and actual.capture_pct
            == (Fraction(loss * 100, total) if total > 0 else None)
            and actual.capture_unavailable_reason
            == (None if total > 0 else "total disclosed net loss is nonpositive")
        )
        errors += not valid
    return errors


def assess(result: Result, run_id: str) -> list[Check]:
    frozen = result.frozen
    snap = frozen.snapshot
    params = snap.metadata.params
    source = result.source
    checks = (
        inspect_source(
            run_id, params, source, frozen.starting_ids, result.outcomes.availability
        )
        if source is not None
        else Findings(run_id, params.snapshot)
    )
    record = checks.record
    verify = checks.verify
    verify(
        "release_version",
        params.release == DEMO_RELEASE and snap.metadata.engine_version == "engine-v1",
    )
    loans = snap.loans
    policy = result.outcomes.availability
    try:
        expected = synthetic_policy(params, preset=run_id == snap.metadata.run_id)
        verify("availability", policy == expected)
    except ValueError:
        verify("availability", False)
    scores = frozen.scores
    portfolio_ids = {s.portfolio_id for s in scores}
    n = len(scores)
    total = len(loans) + snap.excluded
    if source is not None and checks["input_layout"].passed:
        try:
            rebuilt = preprocess(params, source.origins, source.rows)
            verify("input_hash", rebuilt == snap)
        except (ValueError, TypeError):
            verify("input_hash", False)
        try:
            verify(
                "outcome_reconciliation",
                measure(frozen, source.observations, availability=policy)
                == result.outcomes,
            )
        except (TypeError, ValueError):
            verify("outcome_reconciliation", False)

    record("unmatched_joins", snap.exclusion_counts["unmatched_origination"], total)
    record("distinct_excluded", snap.excluded, total)
    record("overlapping_exclusions", sum(snap.overlapping.values()), snap.excluded)
    for name, flags in (
        ("state_dictionary", {"invalid_state_format", "unknown_jurisdiction"}),
        (
            "status_dictionary",
            {"nonnumeric_status", "unknown_status", "excluded_special_status"},
        ),
    ):
        record(
            name,
            sum(not flags.isdisjoint(r.exclusions + r.flags) for r in snap.audit),
            total,
        )
    record("counts", sum(not (s.n > 0 and 0 <= s.d <= s.n) for s in scores), n)
    record("balances", sum(not (s.b > 0 and 0 <= s.u <= s.b) for s in scores), n)
    groups = defaultdict(list)
    for loan in loans:
        groups[loan.portfolio_id].append(loan)
    outcomes = result.outcomes.portfolios
    outcome_map = {p.portfolio_id: p for p in outcomes}
    aligned = len(portfolio_ids) == n and groups.keys() == portfolio_ids
    for s in scores:
        cohort = groups[s.portfolio_id]
        behind = [r for r in cohort if r.bucket >= params.serious_bucket]
        aligned = aligned and (s.n, s.d, s.b, s.u) == (
            len(cohort),
            len(behind),
            sum(r.balance_cents for r in cohort),
            sum(r.balance_cents for r in behind),
        )
    verify(
        "balance_reconciliation",
        aligned
        and len(outcome_map) == len(outcomes) == n
        and portfolio_ids == outcome_map.keys()
        and all(
            (s.n, s.b)
            == (
                outcome_map[s.portfolio_id].starting_loans,
                outcome_map[s.portfolio_id].starting_balance_cents,
            )
            for s in scores
        ),
    )
    projection = tuple(f.name for f in fields(Loan)) == (
        "loan_id",
        "portfolio_id",
        "balance_cents",
        "bucket",
    ) and all(type(r) is Loan for r in loans)
    ranks = {r.method: r for r in frozen.rankings}
    k = params.k
    valid_methods = len(frozen.rankings) == len(METHODS) and ranks.keys() == set(
        METHODS
    )
    selections = sum(
        len(r.selected) == len(set(r.selected)) == k
        and r.selected == r.ordered[:k]
        and len(r.ordered) == n
        and set(r.ordered) == portfolio_ids
        for r in ranks.values()
    )
    record(
        "unique_top_k",
        len(METHODS) - selections if valid_methods else len(METHODS),
        len(METHODS),
    )
    if (
        valid_methods
        and checks["counts"].passed
        and checks["balances"].passed
        and len(portfolio_ids) == n
        and 1 <= k <= n
    ):
        ordered = True
        ties = cutoffs = 0
        for method in METHODS:
            values = {s.portfolio_id: getattr(s, method) for s in scores}
            order = tuple(sorted(values, key=lambda key: (-values[key], key)))
            ordered = ordered and order == ranks[method].ordered
            ties += sum(v for v in Counter(values.values()).values() if v > 1)
            tie = values[order[k - 1]] == values[order[k]] if k < n else None
            ordered = ordered and ranks[method].cutoff_tie is tie
            cutoffs += tie is True
        record("rank_ties", ties, n * len(METHODS))
        record("cutoff_ties", cutoffs, len(METHODS), skip=k == n)
        verify("ranking_inputs", projection and ordered and aligned)
    else:
        checks["ranking_inputs"] = replace(checks["ranking_inputs"], status="skipped")
    classified = result.outcomes.loans
    for reason in ("inconsistent_exit_evidence", "disclosure_unavailable"):
        record(reason, sum(r.reason == reason for r in classified), len(classified))
    unknown = [r for r in classified if r.known_loss_cents is None]
    qualifying = [r for r in classified if r.exit_code in QUALIFYING]
    record(
        "horizon_follow_up",
        sum(not r.seen_at_end and not r.exit_code for r in classified),
        len(loans),
    )
    record("final_month_observed", sum(r.seen_at_end for r in classified), len(loans))
    record("unknown_count", len(unknown), len(loans))
    record(
        "unknown_balance",
        len(unknown),
        sum(r.balance_cents for r in loans),
        numerator=sum(r.loan.balance_cents for r in unknown),
    )
    record(
        "qualifying_missing",
        sum(r.known_loss_cents is None for r in qualifying),
        len(qualifying),
        skip=not qualifying,
    )
    known = [
        p.disclosed_net_loss_cents
        for p in outcome_map.values()
        if p.disclosed_net_loss_cents is not None
    ]
    denominator = sum(known)
    verified = sum(c.total_net_loss_cents == denominator for c in result.comparisons)
    ok = (
        len(known) == len(outcomes) == n
        and len(result.comparisons) == len(METHODS)
        and {c.method for c in result.comparisons} == set(METHODS)
        and verified == len(METHODS)
    )
    record(
        "denominator",
        len(METHODS) - verified if ok else max(1, len(METHODS) - verified),
        len(METHODS),
        passed=ok,
    )
    if ok and valid_methods and checks["unique_top_k"].passed:
        record(
            "selected_financials", _financial_errors(result, denominator), len(METHODS)
        )
    else:
        record("selected_financials", 0, len(METHODS), skip=True)
    return list(checks.values())
