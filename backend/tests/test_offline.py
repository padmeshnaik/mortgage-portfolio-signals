"""No database, web framework, copied datasets or external services."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from pilot_fixture import make_pilot

from risklens.offline import raw, verify_pilot


def check(
    base: Path,
    variant: str = "",
    mode: str = "raw",
    override: str | None = None,
    expected: int = 0,
) -> dict:
    root, reports = base / "synthetic", base / "reports"
    make_pilot(root, variant)
    reports.mkdir()
    assert verify_pilot(str(root), str(reports), mode, override) == expected
    data = (reports / f"pilot-{mode}.report.json").read_text(encoding="utf8")
    for forbidden in (
        "FICTITIOUS-SENSITIVE",
        "NEVER-PRINT-ME",
        "AK_2007",
        "fictional-only",
        json.dumps(str(base))[1:-1],
        "100.01",
        "-20.01",
        ".psv",
        "Traceback",
        "0000000",
    ):
        assert forbidden not in data
    return json.loads(data)


@pytest.mark.parametrize("mode", ["saved", "raw"])
def test_reconciles_independent_pilot(tmp_path, mode, monkeypatch):
    monkeypatch.setattr(raw, "CHUNK_SIZE", 3)
    result = check(tmp_path, mode=mode)
    assert result["status"] == "match"
    assert result["evaluation_mode"] == "retrospective_compatibility"
    assert result["information_cutoff"] is result["performance_cutoff"] is None
    assert result["disclosure_eligible"] is None
    baseline = result["compatibility"]
    assert not any(baseline["differences"].values())
    assert len(baseline["cutoff_ties"]) == 4 and all(baseline["cutoff_ties"].values())
    assert result["strict_findings"]["saved_additional_exclusions"] == 3
    counts = baseline["counts"]
    assert counts["unknown_loans"] == 3
    if mode == "raw":
        assert counts["excluded_total"] == 3
        assert counts["excluded_multiple_reasons"] == 2
        assert counts["special_status_excluded"] == 2
        assert counts["unmatched_origination"] == 1
        assert counts["reporting_effective_mismatch"] == 2
        assert counts["defect_with_amount"] == 1
        assert counts["window_exits"] == 6
        assert counts["observed_final_month"] == 18
        assert counts["reason_incomplete_followup"] == 1
        assert counts["reason_other_exit"] == 1
        assert counts["reason_disclosed_loss"] == 3
        assert result["strict_findings"]["raw_additional_exclusions"] == 3


@pytest.mark.parametrize(
    ("variant", "metric"),
    [
        ("cent", "portfolios_disclosed_net_loss"),
        ("surplus", "portfolios_surplus"),
        ("rank", "membership"),
        ("denominator", "comparison_capture_pct"),
        ("unknown_zero", "unknown_is_null"),
        ("cutoff", "cutoff_tie"),
        ("raw_cent", "raw_known_loss_cents"),
    ],
)
def test_mismatches(tmp_path, variant, metric):
    result = check(tmp_path, variant, expected=1)
    assert result["compatibility"]["differences"][metric] == 1


@pytest.mark.parametrize(
    ("variant", "reason"),
    [
        ("both", "ambiguous_performance"),
        ("neither", "missing_performance"),
        ("schema", "unsupported_layout"),
        ("width", "raw_field_count_mismatch"),
        ("wrong_widths", "invalid_declared_widths"),
        ("repeated", "repeated_window_exit"),
        ("bad_date", "invalid_exit_month"),
        ("duplicate_snapshot", "duplicate_snapshot_identity"),
        ("duplicate_raw", "duplicate_raw_snapshot_identity"),
        ("numeric_keys", "non_string_key"),
        ("unknown_portfolio", "entirely_unknown_portfolio"),
        ("duplicate_orig", "duplicate_origination_identity"),
        ("duplicate_loan", "duplicate_outcome_identity"),
        ("surplus_loan", "loan_universe_mismatch"),
        ("subcent", "fractional_cent"),
    ],
)
def test_rejects_invalid_inputs(tmp_path, variant, reason):
    assert check(tmp_path, variant, expected=2)["failure"] == reason


def test_filename_choices(tmp_path):
    check(tmp_path / "override", "both", override="perf")
    check(tmp_path / "servicing", "both", override="svcg")
    check(tmp_path / "alternate", "perf")
    check(tmp_path / "saved", "neither", mode="saved")


def test_orphaned_exit_and_standalone_follow_up(tmp_path):
    saved = check(tmp_path / "saved", "contradictory_end", mode="saved", expected=1)
    assert saved["compatibility"]["differences"]["end_observation"] == 1
    result = check(tmp_path / "raw", "orphan_exit", expected=1)
    assert result["compatibility"]["counts"]["reason_inconsistent_exit_evidence"] == 1
    assert result["evaluation_mode"] == "retrospective_compatibility"
    assert result["information_cutoff"] is None


@pytest.mark.parametrize("variant", ["mapped", "net_gain"])
def test_declared_mapping_and_nonpositive_capture(tmp_path, variant):
    assert check(tmp_path, variant)["status"] == "match"


def test_redacts_diagnostics(tmp_path, capfd):
    check(tmp_path, "bad_secret", expected=2)
    out, err = capfd.readouterr()
    assert out.strip() == "Verification stopped: invalid_or_unreadable_input"
    assert not err
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "risklens.cli",
            "verify-pilot",
            "--root",
            str(tmp_path),
            "--mode",
            "NEVER-PRINT-ME",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "NEVER-PRINT-ME" not in result.stderr
    assert str(tmp_path) not in result.stderr
    assert not result.stdout


def test_no_overwrite_or_output_inside_input(tmp_path):
    check(tmp_path)
    root, reports = tmp_path / "synthetic", tmp_path / "reports"
    target = reports / "pilot-raw.report.json"
    original = target.read_bytes()
    assert verify_pilot(str(root), str(reports), "raw") == 2
    assert original == target.read_bytes()
    assert verify_pilot(str(root), str(root / "results"), "raw") == 2
    assert not (root / "results/pilot-raw.report.json").exists()


def test_symlink_is_rejected(tmp_path):
    root = tmp_path / "synthetic"
    reports = tmp_path / "reports"
    root.mkdir()
    reports.mkdir()
    try:
        (root / "data").symlink_to(reports, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks is unavailable on this platform")
    assert verify_pilot(str(root), str(reports), "saved") == 2
    report = json.loads((reports / "pilot-saved.report.json").read_text())
    assert report["failure"] == "unsafe_input"


def test_no_inferred_release_or_schema(tmp_path):
    root = tmp_path / "synthetic"
    reports = tmp_path / "reports"
    make_pilot(root)
    reports.mkdir()
    (root / "pilot_schema.json").write_text("{}", encoding="utf8")
    assert verify_pilot(str(root), str(reports), "saved") == 0
    assert verify_pilot(str(root), str(reports), "raw") == 2
    result = json.loads((reports / "pilot-raw.report.json").read_text())
    assert result["failure"] == "release_metadata_required"
