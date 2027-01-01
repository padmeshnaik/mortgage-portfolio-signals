from dataclasses import FrozenInstanceError, replace
from fractions import Fraction

import pytest

from risklens.engine.evaluation import evaluate
from risklens.engine.loader import Observation, Origination, SnapshotRow
from risklens.engine.outcomes import measure
from risklens.engine.parameters import Parameters
from risklens.engine.pipeline import run
from risklens.engine.preprocessing import preprocess
from risklens.engine.ranking import Score, rank


def test_two_portfolios_and_fourfold_denominator() -> None:
    origins = []
    rows = []
    history = []
    # Each group totals exactly $10M. Split the remaining cents across current loans.
    for state, d, u, loss in [
        ("AL", 10, 500_000, 80_000),
        ("CA", 5, 1_500_000, 240_000),
    ]:
        current, extra = divmod((10_000_000 - u) * 100, 100 - d)
        for i in range(100):
            key = f"SYN-{state}-{i}"
            origins.append(Origination(key, state))
            balance = u * 100 // d if i < d else current + int(i - d < extra)
            rows.append(SnapshotRow(key, "200912", balance, "3" if i < d else "2"))
            history.append(
                Observation(key, "201001", "2", "201001", loss * 100)
                if i == 0
                else Observation(key, "201012")
            )
    frozen = rank(preprocess(Parameters(k=1), origins, rows))
    a, b = "AL_2007", "CA_2007"
    assert frozen.scores == (
        Score(a, 100, 10, 1_000_000_000, 50_000_000),
        Score(b, 100, 5, 1_000_000_000, 150_000_000),
    )
    assert [s.count_rate for s in frozen.scores] == [Fraction(1, 10), Fraction(1, 20)]
    assert [s.balance_rate for s in frozen.scores] == [Fraction(1, 20), Fraction(3, 20)]
    assert {r.method: r.selected for r in frozen.rankings} == {
        "count_rate": (a,),
        "balance_rate": (b,),
        "behind_balance": (b,),
        "total_balance": (a,),
    }
    assert [r.cutoff_tie for r in frozen.rankings] == [False, False, False, True]
    comparisons = evaluate(frozen, measure(frozen, history).portfolios)
    assert {r.total_net_loss_cents for r in comparisons} == {32_000_000}
    assert [r.capture_pct for r in comparisons] == [25, 75, 75, 25]
    assert not frozen.trivial


def test_compare_unrounded_rates_even_beyond_float_precision() -> None:
    size = 10**20
    origins = [
        Origination(i, s) for i, s in zip("abcd", ("AL", "AL", "CA", "CA"), strict=True)
    ]
    rows = [
        SnapshotRow(key, "200912", amount, status)
        for key, amount, status in [
            ("a", size, "3"),
            ("b", size, "1"),
            ("c", size + 1, "3"),
            ("d", size, "0"),
        ]
    ]
    frozen = rank(preprocess(Parameters(k=1), origins, rows))
    a, b = frozen.scores
    assert float(a.balance_rate) == float(b.balance_rate)
    assert frozen.rankings[1].selected == ("CA_2007",)
    assert frozen.rankings[1].cutoff_tie is False
    assert frozen.rankings[0].cutoff_tie


def test_frozen_before_history_and_reproducible_input_order() -> None:
    origins = [Origination("a", "CA"), Origination("b", "PR")]
    rows = [SnapshotRow("a", "200912", 3, "3"), SnapshotRow("b", "200912", 5, "0")]
    params = Parameters(k=1)

    def history(ids: frozenset[str]) -> list[Observation]:
        assert ids == {"a", "b"}
        return [Observation(i, "201012") for i in ids]

    baseline = run(params, origins, rows, history)
    changed = run(
        params,
        reversed(origins),
        reversed(rows),
        lambda ids: [Observation(i, "201001", "03", "201001", 900) for i in ids],
    )
    assert baseline.frozen == changed.frozen
    assert baseline.comparisons != changed.comparisons
    with pytest.raises(FrozenInstanceError):
        baseline.frozen.rankings[0].selected = ()
    with pytest.raises(TypeError, match="snapshot fields"):
        preprocess(params, origins, [Observation("a", "200912")])
    with pytest.raises(ValueError, match="eligible portfolio count"):
        run(
            replace(params, k=3),
            origins,
            rows,
            lambda _: pytest.fail("history loaded early"),
        )
    with pytest.raises(ValueError):
        Parameters(k=0)
    all_picks = rank(preprocess(replace(params, k=2), origins, rows))
    assert all_picks.trivial
    assert all(r.cutoff_tie is None for r in all_picks.rankings)
