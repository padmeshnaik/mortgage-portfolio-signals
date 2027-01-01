"""Exercise filters against durable rankings in the isolated PostgreSQL database."""

import asyncio

import httpx
import pytest
import sqlalchemy as sa

from risklens.api import Settings, create_app
from risklens.storage.connection import database

pytestmark = pytest.mark.usefixtures("postgres")


def test_paging_filters_and_deep_links() -> None:
    async def check() -> None:
        app = create_app(Settings(development=False))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            demo = (await client.get("/api/demo/runs")).json()[0]
            url = f"/api/runs/{demo['run_id']}/portfolios"

            async def page(**params):
                result = await client.get(url, params=params)
                assert result.status_code == 200
                assert result.headers["cache-control"] == "private, no-store"
                return result.json()

            full = await page(
                page_size=100, view="outcomes", sort="unknown_loans", direction="desc"
            )
            items = full["items"]
            assert full["total"] == len(items) == full["context"]["population"]
            assert len({r["unknown_loans"] for r in items}) < len(items)
            assert items == sorted(
                items, key=lambda r: (-r["unknown_loans"], r["portfolio_id"])
            )
            pages = [
                await page(
                    page_size=3,
                    page=n,
                    view="outcomes",
                    sort="unknown_loans",
                    direction="desc",
                )
                for n in range(1, 7)
            ]
            assert [r for p in pages for r in p["items"]] == items
            assert (await page(page=90))["items"] == []
            denominator = sum(r["net_loss_cents"] for r in items)
            assert full["context"]["total_net_loss_cents"] == denominator
            for selection in demo["selections"]:
                method = selection["method"]
                selected = await page(method=method, selected_only=True)
                assert selected["total"] == demo["k"]
                assert [r["portfolio_id"] for r in selected["items"]] == selection[
                    "selected"
                ]
                assert selected["context"] == full["context"]
            pr = next(r for r in items if r["state"] == "PR")
            amount = pr["balance_cents"]
            narrowed = await page(
                state="pr",
                vintage=2007,
                search="PR_20",
                min_loans=pr["loans"],
                min_balance_cents=amount,
                max_balance_cents=amount,
                min_rate_pct=0,
                max_rate_pct=100,
            )
            assert narrowed["items"] == [pr]
            assert narrowed["context"] == full["context"]
            assert (await page(state="PR", min_loans=pr["loans"] + 1))["total"] == 0
            assert (await page(state="PR", max_balance_cents=amount - 1))["total"] == 0
            assert (await page(vintage=2006))["total"] == 0
            assert (await page(search="%"))["total"] == 0
            assert (await page(min_rate_pct=10))["total"] == sum(
                10 * r["behind_loans"] >= r["loans"] for r in items
            )
            assert (await page(max_rate_pct=5))["total"] == sum(
                20 * r["behind_loans"] <= r["loans"] for r in items
            )
            assert len(pr["ranks"]) == 4
            assert pr["coverage"] == pytest.approx(
                1 - pr["unknown_balance_cents"] / amount
            )
            detail = (await client.get(url + "/PR_2007")).json()
            assert detail == {"context": full["context"], "portfolio": pr}
            assert (await client.get(url + "/XX_2007")).status_code == 404
            assert (await client.get("/api/runs/missing/portfolios")).status_code == 404
            for bad in [
                {"sort": "unknown"},
                {"page": 0},
                {"page_size": 101},
                {"min_balance_cents": 100, "max_balance_cents": 99},
                {"min_rate_pct": 101},
                {"min_loans": 0},
                {"method": "invalid"},
            ]:
                assert (await client.get(url, params=bad)).status_code == 422

    asyncio.run(check())


def test_filter_indexes() -> None:
    with database().connect() as conn:
        indexes = set(
            conn.scalars(
                sa.text("SELECT indexname FROM pg_indexes WHERE schemaname='public'")
            )
        )
    assert {
        "ix_portfolio_state",
        "ix_portfolio_loans",
        "ix_frozen_score",
        "ix_rankings_top",
        "ix_metrics_exposure",
    } <= indexes
