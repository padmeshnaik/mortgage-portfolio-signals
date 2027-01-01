"""Exact portfolio scores computed exclusively from snapshot loans."""

from dataclasses import dataclass
from fractions import Fraction
from itertools import groupby
from operator import attrgetter

from .preprocessing import Snapshot

METHODS = ("count_rate", "balance_rate", "behind_balance", "total_balance")


@dataclass(frozen=True)
class Score:
    portfolio_id: str
    n: int
    d: int
    b: int
    u: int

    @property
    def count_rate(self) -> Fraction:
        return Fraction(self.d, self.n)

    @property
    def balance_rate(self) -> Fraction:
        return Fraction(self.u, self.b)

    @property
    def behind_balance(self) -> int:
        return self.u

    @property
    def total_balance(self) -> int:
        return self.b


@dataclass(frozen=True)
class Ranking:
    method: str
    ordered: tuple[str, ...]
    selected: tuple[str, ...]
    cutoff_tie: bool | None


@dataclass(frozen=True)
class FrozenRun:
    snapshot: Snapshot
    scores: tuple[Score, ...]
    rankings: tuple[Ranking, ...]

    @property
    def trivial(self) -> bool:
        return len(self.scores) == self.snapshot.metadata.params.k

    @property
    def starting_ids(self) -> frozenset[str]:
        return frozenset(loan.loan_id for loan in self.snapshot.loans)


def rank(snapshot: Snapshot) -> FrozenRun:
    params = snapshot.metadata.params
    k = params.k
    scores: list[Score] = []
    key = attrgetter("portfolio_id")
    for portfolio, group in groupby(sorted(snapshot.loans, key=key), key):
        n = d = b = u = 0
        for loan in group:
            n += 1
            b += loan.balance_cents
            if loan.bucket >= params.serious_bucket:
                d += 1
                u += loan.balance_cents
        scores.append(Score(portfolio, n, d, b, u))

    if not 1 <= k <= len(scores):
        raise ValueError("K must be between one and the eligible portfolio count")

    rankings: list[Ranking] = []
    for method in METHODS:
        metric = attrgetter(method)
        ordered = sorted(scores, key=lambda score: (-metric(score), score.portfolio_id))
        ids = tuple(score.portfolio_id for score in ordered)
        tie = metric(ordered[k - 1]) == metric(ordered[k]) if k < len(ids) else None
        rankings.append(Ranking(method, ids, ids[:k], tie))
    return FrozenRun(snapshot, tuple(scores), tuple(rankings))
