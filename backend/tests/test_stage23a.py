"""Financial gates, information boundaries and legacy disclosure metadata."""

import asyncio
import csv
from dataclasses import replace
from io import BytesIO, StringIO
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from pypdf import PdfReader

from risklens.api import Settings, create_app
from risklens.engine.loader import Observation
from risklens.engine.outcomes import measure
from risklens.engine.quality import PublicationBlocked, assess, require_publishable
from risklens.engine.synthetic import demo_runs
from risklens.offline.audit import Audit
from risklens.offline.saved import OBSERVED, _outcome
from risklens.storage import publish
from risklens.storage.connection import database


@pytest.fixture(scope="module")
def demo():
    return next(demo_runs(42))


@pytest.mark.parametrize(
    "field",
    [
        "selected_net_loss_cents",
        "selected_balance_cents",
        "selected_unknown_balance_cents",
        "selected_unknown_loans",
        "portfolios_reviewed",
        "capture_pct",
        "selected_unknown_balance_pct",
        "selected_coverage_pct",
    ],
)
def test_gate_rejects_changed_selected_metric(demo, field):
    first, *others = demo.comparisons
    bad = replace(first, **{field: getattr(first, field) + 1})
    corrupt = replace(demo, comparisons=(bad, *others))
    with pytest.raises(PublicationBlocked):
        require_publishable(assess(corrupt, "test"))


def test_gate_rejects_inconsistent_capture_reason(demo):
    first, *others = demo.comparisons
    bad = replace(first, capture_unavailable_reason="incorrect")
    with pytest.raises(PublicationBlocked):
        require_publishable(assess(replace(demo, comparisons=(bad, *others)), "test"))


def one(demo, *fields, **kwargs):
    key = demo.frozen.snapshot.loans[0].loan_id
    return measure(demo.frozen, [Observation(key, *fields)], **kwargs).loans[0]


def test_late_report_and_compatibility(demo):
    fields = ("201301", "09", "201012", 2500)
    assert one(demo, *fields).known_loss_cents is None
    from risklens.engine.availability import retrospective

    old = retrospective(demo.frozen.snapshot.metadata.params)
    assert old.information_cutoff is None
    assert one(demo, *fields, availability=old).known_loss_cents == 2500


def test_disclosure_is_separate_from_reporting(demo):
    policy = demo.outcomes.availability
    assert policy.performance_cutoff == policy.information_cutoff == "201212"
    for month, expected in [("201212", -4), ("201301", None), (None, None)]:
        item = one(demo, "201101", "09", "201012", -4, "", month)
        assert item.known_loss_cents == expected
        if expected is None:
            assert item.reason == "disclosure_unavailable"
    earlier = replace(policy, information_cutoff="201101")
    assert (
        one(demo, "201102", "09", "201012", 2, availability=earlier).known_loss_cents
        is None
    )
    with pytest.raises(ValueError, match="disclosure"):
        one(demo, "201012", availability=replace(policy, information_cutoff="201012"))


@pytest.mark.parametrize("month,amount", [("201011", 2000), ("201011", None), ("", 0)])
def test_orphan_exit_is_never_zero(demo, month, amount):
    item = one(demo, "201012", "", month, amount)
    assert item.known_loss_cents is None
    assert item.reason == "inconsistent_exit_evidence"


def test_saved_end_flag_is_independent_of_event_columns():
    audit = Audit()
    _outcome(dict(outcome_status=OBSERVED, known_loss="0", seen_at_end=False), audit)
    assert audit.differences["end_observation"] == 1


def test_out_of_window_event_alone_cannot_certify_followup(demo):
    outcome = one(demo, "201012", "09", "201101", 1)
    assert outcome.reason == "incomplete_followup"
    assert not outcome.seen_at_end and outcome.known_loss_cents is None


