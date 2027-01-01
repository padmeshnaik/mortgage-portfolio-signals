"""Invented annual panel. Only survivors enter the next December snapshot."""

from collections.abc import Iterator
from random import Random

from .availability import BUFFER as BUFFER
from .availability import CUTOFF as CUTOFF
from .availability import synthetic_policy
from .loader import Observation, Origination, SnapshotRow
from .parameters import Parameters, add_months
from .pipeline import Result, run

# Synthetic release policy documented in docs/experiments.md.
HORIZON = 12
BUCKETS = {60: 2, 90: 3, 120: 4}

STATES = "AK AL AZ CA CO FL GA HI IL MA NJ NY PR TX VA WA".split()
SNAPSHOTS = tuple(add_months("200912", 12 * i) for i in range(3))


def history(ids: frozenset[str], params: Parameters) -> Iterator[Observation]:
    rng = Random(f"events/{params.seed}/{params.snapshot}")
    first, last = params.window
    for key in sorted(ids):
        # Sparse observations are intentional. A final observation is not a full path.
        yield Observation(key, first)
        draw = rng.randrange(1000)
        if draw < 30:
            month = add_months(first, rng.randrange(1, params.horizon))
            code = rng.choice(("02", "03", "09", "15")) if draw < 15 else "01"
            amount = rng.randint(10_000, 4_000_000) if 1 <= draw < 15 else None
            yield Observation(key, month, code, month, amount)
        elif draw >= 34:
            yield Observation(key, last)


def demo_origins() -> tuple[Origination, ...]:
    return tuple(
        Origination(f"SYN-{state}-{i:04d}", state)
        for index, state in enumerate(STATES)
        for i in range(45 + index)
    )


def demo_rows(params: Parameters, active: set[str]) -> Iterator[SnapshotRow]:
    rng = Random(f"snapshot/{params.seed}/{params.snapshot}")
    for key in sorted(active):
        yield SnapshotRow(
            key,
            params.snapshot,
            rng.randint(2_000_000, 45_000_000),
            str(rng.choice((3, 4, 5)) if rng.random() < 0.09 else 0),
        )


def demo_runs(seed: int = 42) -> Iterator[Result]:
    origins = demo_origins()
    active = {origin.loan_id for origin in origins}
    for snapshot in SNAPSHOTS:
        params = Parameters(seed=seed, snapshot=snapshot)
        rows = demo_rows(params, active)
        result = run(
            params,
            origins,
            rows,
            lambda ids, p=params: history(ids, p),
            capture_synthetic=True,
            availability=synthetic_policy(params, preset=True),
        )
        yield result
        active = {
            row.loan.loan_id
            for row in result.outcomes.loans
            if row.seen_at_end and row.exit_code is None
        }


def experiment_inputs(
    params: Parameters,
) -> tuple[tuple[Origination, ...], list[SnapshotRow]]:
    """Fixed experiment panel with distinct 60, 90 and 120-day buckets."""
    if params.snapshot not in SNAPSHOTS or params.seed != 42:
        raise ValueError("Unsupported synthetic panel")
    origins = demo_origins()
    active = frozenset(o.loan_id for o in origins)
    for previous in SNAPSHOTS:
        if previous == params.snapshot:
            break
        past = Parameters(seed=params.seed, snapshot=previous)
        active = frozenset(
            row.loan_id
            for row in history(active, past)
            if row.reporting_month == past.window[1] and not row.exit_code
        )
    rng = Random(f"experiment-v1/{params.seed}/{params.snapshot}")
    rows = [
        SnapshotRow(
            key,
            params.snapshot,
            rng.randint(2_000_000, 45_000_000),
            str(rng.choice((2, 3, 4, 5)) if rng.random() < 0.14 else 0),
        )
        for key in sorted(active)
    ]
    return origins, rows
