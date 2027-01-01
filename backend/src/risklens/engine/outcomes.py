"""Disposition losses measured after selection, including incomplete follow-up."""

from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby
from operator import attrgetter

from .availability import Availability, synthetic_policy
from .loader import Observation
from .parameters import add_months
from .preprocessing import Loan
from .ranking import FrozenRun

QUALIFYING = frozenset({"02", "03", "09", "15"})
OTHER = "other_exit_or_incomplete_followup"


@dataclass(frozen=True)
class EventAudit:
    loan_id: str
    reporting_month: str
    effective_month: str | None
    in_window: bool
    reporting_mismatch: bool
    defect_with_amount: bool


@dataclass(frozen=True)
class LoanOutcome:
    loan: Loan
    status: str
    reason: str
    known_loss_cents: int | None
    seen_at_end: bool
    exit_code: str | None
    effective_month: str | None
    reporting_month: str | None = None
    disclosure_month: str | None = None


@dataclass(frozen=True)
class PortfolioOutcome:
    run_id: str
    snapshot: str
    portfolio_id: str
    starting_loans: int
    starting_balance_cents: int
    disclosed_net_loss_cents: int | None
    unknown_loans: int
    unknown_balance_cents: int

    @property
    def unknown_balance_share(self) -> Fraction:
        return Fraction(self.unknown_balance_cents, self.starting_balance_cents)


@dataclass(frozen=True)
class Outcomes:
    loans: tuple[LoanOutcome, ...]
    portfolios: tuple[PortfolioOutcome, ...]
    audit: tuple[EventAudit, ...]
    availability: Availability


def _classify(
    loan: Loan,
    event: Observation | None,
    seen: bool,
    inconsistent: bool,
    availability: Availability,
) -> LoanOutcome:
    loss: int | None = None
    disclosed: str | None = None
    code = event.exit_code.strip().zfill(2) if event else None
    if inconsistent:
        status, reason = OTHER, "inconsistent_exit_evidence"
    elif event is None:
        if seen:
            status = reason = "observed_no_qualifying_exit"
            loss = 0
        else:
            status, reason = OTHER, "incomplete_followup"
    elif code == "01":
        status = reason = "normal_payoff"
        loss = 0
    elif code in QUALIFYING:
        loss = event.loss_cents
        status = reason = (
            "qualifying_missing_loss" if loss is None else "disclosed_loss"
        )
        if loss is not None and availability.information_cutoff is not None:
            disclosed = event.disclosure_month
            if disclosed == "":
                disclosed = event.reporting_month
            if disclosed is None or disclosed > availability.information_cutoff:
                loss = None
                disclosed = None
                status, reason = "qualifying_missing_loss", "disclosure_unavailable"
    else:
        status, reason = OTHER, "other_exit"
    return LoanOutcome(
        loan,
        status,
        reason,
        loss,
        seen,
        code,
        event.exit_month if event else None,
        event.reporting_month if event else None,
        disclosed,
    )


def _aggregate(
    run: FrozenRun, loans: tuple[LoanOutcome, ...]
) -> tuple[PortfolioOutcome, ...]:
    meta = run.snapshot.metadata
    results = []
    key = attrgetter("loan.portfolio_id")
    for portfolio, group in groupby(sorted(loans, key=key), key):
        count = balance = unknown = exposure = 0
        total: int | None = None
        for row in group:
            count += 1
            balance += row.loan.balance_cents
            if row.known_loss_cents is None:
                unknown += 1
                exposure += row.loan.balance_cents
            else:
                total = (
                    row.known_loss_cents
                    if total is None
                    else total + row.known_loss_cents
                )
        results.append(
            PortfolioOutcome(
                meta.run_id,
                meta.params.snapshot,
                portfolio,
                count,
                balance,
                total,
                unknown,
                exposure,
            )
        )
    return tuple(results)


def measure(
    run: FrozenRun,
    observations: Iterable[Observation],
    *,
    availability: Availability | None = None,
) -> Outcomes:
    params = run.snapshot.metadata.params
    first, last = params.window
    availability = availability or synthetic_policy(params)
    if availability.outcome_end != last:
        raise ValueError("Availability does not match horizon")
    ids = run.starting_ids
    seen: set[str] = set()
    events: dict[str, Observation] = {}
    inconsistent: set[str] = set()
    audit: list[EventAudit] = []
    for row in observations:
        if row.loan_id not in ids or not availability.visible(row.reporting_month):
            continue
        defect = bool(row.defect_date.strip()) and row.loss_cents is not None
        if not row.exit_code.strip():
            if (row.exit_month or "").strip() or row.loss_cents is not None:
                if first <= row.reporting_month <= last or (
                    row.exit_month and first <= row.exit_month <= last
                ):
                    inconsistent.add(row.loan_id)
            elif row.reporting_month == last:
                seen.add(row.loan_id)
            if defect:
                audit.append(
                    EventAudit(
                        row.loan_id, row.reporting_month, None, False, False, True
                    )
                )
            continue
        if row.exit_month is None:
            raise ValueError("exit month cannot be null")
        effective = add_months(row.exit_month)
        inside = first <= effective <= last
        if row.reporting_month == last and inside:
            seen.add(row.loan_id)
        mismatch = row.reporting_month != effective
        if mismatch or defect:
            audit.append(
                EventAudit(
                    row.loan_id,
                    row.reporting_month,
                    effective,
                    inside,
                    mismatch,
                    defect,
                )
            )
        if inside:
            if row.loan_id in events:
                raise ValueError("repeated termination within horizon")
            events[row.loan_id] = row

    loans = tuple(
        _classify(
            loan,
            events.get(loan.loan_id),
            loan.loan_id in seen,
            loan.loan_id in inconsistent,
            availability,
        )
        for loan in run.snapshot.loans
    )
    return Outcomes(loans, _aggregate(run, loans), tuple(audit), availability)
