import subprocess
import sys

import pytest

from risklens.engine.evaluation import evaluate
from risklens.engine.synthetic import SNAPSHOTS, demo_runs


def test_seeded_panel_and_disagreements() -> None:
    first = list(demo_runs(42))
    second = list(demo_runs(42))
    assert len(first) == len(second) == len(SNAPSHOTS) == 3
    for a, b in zip(first, second, strict=True):
        assert a.frozen.scores == b.frozen.scores
        assert a.frozen.rankings == b.frozen.rankings
        assert a == b
        assert len(a.frozen.scores) >= 15
        assert len({frozenset(r.selected) for r in a.frozen.rankings}) > 1
        assert (
            0
            < sum(r.exit_code is not None for r in a.outcomes.loans)
            < len(a.outcomes.loans) / 10
        )
    for earlier, later in zip(first[:-1], first[1:], strict=True):
        assert earlier.frozen.starting_ids & later.frozen.starting_ids
        assert (
            not {row.loan.loan_id for row in earlier.outcomes.loans if row.exit_code}
            & later.frozen.starting_ids
        )
        with pytest.raises(ValueError, match="foreign"):
            evaluate(later.frozen, earlier.outcomes.portfolios)
    assert first[0].frozen.scores != next(demo_runs(43)).frozen.scores


def test_cli_summary() -> None:
    output = subprocess.check_output(
        [sys.executable, "-m", "risklens.cli", "demo", "--seed", "42"], text=True
    )
    assert "Synthetic" in output
    assert all(month in output for month in SNAPSHOTS)
    assert output.count("capture") == 12
    assert "SYN-" not in output
