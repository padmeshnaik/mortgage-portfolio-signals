"""Calendar boundaries and immutable release policy."""

import re
from dataclasses import dataclass
from typing import Literal


def add_months(month: str, offset: int = 0) -> str:
    if not isinstance(month, str) or not re.fullmatch(
        r"[0-9]{4}(0[1-9]|1[0-2])", month
    ):
        raise ValueError("expected a valid YYYYMM month")
    year = int(month[:4])
    y, m = divmod(year * 12 + int(month[4:]) - 1 + offset, 12)
    if not year or not 1 <= y <= 9999:
        raise ValueError("month outside calendar range")
    return f"{y:04d}{m + 1:02d}"


@dataclass(frozen=True)
class Release:
    name: str
    jurisdictions: frozenset[str]
    buckets: frozenset[int]

    def __post_init__(self) -> None:
        if not self.name.strip() or not self.jurisdictions or not self.buckets:
            raise ValueError("release needs a name and both dictionaries")
        if not isinstance(self.jurisdictions, frozenset) or not isinstance(
            self.buckets, frozenset
        ):
            raise TypeError("release dictionaries must be immutable")
        if any(not re.fullmatch("[A-Z]{2}", code) for code in self.jurisdictions):
            raise ValueError("invalid jurisdiction")
        if any(type(n) is not int or n < 0 for n in self.buckets):
            raise ValueError("invalid bucket")


# This version describes invented records only. No vendor range is inferred.
DEMO_RELEASE = Release(
    "risklens-synthetic-v1",
    frozenset(
        """AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS
        MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY
        DC AS GU MP PR VI""".split()
    ),
    frozenset(range(13)),
)


@dataclass(frozen=True)
class Parameters:
    vintage: int = 2007
    snapshot: str = "200912"
    horizon: int = 12
    serious_bucket: int = 3
    min_active: int = 1
    k: int = 10
    mode: Literal["compatibility", "strict"] = "compatibility"
    release: Release = DEMO_RELEASE
    seed: int | None = None

    def __post_init__(self) -> None:
        for value in (
            self.vintage,
            self.horizon,
            self.serious_bucket,
            self.min_active,
            self.k,
        ):
            if type(value) is not int or value < 1:
                raise ValueError("parameters must be positive integers")
        if self.mode not in ("compatibility", "strict"):
            raise ValueError("unknown eligibility mode")
        if not isinstance(self.release, Release):
            raise ValueError("a release dictionary is required")
        if self.seed is not None and type(self.seed) is not int:
            raise ValueError("seed must be an integer")
        add_months(self.snapshot, self.horizon)
        if not 1000 <= self.vintage <= int(self.snapshot[:4]):
            raise ValueError("invalid origination vintage for snapshot")

    @property
    def window(self) -> tuple[str, str]:
        return add_months(self.snapshot, 1), add_months(self.snapshot, self.horizon)
