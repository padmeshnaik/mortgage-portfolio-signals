import asyncio

import httpx
import pytest
import sqlalchemy as sa

from risklens.api import Settings, create_app
from risklens.engine import pipeline
from risklens.storage.connection import database


@pytest.mark.usefixtures("postgres")
def test_synthetic_selection_and_reveal(monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(Settings())

    def forbidden(*args: object) -> None:
        pytest.fail("A dashboard read tried to rank the portfolios again")

    monkeypatch.setattr(pipeline, "rank", forbidden)

    async def check() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            queries = []

            def collect(_conn, _cursor, sql, *_args):
                queries.append(sql)

            sa.event.listen(database(), "before_cursor_execute", collect)
            try:
                runs = (await client.get("/api/demo/runs")).raise_for_status().json()
            finally:
                sa.event.remove(database(), "before_cursor_execute", collect)
            assert len(queries) == 3
            assert not any(
                "portfolio_outcomes" in sql or "comparisons" in sql for sql in queries
            )
            assert len({r["run_id"] for r in runs}) == len(runs) == 3
            presets = (await client.get("/api/demo/presets")).raise_for_status().json()
            assert [p["run_id"] for p in presets] == [r["run_id"] for r in runs]
            assert "loan_id" not in str(presets)
            for run in runs:
                preset = next(p for p in presets if p["run_id"] == run["run_id"])
                portfolios = {p["portfolio_id"]: p for p in run["portfolios"]}
                assert len(run["selections"]) == 4
                assert "loss" not in str(run) and "loan_id" not in str(run)
                assert "unknown_balance" not in str(run)
                for p in portfolios.values():
                    assert p["portfolio_id"] == f"{p['state']}_{p['vintage']}"
                    assert p["count_rate"] == p["behind_loans"] / p["loans"]
                for selection in run["selections"]:
                    order = preset["orders"][selection["method"]]
                    assert sorted(order) == sorted(portfolios)
                    assert order[: preset["k"]] == selection["selected"]
                    assert len(selection["selected"]) == run["k"]
                    assert selection["exposure_cents"] == sum(
                        portfolios[key]["balance_cents"]
                        for key in selection["selected"]
                    )
                url = f"/api/demo/runs/{run['run_id']}/outcomes"
                history = (await client.get(url)).raise_for_status().json()
                assert history == (await client.get(url)).json()
                assert "loan_id" not in str(history)
                assert history["run_id"] == run["run_id"]
                assert history["portfolio_loss_cents"].keys() == portfolios.keys()
                assert history["portfolio_unknown_balance_cents"] == {
                    key: p["unknown_balance_cents"]
                    for key, p in preset["portfolios"].items()
                }
                assert history["portfolio_loss_cents"] == {
                    key: p["net_loss_cents"] for key, p in preset["portfolios"].items()
                }
                assert history["total_net_loss_cents"] == sum(
                    history["portfolio_loss_cents"].values()
                )
            assert (
                await client.get("/api/demo/runs/missing/outcomes")
            ).status_code == 404
            assert (await client.get("/api/demo/runs")).json() == runs

    asyncio.run(check())
