"""Report counts by fixed check name. Never retain sample rows or failing keys."""

from collections import Counter
from collections.abc import Set
from dataclasses import dataclass, field
from fractions import Fraction

from ..engine.ranking import FrozenRun
from .inputs import Inputs


@dataclass
class Audit:
    differences: Counter[str] = field(default_factory=Counter)
    counts: Counter[str] = field(default_factory=Counter)
    ties: dict[str, bool | None] = field(default_factory=dict)
    strict: dict[str, int | bool] = field(default_factory=dict)

    def check(self, name: str, actual: object, expected: object) -> None:
        if isinstance(expected, Fraction) and isinstance(actual, Fraction):
            differs = abs(actual - expected) > Fraction(1, 10**10)
        else:
            differs = actual != expected
        self.differences[name] += int(differs)

    def keys(self, name: str, actual: Set, expected: Set) -> None:
        self.differences[name + "_missing"] += len(expected - actual)
        self.differences[name + "_surplus"] += len(actual - expected)

    def stricter(self, source: Inputs, run: FrozenRun, prefix: str) -> None:
        release = source.dictionary
        self.strict["dictionary_supplied"] = release is not None
        if release is None:
            return
        states = buckets = either = 0
        for loan in run.snapshot.loans:
            bad_state = loan.portfolio_id[:2] not in release.jurisdictions
            bad_bucket = loan.bucket not in release.buckets
            states += bad_state
            buckets += bad_bucket
            either += bad_state or bad_bucket
        self.strict.update(
            {
                prefix + "_unknown_jurisdiction": states,
                prefix + "_unknown_status": buckets,
                prefix + "_additional_exclusions": either,
            }
        )
