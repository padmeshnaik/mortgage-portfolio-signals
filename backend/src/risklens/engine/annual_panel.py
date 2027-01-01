"""Versioned, entirely invented annual inputs. No files or external data."""

from collections.abc import Iterator
from dataclasses import replace
from random import Random

from .loader import Observation, Origination, SnapshotRow
from .metadata import digest
from .parameters import Parameters, add_months
from .preprocessing import Snapshot, preprocess
from .synthetic import STATES

PANEL = "synthetic-annual-v1"
MISSING_SNAPSHOTS = {"200712"}


def _terminates(key: str, year: int) -> bool:
    return Random(f"{PANEL}/42/exit/{year}/{key}").randrange(16) == 0


def _missing_december(key: str, year: int) -> bool:
    return Random(f"{PANEL}/42/presence/{year}/{key}").random() < 0.02


def annual_snapshot(run_id: str, params: Parameters, last_vintage: int) -> Snapshot:
    """Screen each vintage independently, then rank their union once."""
    year = int(params.snapshot[:4])
    parts: list[Snapshot] = []
    seen: set[str] = set()
    for vintage in range(params.vintage, last_vintage + 1):
        origins, rows = [], []
        rng = Random(f"{PANEL}/42/snapshot/{year}/{vintage}")
        for index, state in enumerate(STATES):
            for i in range(12 + index % 6):
                key = f"SYN-{vintage}-{state}-{i:02d}"
                if _missing_december(key, year) or any(
                    _terminates(key, y) for y in range(vintage + 1, year + 1)
                ):
                    continue
                if key in seen:
                    raise ValueError("duplicate loan across vintages")
                seen.add(key)
                origins.append(Origination(key, state))
                status = (
                    rng.choice(("2", "3", "4", "5")) if rng.random() < 0.18 else "0"
                )
                rows.append(
                    SnapshotRow(
                        key, params.snapshot, rng.randint(2_000_000, 45_000_000), status
                    )
                )
        parts.append(preprocess(replace(params, vintage=vintage), origins, rows))

    fingerprint = digest(
        (p.metadata.params.vintage, p.metadata.input_digest) for p in parts
    )
    return Snapshot(
        replace(parts[0].metadata, run_id=run_id, input_digest=fingerprint),
        tuple(loan for part in parts for loan in part.loans),
        tuple(row for part in parts for row in part.audit),
    )


def annual_history(ids: frozenset[str], params: Parameters) -> Iterator[Observation]:
    """Read only the frozen cohort. Loan events are stable across protocol changes."""
    first, last = params.window
    year = int(last[:4])
    for key in sorted(ids):
        if _terminates(key, year):
            rng = Random(f"{PANEL}/42/outcome/{year}/{key}")
            month = add_months(first, rng.randrange(12))
            code = rng.choice(("01", "02", "03", "09", "15"))
            amount = (
                None
                if code == "01" or rng.random() < 0.05
                else rng.randint(-500_000, 4_000_000)
            )
            yield Observation(key, month, code, month, amount)
        else:
            yield Observation(key, first if _missing_december(key, year) else last)
