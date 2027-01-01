"""Small, fixed invalid synthetic fixture. Shared by the CLI, API and gate tests."""

from dataclasses import replace

from .loader import Observation, Origination, SnapshotRow
from .parameters import Parameters
from .pipeline import Result, run
from .quality import Check, PublicationBlocked, assess, require_publishable


def invalid_result() -> Result:
    params = Parameters(k=1, seed=42)
    key = "SYN-AK-0000"
    base = run(
        params,
        [Origination(key, "AK")],
        [
            SnapshotRow(key, params.snapshot, 123400, "0"),
            SnapshotRow("SYN-ZZ-9999", params.snapshot, 0, "RA"),
        ],
        lambda ids: [Observation(key, params.window[1])],
        capture_synthetic=True,
    )
    score = base.frozen.scores[0]
    # Deliberately corrupt the aggregate between ranking and publication.
    broken = replace(score, d=score.n + 1)
    return replace(base, frozen=replace(base.frozen, scores=(broken,)))


def invalid_example() -> list[Check]:
    checks = assess(invalid_result(), "synthetic-invalid-example")
    try:
        require_publishable(checks)
    except PublicationBlocked:
        return checks
    raise RuntimeError("Invalid fixture unexpectedly passed the publication gate")
