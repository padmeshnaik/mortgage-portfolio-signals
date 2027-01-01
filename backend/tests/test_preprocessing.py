from dataclasses import replace

import pytest

from risklens.engine.availability import retrospective
from risklens.engine.loader import (
    Origination,
    SnapshotRow,
    dollars_to_cents,
    observations,
    originations,
    snapshot_rows,
)
from risklens.engine.parameters import DEMO_RELEASE, Parameters, Release, add_months
from risklens.engine.pipeline import run
from risklens.engine.preprocessing import preprocess

P = Parameters(k=1)


def test_two_pass_stream_adapter_and_short_horizon() -> None:
    params = replace(P, vintage=2015, snapshot="201611", horizon=2)
    orig = "001|PR"
    lines = ["001|201611|100.75|03||||", "001|201702|||9|201701|0.25|"]
    result = run(
        params,
        originations([orig]),
        snapshot_rows(lines, params.snapshot),
        lambda ids: observations(lines, ids),
        availability=retrospective(params),
    )
    assert params.window == ("201612", "201701")
    assert result.frozen.scores[0].portfolio_id == "PR_2015"
    assert result.frozen.scores[0].u == 10075
    assert result.outcomes.portfolios[0].disclosed_net_loss_cents == 25
    assert result.outcomes.audit[0].reporting_mismatch
    assert result.comparisons[0].capture_pct == 100


def test_pilot_calendar() -> None:
    assert Parameters().window == ("201001", "201012")
    assert Parameters().k == 10
    assert add_months("202312", 14) == "202502"
    assert add_months("202401", -1) == "202312"
    with pytest.raises(ValueError):
        Parameters(horizon=0)


def test_positions_trim_string_ids_and_no_outcome_projection() -> None:
    assert list(originations([" 00008 | GU "])) == [Origination("00008", "GU")]
    line = " 00008 |200912|123.45| 003 |||must not parse this at snapshot|"
    assert list(snapshot_rows([line], "200912")) == [
        SnapshotRow("00008", "200912", 12345, "003")
    ]
    future = " 00008 |201003||| 9 |201001|-0.07|201002"
    (actual,) = observations([future], frozenset({"00008"}))
    assert (actual.loan_id, actual.reporting_month, actual.defect_date) == (
        "00008",
        "201003",
        "201002",
    )
    assert (actual.exit_code, actual.exit_month, actual.loss_cents) == (
        "9",
        "201001",
        -7,
    )
    with pytest.raises(ValueError, match="short row"):
        list(snapshot_rows(["a|b"], P.snapshot))


def test_rejects_unexpected_columns_before_projecting() -> None:
    with pytest.raises(ValueError, match="extra fields"):
        list(originations(["001|PR|extra"]))
    with pytest.raises(ValueError, match="extra fields"):
        list(snapshot_rows(["001|200912|10.00|0|||||extra"], P.snapshot))


def test_exact_dollars() -> None:
    assert dollars_to_cents("9007199254740993.01") == 900719925474099301
    assert dollars_to_cents("-1.2") == -120
    assert dollars_to_cents("+0") == 0
    assert dollars_to_cents(" ") is None
    assert dollars_to_cents(None) is None
    for value in ("3.001", "NaN", "1e3", "0x10"):
        with pytest.raises(ValueError):
            dollars_to_cents(value)
    with pytest.raises(TypeError):
        SnapshotRow("SYN", P.snapshot, 1.25, "0")


@pytest.fixture
def invalid_rows() -> list[SnapshotRow]:
    return [
        SnapshotRow("a", P.snapshot, 0, "RA", "1", "200912"),
        SnapshotRow("b", P.snapshot, None, "XX"),
        SnapshotRow("c", P.snapshot, -100, "３"),
        SnapshotRow("d", P.snapshot, 10, "0"),
        SnapshotRow("e", P.snapshot, 10, "1"),
    ]


def test_overlapping_failures(invalid_rows: list[SnapshotRow]) -> None:
    origins = [Origination(key, "CA") for key in "abce"]
    snap = preprocess(P, origins, invalid_rows)
    assert [loan.loan_id for loan in snap.loans] == ["e"]
    assert snap.excluded == 4
    assert snap.exclusion_counts == {
        "not_positive_upb": 3,
        "nonnumeric_status": 3,
        "exit_code_present": 1,
        "exit_month_present": 1,
        "unmatched_origination": 1,
        "invalid_state_format": 1,
    }
    assert snap.flagged["excluded_special_status"] == 2
    assert snap.overlapping[("not_positive_upb", "nonnumeric_status")] == 2
    assert sum(snap.overlapping.values()) == 4


def test_compatibility_flags_do_not_change_the_baseline() -> None:
    origins = [Origination("a", "ZZ"), Origination("b", "PR"), Origination("c", "pr")]
    rows = [
        SnapshotRow(key, P.snapshot, 1, "999" if key == "b" else "00") for key in "abc"
    ]
    baseline = preprocess(P, origins, rows)
    assert [loan.portfolio_id for loan in baseline.loans] == ["ZZ_2007", "PR_2007"]
    assert baseline.flagged == {"unknown_status": 1, "unknown_jurisdiction": 2}
    strict = preprocess(replace(P, mode="strict"), origins, rows)
    assert strict.excluded == 3
    assert strict.flagged == baseline.flagged
    assert strict.metadata.input_digest == baseline.metadata.input_digest
    assert strict.metadata.run_id != baseline.metadata.run_id


def test_strict_release_is_explicit_and_replaceable() -> None:
    states = ["AS", "GU", "MP", "PR", "VI", "DC", "CA"]
    origins = [Origination(s, s) for s in states]
    rows = [SnapshotRow(s, P.snapshot, 1, "012") for s in states]
    strict = replace(P, mode="strict", release=DEMO_RELEASE)
    assert len(preprocess(strict, origins, rows).loans) == len(states)
    narrow = Release("fixture-v2", frozenset({"GU"}), frozenset({0, 3}))
    rows[1] = replace(rows[1], status="3")
    snap = preprocess(replace(strict, release=narrow), origins, rows)
    assert [loan.loan_id for loan in snap.loans] == ["GU"]
    assert snap.exclusion_counts == {"unknown_status": 6, "unknown_jurisdiction": 6}


def test_one_to_one_and_min_active() -> None:
    origins = [
        Origination("01", "PR"),
        Origination("02", "CA"),
        Origination("03", "CA"),
    ]
    rows = [SnapshotRow(o.loan_id, P.snapshot, 10, "0") for o in origins]
    with pytest.raises(ValueError, match="duplicate origination"):
        preprocess(P, origins * 2, rows)
    with pytest.raises(ValueError, match="duplicate snapshot"):
        preprocess(P, origins, rows * 2)
    with pytest.raises(ValueError, match="loan ID"):
        Origination("", "PR")
    rows.append(replace(rows[1], reporting_month="200911"))
    snap = preprocess(replace(P, min_active=2), origins, rows)
    assert [loan.loan_id for loan in snap.loans] == ["02", "03"]
    assert snap.exclusion_counts == {"below_min_active": 1}
