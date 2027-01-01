import asyncio
from dataclasses import replace

import httpx
import pytest
from pydantic import ValidationError

from risklens.api import Settings, create_app
from risklens.engine.preprocessing import preprocess
from risklens.engine.ranking import rank
from risklens.engine.synthetic import experiment_inputs
from risklens.experiments.catalog import Catalog, Configuration


@pytest.mark.parametrize(
    "change",
    [
        {"snapshot_month": "201112"},
        {"snapshot_month": "201212"},
        {"snapshot_month": "201013"},
        {"horizon_months": 24},
        {"dpd": 30},
        {"k": 100},
        {"min_active": 51},
        {"dataset_version": "private"},
        {"seed": 97},
        {"vintage": 2020},
    ],
)
def test_unsupported_request(change: dict) -> None:
    with pytest.raises(ValidationError):
        Configuration.model_validate(Catalog().default.model_dump() | change)


def test_threshold_changes_affected_balance_without_changing_cohort() -> None:
    catalog = Catalog()
    assert catalog.snapshots == ("200912", "201012")
    affected = []
    ids = []
    for dpd, bucket in [(60, 2), (90, 3), (120, 4)]:
        params = Configuration(
            **(catalog.default.model_dump() | {"dpd": dpd})
        ).parameters()
        assert params.serious_bucket == bucket
        snapshot = preprocess(params, *experiment_inputs(params))
        frozen = rank(snapshot)
        ids.append(frozen.starting_ids)
        expected = sum(
            loan.balance_cents for loan in snapshot.loans if loan.bucket >= bucket
        )
        affected.append(sum(p.u for p in frozen.scores))
        assert affected[-1] == expected
        for method in frozen.rankings:
            assert set(method.ordered) == {p.portfolio_id for p in frozen.scores}
    assert ids[0] == ids[1] == ids[2]
    assert affected[0] > affected[1] > affected[2]


def test_disabled_by_default() -> None:
    async def check() -> None:
        app = create_app(Settings(development=False, bounded_demo=True))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.get("/api/catalog")).status_code == 403
            assert (await client.post("/api/experiments", json={})).status_code == 403

    asyncio.run(check())


def test_catalog_budgets_and_outcomes_across_size_filters(monkeypatch) -> None:
    from risklens.experiments import tasks

    catalog = Catalog()
    assert catalog.unavailable_snapshots == {"201112": "201301"}
    monkeypatch.setattr(tasks, "advance", lambda *_: None)
    for snapshot in catalog.snapshots:
        baseline = {}
        for minimum in catalog.min_active_choices:
            config = Configuration(
                dataset_version=catalog.dataset_version,
                snapshot_month=snapshot,
                min_active=minimum,
                k=max(catalog.k_choices),
            )
            result = tasks.compute("synthetic", 1, config)
            assert len(result.frozen.scores) >= config.k
            assert all(p.n >= minimum for p in result.frozen.scores)
            # The run identity incorporates the minimum size by design.
            outcomes = {
                p.portfolio_id: replace(p, run_id="")
                for p in result.outcomes.portfolios
            }
            if minimum == 1:
                baseline = outcomes
            else:
                assert outcomes == {
                    p.portfolio_id: baseline[p.portfolio_id]
                    for p in result.frozen.scores
                }