def test_later_correction_is_invisible_including_to_the_audit(demo):
    key = demo.frozen.snapshot.loans[0].loan_id
    visible = Observation(key, "201101", "09", "201012", -12, "", "201102")
    invisible = replace(visible, reporting_month="201301", loss_cents=500)
    result = measure(demo.frozen, [visible, invisible])
    assert result == measure(demo.frozen, [visible])
    loan = result.loans[0]
    assert loan.known_loss_cents == -12
    assert (loan.effective_month, loan.reporting_month, loan.disclosure_month) == (
        "201012",
        "201101",
        "201102",
    )


def test_contradiction_blocks_publication_despite_clean_end_row(demo):
    from risklens.engine.evaluation import evaluate

    clean = next(row for row in demo.outcomes.loans if row.reason == OBSERVED)
    bad = Observation(clean.loan.loan_id, "201011", loss_cents=0)
    source = replace(demo.source, observations=(*demo.source.observations, bad))
    outcomes = measure(demo.frozen, source.observations)
    result = replace(
        demo,
        source=source,
        outcomes=outcomes,
        comparisons=evaluate(demo.frozen, outcomes.portfolios),
    )
    checks = assess(result, "test")
    assert [r.name for r in checks if r.severity == "blocking" and not r.passed] == [
        "inconsistent_exit_evidence"
    ]
    with pytest.raises(PublicationBlocked):
        require_publishable(checks)


def test_legacy_is_explicit_and_not_eligible():
    last = list(demo_runs())[-1]
    policy = last.outcomes.availability
    assert policy.mode == "retrospective_compatibility" and policy.legacy_exception
    assert not policy.disclosure_eligible and policy.required_through == "201301"
    assert policy.information_cutoff is None
    with pytest.raises(ValueError, match="disclosure"):
        measure(last.frozen, last.source.observations)
    with pytest.raises(PublicationBlocked):
        require_publishable(assess(last, "owned-experiment"))


@pytest.mark.usefixtures("postgres")
def test_database_rechecks_inserted_amounts(demo, monkeypatch):
    original = publish._payload

    def corrupt(result):
        payload = original(result)
        payload[publish.t.comparisons][0]["selected_net_loss_cents"] += 1
        return payload

    monkeypatch.setattr(publish, "_payload", corrupt)
    with (
        pytest.raises(sa.exc.DBAPIError, match="financial"),
        database("writer").begin() as conn,
    ):
        publish.publish_synthetic(conn, demo, "test", experiment_id=uuid4().hex)


@pytest.mark.usefixtures("postgres")
def test_release_dates_across_api_and_artifacts():
    async def exercise():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(Settings())),
            base_url="http://test",
        ) as c:
            runs = (await c.get("/api/demo/runs")).json()
            for row in runs:
                policy = row["availability"]
                assert policy["performance_cutoff"] == "201212"
                assert policy["outcome_end"] == row["outcome_end"]
                assert policy["legacy_exception"] == (row["snapshot"] == "201112")
                path = "/api/runs/" + row["run_id"]
                quality = (await c.get(path + "/quality")).json()
                assert quality["cutoff_month"] == "201212"
                assert quality["context"]["availability"] == policy
                exports = (await c.get(path + "/exports")).json()
                assert {entry["kind"] for entry in exports} == {"json", "csv", "pdf"}
                for entry in exports:
                    data = await c.get("/api/artifacts/" + entry["artifact_id"])
                    if entry["kind"] == "json":
                        assert data.json()["schema_version"] == 2
                        run = data.json()["runs"][0]
                        assert run["cutoff_month"] == "201212"
                        assert run["parameters"]["availability"] == policy
                    elif entry["kind"] == "csv":
                        first = next(
                            csv.DictReader(StringIO(data.content.decode("utf-8-sig")))
                        )
                        assert first["performance_cutoff"] == "201212"
                        assert first["outcome_end"] == row["outcome_end"]
                        assert first["evaluation_mode"] == policy["mode"]
                        assert int(first["legacy_exception"]) == int(
                            policy["legacy_exception"]
                        )
                    else:
                        pdf = PdfReader(BytesIO(data.content))
                        text = " ".join(p.extract_text() for p in pdf.pages)
                        assert "Performance cutoff 201212" in text
                        assert ("Legacy exception" in text) == policy[
                            "legacy_exception"
                        ]

    asyncio.run(exercise())
