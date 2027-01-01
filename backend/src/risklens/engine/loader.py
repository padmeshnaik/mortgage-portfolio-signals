"""Separate projections of headerless, pipe-delimited streams."""

import csv
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from .parameters import add_months

ORIG_WIDTH = 2
PERFORMANCE_WIDTH = 8


def dollars_to_cents(value: str | None) -> int | None:
    """Parse signed dollar text without rounding or binary floating point."""
    if value is None or not value.strip():
        return None
    value = value.strip()
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]{1,2})?", value):
        raise ValueError("expected dollars with at most two decimal places")
    whole, _, fraction = value.lstrip("+-").partition(".")
    magnitude = int(whole) * 100 + int(fraction.ljust(2, "0"))
    return -magnitude if value.startswith("-") else magnitude


def check_cents(value: int | None) -> None:
    if value is not None and type(value) is not int:
        raise TypeError("expected integer cents or None")


def check_id(value: str) -> None:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("expected nonblank trimmed string loan ID")


@dataclass(frozen=True)
class Origination:
    loan_id: str
    state: str

    def __post_init__(self) -> None:
        check_id(self.loan_id)


@dataclass(frozen=True)
class SnapshotRow:
    loan_id: str
    reporting_month: str
    upb_cents: int | None
    status: str
    exit_code: str = ""
    exit_month: str = ""

    def __post_init__(self) -> None:
        check_id(self.loan_id)
        add_months(self.reporting_month)
        check_cents(self.upb_cents)


@dataclass(frozen=True)
class Observation:
    loan_id: str
    reporting_month: str
    exit_code: str = ""
    exit_month: str | None = ""
    loss_cents: int | None = None
    defect_date: str = ""
    # Synthetic default "" means disclosed with the report. Explicit None
    # means timing is unknown. Raw historical adapters do not infer this date.
    disclosure_month: str | None = ""

    def __post_init__(self) -> None:
        check_id(self.loan_id)
        add_months(self.reporting_month)
        check_cents(self.loss_cents)
        if self.disclosure_month not in (None, ""):
            add_months(self.disclosure_month)


def _records(lines: Iterable[str], width: int) -> Iterator[list[str]]:
    for number, row in enumerate(csv.reader(lines, delimiter="|", strict=True), 1):
        if len(row) < width:
            raise ValueError(f"short row {number}, need {width} fields")
        if len(row) > width:
            raise ValueError(f"unexpected extra fields in row {number}")
        if number == 1:
            row[0] = row[0].removeprefix("\ufeff")
        yield row


def originations(lines: Iterable[str]) -> Iterator[Origination]:
    for key, state in _records(lines, ORIG_WIDTH):
        yield Origination(key.strip(), state.strip())


def snapshot_rows(lines: Iterable[str], snapshot: str) -> Iterator[SnapshotRow]:
    add_months(snapshot)
    for key, period, upb, status, code, effective, _, _ in _records(
        lines, PERFORMANCE_WIDTH
    ):
        month = add_months(period.strip())
        if month == snapshot:
            yield SnapshotRow(
                key.strip(),
                month,
                dollars_to_cents(upb),
                status.strip(),
                code.strip(),
                effective.strip(),
            )


def observations(
    lines: Iterable[str], starting_ids: frozenset[str]
) -> Iterator[Observation]:
    for key, month, _, _, code, effective, loss, defect in _records(
        lines, PERFORMANCE_WIDTH
    ):
        loan_id = key.strip()
        if loan_id in starting_ids:
            yield Observation(
                loan_id,
                month.strip(),
                code.strip(),
                effective.strip(),
                dollars_to_cents(loss),
                defect.strip(),
                None,
            )
