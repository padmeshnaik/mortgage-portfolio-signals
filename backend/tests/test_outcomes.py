from dataclasses import replace
from fractions import Fraction

import pytest

from risklens.engine.evaluation import evaluate
from risklens.engine.loader import Observation, Origination, SnapshotRow
from risklens.engine.outcomes import measure
from risklens.engine.parameters import Parameters
from risklens.engine.preprocessing import preprocess
from risklens.engine.ranking import FrozenRun, rank


def starting(states: str = "A", k: int = 1, snapshot: str = "200912") -> FrozenRun:
    params = Parameters(k=k, snapshot=snapshot)
    origins = [
        Origination(str(i), "AL" if state == "A" else "CA")
        for i, state in enumerate(states)
    ]
    rows = [
        SnapshotRow(str(i), params.snapshot, 100 * (i + 1), "3")
        for i in range(len(states))
    ]
    return rank(preprocess(params, origins, rows))


def test_defect_amount_without_exit_is_audited_but_not_scored() -> None:
    measured = measure(
        starting(), [Observation("0", "201004", loss_cents=17, defect_date="201003")]
    )
    assert measured.audit[0].defect_with_amount
    assert measured.loans[0].known_loss_cents is None


def test_class_reconciliation_signed_zero_missing_and_other() -> None:
    frozen = starting("A" * 8)
    result = measure(
        frozen,
        [
            Observation("0", "201001", " 2 ", "201001", 0, "201002"),
            Observation("1", "201002", "03", "201002", -80),
            Observation("2", "201003", "9", "201003", 10),
            Observation("3", "201004", "15", "201004", None),
            Observation("4", "201005", "1", "201005", 500),
            Observation("5", "201006", "07", "201006", 900),
            Observation("6", "201012"),
            Observation("7", "201011"),
        ],
    )
    assert [r.known_loss_cents for r in result.loans] == [
        0,
        -80,
        10,
        None,
        0,
        None,
        0,
        None,
    ]
    assert [r.status for r in result.loans] == [
        "disclosed_loss",
        "disclosed_loss",
        "disclosed_loss",
        "qualifying_missing_loss",
        "normal_payoff",
        "other_exit_or_incomplete_followup",
        "observed_no_qualifying_exit",
        "other_exit_or_incomplete_followup",
    ]
    assert result.loans[0].exit_code == "02"
    assert result.loans[5].reason == "other_exit"
    assert result.loans[7].reason == "incomplete_followup"
    assert result.loans[6].seen_at_end
    assert len(result.audit) == 1 and result.audit[0].defect_with_amount
    (portfolio,) = result.portfolios
    assert portfolio.disclosed_net_loss_cents == -70
    assert portfolio.unknown_loans == 3
    assert portfolio.unknown_balance_cents == 1800
    assert portfolio.unknown_balance_share == Fraction(1, 2)
    for comparison in evaluate(frozen, result.portfolios):
        assert comparison.capture_pct is None
        assert "nonpositive" in comparison.capture_unavailable_reason


def test_unknown_never_becomes_a_known_zero() -> None:
    frozen = starting("AA")
    unknown = measure(frozen, [Observation("0", "201001", "02", "201001")])
    assert unknown.portfolios[0].disclosed_net_loss_cents is None
    with pytest.raises(ValueError, match="entirely unknown"):
        evaluate(frozen, unknown.portfolios)
    mixed = measure(frozen, [Observation("0", "201012")])
    assert mixed.portfolios[0].disclosed_net_loss_cents == 0
    assert mixed.portfolios[0].unknown_loans == 1
    comparison = evaluate(frozen, mixed.portfolios)[0]
    assert comparison.capture_pct is None and comparison.capture_unavailable_reason
    assert comparison.selected_unknown_balance_pct == Fraction(200, 3)


def test_final_month_and_inclusive_effective_boundaries() -> None:
    run = starting("AAAAA", snapshot="200909")
    assert run.snapshot.metadata.params.window == ("200910", "201009")
    outcomes = measure(
        run,
        [
            Observation("0", "200910", "9", "200909", 999),
            Observation("1", "201011", "9", "200910", 1),
            Observation("2", "201009", "9", "201009", 2),
            Observation("3", "201012", "9", "201010", 999),
            Observation("4", "201009"),
        ],
    )
    assert [r.known_loss_cents for r in outcomes.loans] == [None, 1, 2, None, 0]
    assert [r.loan_id for r in outcomes.audit if r.reporting_mismatch] == [
        "0",
        "1",
        "3",
    ]
    assert [r.in_window for r in outcomes.audit] == [False, True, False]


@pytest.mark.parametrize(
    "bad", [None, "", "000001", "20101", "201000", "201013", "x", "2010-01"]
)
def test_bad_effective_date_even_if_reported_outside_window(bad: str | None) -> None:
    with pytest.raises(ValueError, match="month|calendar"):
        measure(starting(), [Observation("0", "201201", "01", bad)])


def test_repeated_exit_only_fails_inside_window() -> None:
    event = Observation("0", "201005", "03", "201005", 1)
    run = starting()
    with pytest.raises(ValueError, match="repeated termination"):
        measure(run, [event, replace(event, exit_month="201012")])
    measured = measure(run, [event, replace(event, exit_month="201101")])
    assert measured.portfolios[0].disclosed_net_loss_cents == 1


def test_signed_capture_and_balance_weighting() -> None:
    run = starting("AAB")
    rows = [
        Observation("0", "201001", "02", "201001", -50),
        Observation("2", "201002", "09", "201002", 150),
    ]
    summary = evaluate(run, measure(run, rows).portfolios)
    assert summary[0].capture_pct == -50
    both = starting("AAB", k=2)
    summary = evaluate(both, measure(both, rows).portfolios)
    assert summary[0].selected_unknown_balance_pct == Fraction(100 * 200, 600)


def test_join_requires_identical_unique_keys() -> None:
    run = starting("AB")
    a, b = measure(
        run, [Observation("0", "201012"), Observation("1", "201012")]
    ).portfolios
    for invalid in [
        [a],
        [a, b, b],
        [a, b, replace(b, portfolio_id="GU_2007")],
        [a, replace(b, run_id="another")],
        [a, replace(b, snapshot="201012")],
        [a, replace(b, starting_balance_cents=900)],
    ]:
        with pytest.raises(ValueError):
            evaluate(run, invalid)
    assert evaluate(run, [b, a]) == evaluate(run, [a, b])
