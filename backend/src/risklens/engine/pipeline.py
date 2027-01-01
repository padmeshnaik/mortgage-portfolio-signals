"""The history provider is called only after all four rankings are frozen."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from .availability import Availability
from .evaluation import Comparison, evaluate
from .loader import Observation, Origination, SnapshotRow
from .outcomes import Outcomes, measure
from .parameters import Parameters
from .preprocessing import preprocess
from .ranking import FrozenRun, rank


@dataclass(frozen=True)
class SyntheticSource:
    """Short-lived evidence for bounded synthetic runs only. Never serialized."""

    origins: tuple[Origination, ...]
    rows: tuple[SnapshotRow, ...]
    observations: tuple[Observation, ...]


@dataclass(frozen=True)
class Result:
    frozen: FrozenRun
    outcomes: Outcomes
    comparisons: tuple[Comparison, ...]
    source: SyntheticSource | None = field(default=None, repr=False, compare=False)


def run(
    params: Parameters,
    origins: Iterable[Origination],
    rows: Iterable[SnapshotRow],
    load_history: Callable[[frozenset[str]], Iterable[Observation]],
    *,
    capture_synthetic: bool = False,
    availability: Availability | None = None,
) -> Result:
    if capture_synthetic:
        origins, rows = tuple(origins), tuple(rows)
    frozen = rank(preprocess(params, origins, rows))
    observations = load_history(frozen.starting_ids)
    source = None
    if capture_synthetic:
        source = SyntheticSource(tuple(origins), tuple(rows), tuple(observations))
        observations = source.observations
    outcomes = measure(frozen, observations, availability=availability)
    return Result(frozen, outcomes, evaluate(frozen, outcomes.portfolios), source)
