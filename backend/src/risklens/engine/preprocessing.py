"""Join a single origination vintage to a single snapshot and audit exclusions."""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import astuple, dataclass

from .loader import Origination, SnapshotRow
from .metadata import RunMetadata, digest
from .parameters import Parameters


@dataclass(frozen=True)
class Loan:
    loan_id: str
    portfolio_id: str
    balance_cents: int
    bucket: int


@dataclass(frozen=True)
class AuditRow:
    loan_id: str
    exclusions: tuple[str, ...]
    flags: tuple[str, ...]


@dataclass(frozen=True)
class Snapshot:
    metadata: RunMetadata
    loans: tuple[Loan, ...]
    audit: tuple[AuditRow, ...]

    @property
    def excluded(self) -> int:
        return sum(bool(row.exclusions) for row in self.audit)

    @property
    def exclusion_counts(self) -> Counter[str]:
        return Counter(reason for row in self.audit for reason in row.exclusions)

    @property
    def overlapping(self) -> Counter[tuple[str, ...]]:
        return Counter(row.exclusions for row in self.audit if len(row.exclusions) > 1)

    @property
    def flagged(self) -> Counter[str]:
        return Counter(flag for row in self.audit for flag in row.flags)


def _screen(
    row: SnapshotRow, state: str | None, params: Parameters
) -> tuple[Loan | None, AuditRow]:
    failures: list[str] = []
    flags: list[str] = []
    if state is None:
        failures.append("unmatched_origination")
    if not re.fullmatch("[A-Z]{2}", state or ""):
        failures.append("invalid_state_format")
    if state is not None and state not in params.release.jurisdictions:
        flags.append("unknown_jurisdiction")
    if row.upb_cents is None or row.upb_cents <= 0:
        failures.append("not_positive_upb")

    bucket = int(row.status) if re.fullmatch("[0-9]+", row.status) else None
    if bucket is None:
        failures.append("nonnumeric_status")
    if row.status in ("RA", "XX"):
        flags.append("excluded_special_status")
    elif bucket not in params.release.buckets:
        flags.append("unknown_status")
    if row.exit_code != "":
        failures.append("exit_code_present")
    if row.exit_month != "":
        failures.append("exit_month_present")
    if params.mode == "strict":
        failures.extend(flag for flag in flags if flag.startswith("unknown_"))

    loan = None
    if not failures and row.upb_cents is not None and bucket is not None:
        loan = Loan(row.loan_id, f"{state}_{params.vintage}", row.upb_cents, bucket)
    return loan, AuditRow(row.loan_id, tuple(failures), tuple(flags))


def preprocess(
    params: Parameters, origins: Iterable[Origination], rows: Iterable[SnapshotRow]
) -> Snapshot:
    states: dict[str, str] = {}
    for origin in origins:
        if origin.loan_id in states:
            raise ValueError("duplicate origination ID")
        states[origin.loan_id] = origin.state

    current: dict[str, SnapshotRow] = {}
    for row in rows:
        if type(row) is not SnapshotRow:
            raise TypeError("only snapshot fields are allowed")
        if row.reporting_month != params.snapshot:
            continue
        if row.loan_id in current:
            raise ValueError("duplicate snapshot ID")
        current[row.loan_id] = row
    if not current:
        raise ValueError("snapshot month absent")

    ordered = sorted(current)
    fingerprint = digest((states.get(key), astuple(current[key])) for key in ordered)
    loans: list[Loan] = []
    audit: list[AuditRow] = []
    for key in ordered:
        loan, check = _screen(current[key], states.get(key), params)
        if loan:
            loans.append(loan)
        if check.exclusions or check.flags:
            audit.append(check)

    sizes = Counter(loan.portfolio_id for loan in loans)
    below = {
        loan.loan_id for loan in loans if sizes[loan.portfolio_id] < params.min_active
    }
    if below:
        checks = {item.loan_id: item for item in audit}
        for key in below:
            old = checks.get(key, AuditRow(key, (), ()))
            checks[key] = AuditRow(key, ("below_min_active",), old.flags)
        audit = [checks[key] for key in sorted(checks)]
    kept = [loan for loan in loans if loan.loan_id not in below]
    return Snapshot(RunMetadata.create(params, fingerprint), tuple(kept), tuple(audit))
