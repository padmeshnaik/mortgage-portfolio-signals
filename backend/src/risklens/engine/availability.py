"""Evaluation policy lives outside the frozen score inputs and their digest."""

from dataclasses import dataclass
from typing import Literal

from .parameters import DEMO_RELEASE, Parameters, add_months

# Synthetic assumptions only. No release timing is inferred for offline inputs.
CUTOFF = "201212"
BUFFER = 1


@dataclass(frozen=True)
class Availability:
    mode: Literal["synthetic_as_of", "retrospective_compatibility"]
    outcome_end: str
    performance_cutoff: str | None
    information_cutoff: str | None
    required_through: str | None
    disclosure_eligible: bool | None
    legacy_exception: bool = False

    def __post_init__(self) -> None:
        add_months(self.outcome_end)
        for month in (
            self.performance_cutoff,
            self.information_cutoff,
            self.required_through,
        ):
            if month is not None:
                add_months(month)
        if self.mode == "synthetic_as_of":
            if (
                not self.performance_cutoff
                or not self.information_cutoff
                or self.required_through != add_months(self.outcome_end, BUFFER)
                or self.performance_cutoff < self.outcome_end
                or self.information_cutoff < self.required_through
                or self.disclosure_eligible is not True
                or self.legacy_exception
            ):
                raise ValueError("Insufficient performance or disclosure evidence")
        elif (
            self.mode != "retrospective_compatibility"
            or self.information_cutoff is not None
        ):
            raise ValueError("Invalid retrospective policy")

    def visible(self, reporting_month: str) -> bool:
        return self.information_cutoff is None or (
            reporting_month <= self.information_cutoff
            and self.performance_cutoff is not None
            and reporting_month <= self.performance_cutoff
        )


def retrospective(params: Parameters) -> Availability:
    """Full supplied timeline. Availability at a historical date is unverified."""
    return Availability(
        "retrospective_compatibility", params.window[1], None, None, None, None
    )


def synthetic_policy(params: Parameters, *, preset: bool = False) -> Availability:
    if params.release != DEMO_RELEASE:
        raise ValueError("Synthetic policy requires the synthetic dictionary")
    end = params.window[1]
    required = add_months(end, BUFFER)
    if preset and params == Parameters(snapshot="201112", seed=params.seed):
        return Availability(
            "retrospective_compatibility", end, CUTOFF, None, required, False, True
        )
    return Availability("synthetic_as_of", end, CUTOFF, CUTOFF, required, True)
