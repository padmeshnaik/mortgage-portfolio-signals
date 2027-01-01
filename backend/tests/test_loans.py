"""Invented loan paths only. Exercise the public allowlist and disclosure rules."""

import asyncio
from dataclasses import replace

import httpx
import pytest

from risklens.api import Settings, create_app
from risklens.engine import pipeline
from risklens.engine.loader import Observation, Origination, SnapshotRow
from risklens.engine.parameters import Parameters
from risklens.engine.synthetic import demo_runs
from risklens.loans import _detail, _index


@pytest.mark.parametrize(
    "code,amount,expected,reason",
    [
        ("01", None, 0, "normal_payoff"),
        ("09", 12345, 12345, "disclosed_loss"),  # Synthetic REO example
        ("09", -111, -111, "disclosed_loss"),
        ("09", None, None, "qualifying_missing_loss"),
        ("", None, None, "incomplete_followup"),
    ],
)
def test_synthetic_path(code, amount, expected, reason) -> None:
    key = "SYN-AK-0000"
    event = Observation(key, "201004", code, "201003" if code else "", amount)
    # A second loan gives the portfolio a known outcome for evaluation.
    peer = "SYN-AK-0001"
    result = pipeline.run(
        Parameters(k=1, seed=42),
        [Origination(i, "AK") for i in (key, peer)],
        [SnapshotRow(i, "200912", 120000, "3") for i in (key, peer)],
        lambda ids: [event, Observation(peer, "201012")],
    )
    record = _detail(
        result.frozen.snapshot.metadata, result.outcomes.loans[0], {"201004"}
    )
    assert record.reason == reason and record.known_loss_cents == expected
    assert record.exit_code == (code or None)
    assert record.effective_month == ("201003" if code else None)
    assert record.reporting_month == ("201004" if code else None)
    assert record.disclosure_month == ("201004" if reason == "disclosed_loss" else None)
    assert record.follow_up[0].source == "gap"
    assert record.follow_up[3].source == "observation"
    assert record.follow_up[3].principal_cents is None
    assert record.follow_up[-1].source == ("after_exit" if code else "gap")
    assert not record.seen_at_end
    assert record.contribution.behind_balance_cents == 120000
    assert [p.status for p in record.through_snapshot][1:3] == ["RA", "XX"]
    assert record.through_snapshot[-1].status == "3"


@pytest.mark.usefixtures("postgres")
def test_public_loan_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(Settings(development=False))

    def forbidden(*args):
        pytest.fail("Loan read attempted to rerank")

    monkeypatch.setattr(pipeline, "rank", forbidden)

    async def check() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            first, second, _ = (await client.get("/api/demo/runs")).json()
            url = "/api/runs/" + first["run_id"]
            next_url = "/api/runs/" + second["run_id"]
            options = url + "/portfolios/AK_2007/loans"
            response = await client.get(options)
            assert response.status_code == 200
            choices = response.json()
            assert len(choices) == next(
                p["loans"] for p in first["portfolios"] if p["state"] == "AK"
            )
            assert all(c["loan_id"].startswith("SYN-AK-") for c in choices)
            panel = _index()[first["run_id"]]
            survivor = next(
                r for r in panel.loans.values() if r.seen_at_end and not r.exit_code
            )
            path = "/loans/" + survivor.loan_id
            response = (await client.get(url + path)).raise_for_status()
            assert response.headers["cache-control"] == "private, no-store"
            one = response.json()
            two = (await client.get(next_url + path)).raise_for_status().json()
            assert one["loan_id"] == two["loan_id"]
            assert one["run_id"] == first["run_id"]
            assert two["run_id"] == second["run_id"]
            assert one["snapshot_month"] == "200912"
            assert one["availability"] == first["availability"]
            assert two["snapshot_month"] == one["outcome_end"] == "201012"
            assert one["contribution"] != two["contribution"]
            assert len(one["follow_up"]) == 12
            assert one["follow_up"][0]["source"] == "observation"
            assert all(
                point["principal_cents"] is None and point["status"] is None
                for point in one["follow_up"]
            )
            exited = next(r for r in panel.loans.values() if r.exit_code)
            assert (await client.get(url + "/loans/" + exited.loan_id)).is_success
            for bad in [
                next_url + "/loans/" + exited.loan_id,
                url + "/loans/123456",
                url + "/loans/SYN-AK-9999",
                url + path + "?path=some-file",
                options + "?file=example",
                url + "/portfolios/AK_2008/loans",
                "/api/runs/" + "0" * 64 + path,
            ]:
                denied = await client.get(bad)
                assert denied.status_code == 404
                assert denied.json() == {"detail": "History unavailable"}
            monkeypatch.setitem(
                _index(), first["run_id"], replace(panel, result_hash="0" * 64)
            )
            assert (await client.get(url + path)).status_code == 404
            assert (await client.get(options)).status_code == 404

    asyncio.run(check())


def test_rejects_unsupported_release() -> None:
    result = next(demo_runs())
    meta = result.frozen.snapshot.metadata
    release = replace(meta.params.release, name="unsupported-fixture")
    changed = replace(meta, params=replace(meta.params, release=release))
    with pytest.raises(ValueError, match="synthetic release"):
        _detail(changed, result.outcomes.loans[0], set())


def test_full_panel_contributions_reconcile() -> None:
    for result in demo_runs():
        panel = _index()[result.frozen.snapshot.metadata.run_id]
        for score in result.frozen.scores:
            parts = [
                panel.loans[row.loan_id].contribution
                for row in panel.portfolios[score.portfolio_id]
            ]
            assert sum(x.loans for x in parts) == score.n
            assert sum(x.behind_loans for x in parts) == score.d
            assert sum(x.balance_cents for x in parts) == score.b
            assert sum(x.behind_balance_cents for x in parts) == score.u
