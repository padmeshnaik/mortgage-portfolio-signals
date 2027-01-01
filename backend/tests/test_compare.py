import asyncio

import httpx
import pytest

from risklens.api import Settings, create_app
from risklens.compare import PortfolioTotals, compare
from risklens.engine.outcomes import QUALIFYING
from risklens.engine.ranking import METHODS
from risklens.engine.synthetic import demo_runs
from risklens.portfolios import PortfolioContext


def _comparison(a: int, b: int):
    ctx = PortfolioContext(
        run_id="demo",
        snapshot_month="200912",
        vintage=2007,
        dpd=90,
        outcome_start="201001",
        outcome_end="201012",
        experiment=False,
        min_active=1,
        k=1,
        population=2,
        total_net_loss_cents=a + b,
    )
    return compare(
        ctx,
        [PortfolioTotals("A", 100, a, 50, 0, 0), PortfolioTotals("B", 900, b, 0, 3, 2)],
        {m: ["A", "B"] if i % 2 == 0 else ["B", "A"] for i, m in enumerate(METHODS)},
    )


def test_count_each_portfolio_once_across_four_methods() -> None:
    data = _comparison(8000000, 24000000)
    assert data.context.total_net_loss_cents == 32000000
    assert [r.curve[0].capture_pct for r in data.methods] == [25, 75, 25, 75]
    assert [r.curve[-1].capture_pct for r in data.methods] == [100] * 4
    assert _comparison(10, 10).methods[0].curve[0].capture_pct == 50
    assert data.methods[0].curve[0].disclosure_pct is None
    assert data.methods[0].curve[-1].disclosure_pct == pytest.approx(200 / 3)
    assert data.methods[0].curve[-1].unknown_share_pct == 5


def test_signed_curve_can_fall_or_exceed_100() -> None:
    data = _comparison(-10, 30)
    assert [r.curve[0].capture_pct for r in data.methods] == [-50, 150, -50, 150]
    assert all(r.curve[-1].capture_pct == 100 for r in data.methods)


@pytest.mark.parametrize("gain", [-10, -15])
def test_nonpositive_capture_is_null_with_reason(gain: int) -> None:
    data = _comparison(gain, 10)
    assert data.capture_unavailable_reason
    assert all(p.capture_pct is None for m in data.methods for p in m.curve)
    assert data.methods[0].curve[0].selected_net_loss_cents == gain


@pytest.mark.usefixtures("postgres")
def test_published_curves_match_frozen_results() -> None:
    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(Settings())),
            base_url="http://test",
        ) as client:
            assert (await client.get("/api/runs/missing/compare")).status_code == 404
            for run in demo_runs():
                meta = run.frozen.snapshot.metadata
                response = await client.get(f"/api/runs/{meta.run_id}/compare")
                body = response.raise_for_status().json()
                assert response.headers["cache-control"] == "private, no-store"
                assert "loan_id" not in response.text
                n = len(run.frozen.scores)
                assert body["context"]["population"] == n
                total = sum(p.disclosed_net_loss_cents for p in run.outcomes.portfolios)
                assert body["context"]["total_net_loss_cents"] == total
                events = [r for r in run.outcomes.loans if r.exit_code in QUALIFYING]
                assert body["qualifying_events"] == len(events)
                assert body["disclosed_events"] == sum(
                    r.known_loss_cents is not None for r in events
                )
                for series, expected, rank in zip(
                    body["methods"], run.comparisons, run.frozen.rankings, strict=True
                ):
                    assert series["method"] == expected.method
                    curve = series["curve"]
                    assert [p["k"] for p in curve] == list(range(1, n + 1))
                    assert curve[-1]["selected_net_loss_cents"] == total
                    assert curve[-1]["capture_pct"] == 100
                    point = curve[meta.params.k - 1]
                    assert (
                        point["selected_balance_cents"]
                        == expected.selected_balance_cents
                    )
                    assert (
                        point["selected_net_loss_cents"]
                        == expected.selected_net_loss_cents
                    )
                    assert point["capture_pct"] == pytest.approx(
                        float(expected.capture_pct)
                    )
                    assert point["unknown_share_pct"] == pytest.approx(
                        float(expected.selected_unknown_balance_pct)
                    )
                    selected = [
                        r for r in events if r.loan.portfolio_id in rank.selected
                    ]
                    assert point["qualifying_events"] == len(selected)
                    assert point["disclosed_events"] == sum(
                        r.known_loss_cents is not None for r in selected
                    )

    asyncio.run(check())
