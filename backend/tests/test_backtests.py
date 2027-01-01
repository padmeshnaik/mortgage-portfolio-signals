import asyncio
from dataclasses import asdict, replace

import httpx
import pytest

from risklens.api import Settings, create_app
from risklens.engine import backtest as bt
from risklens.engine.synthetic import demo_runs


def test_pilot_is_separate_and_preserves_the_original_result() -> None:
    original = next(demo_runs())
    pilot = bt.annual("pilot", bt.PILOT, 2009)
    assert (pilot.first_vintage, pilot.last_vintage) == (2007, 2007)
    assert pilot.input_digest == original.frozen.snapshot.metadata.input_digest
    assert [m.ranking for m in pilot.methods] == list(original.frozen.rankings)
    assert pilot.total_loss_cents == original.comparisons[0].total_net_loss_cents
    assert (pilot.window_start, pilot.horizon_end, pilot.required_through) == (
        "201001",
        "201012",
        "201101",
    )
    with pytest.raises(ValueError):
        replace(bt.PILOT, k=5)


def test_repeated_state_vintages_keep_separate_years_and_coverage() -> None:
    plan = replace(bt.DEFAULT, first_year=2005, last_year=2008, holdout_start=None)
    period = bt.evaluate_period("one", plan)
    a, b, gap, c = period.years
    assert (a.first_vintage, a.last_vintage) == (2000, 2004)
    assert (b.first_vintage, b.last_vintage) == (2001, 2005)
    assert "PR_2003" in a.methods[0].ranking.ordered
    assert "PR_2003" in b.methods[0].ranking.ordered
    assert a.input_digest != b.input_digest
    assert a.total_loss_cents != b.total_loss_cents
    assert a.unknown_balance_cents > 0 and 0 < a.coverage_pct < 100
    assert gap.exclusion and gap.total_loss_cents is gap.coverage_pct is None
    assert period.included == ["200512", "200612", "200812"]
    assert (
        period.pooled_total_cents
        == a.total_loss_cents + b.total_loss_cents + c.total_loss_cents
    )
    assert a.methods[0].stability_pct is c.methods[0].stability_pct is None
    selected = set(b.methods[0].ranking.selected)
    assert b.methods[0].stability_pct == 10 * len(
        selected.intersection(a.methods[0].ranking.selected)
    )
    assert b.overlap_pct == 10 * len(
        selected.intersection(b.methods[1].ranking.selected)
    )
    assert (
        b.difference_cents
        == b.methods[1].selected_loss_cents - b.methods[0].selected_loss_cents
    )
    with pytest.raises(ValueError):
        bt.summarize([a, a])
    with pytest.raises(ValueError):
        bt.summarize([a, replace(b, run_id="two")])


def test_followup_matches_next_december_and_outcomes_cannot_change_rankings(
    monkeypatch,
) -> None:
    params = bt.Parameters(snapshot="200812", vintage=2007, seed=42)
    current = bt.annual_snapshot("one", params, 2007)
    following = bt.annual_snapshot("one", replace(params, snapshot="200912"), 2007)
    ids = bt.rank(current).starting_ids
    assert len(ids) == len(current.loans)
    observed = {
        o.loan_id
        for o in bt.annual_history(ids, params)
        if o.reporting_month == "200912" and not o.exit_code
    }
    assert observed == ids.intersection(bt.rank(following).starting_ids)

    original = bt.annual_history

    def reverse_losses(ids, params):
        for o in original(ids, params):
            yield replace(o, loss_cents=-o.loss_cents) if o.loss_cents else o

    before = bt.annual("one", bt.DEFAULT, 2008)
    monkeypatch.setattr(bt, "annual_history", reverse_losses)
    after = bt.annual("one", bt.DEFAULT, 2008)
    assert [m.ranking for m in before.methods] == [m.ranking for m in after.methods]
    assert after.total_loss_cents == -before.total_loss_cents < 0
    assert after.exclusion and all(m.capture_pct is None for m in after.methods)
    assert bt.summarize([after]).pooled_total_cents is None


def test_unequal_totals_signed_captures_and_overlapping_windows() -> None:
    base = bt.annual("one", bt.DEFAULT, 2005)

    def amounts(year: int, selected: int, total: int) -> bt.Year:
        return replace(
            base,
            snapshot=f"{year}12",
            window_start=f"{year + 1}01",
            horizon_end=f"{year + 1}12",
            total_loss_cents=total,
            methods=[
                replace(
                    m, selected_loss_cents=selected, capture_pct=100 * selected / total
                )
                for m in base.methods
            ],
        )

    a, b = amounts(2005, -10, 100), amounts(2006, 330, 300)
    loss = replace(amounts(2007, 10, -50), exclusion="nonpositive")
    period = bt.summarize([a, b, loss])
    assert period.pooled_total_cents == 400
    for m in period.summaries:
        assert (m.mean_capture_pct, m.pooled_capture_pct, m.pooled_selected_cents) == (
            50,
            80,
            320,
        )
    assert bt.summarize([loss]).summaries[0].pooled_capture_pct is None
    overlap = bt.summarize([a, replace(b, window_start=a.horizon_end)])
    assert "repeated outcomes" in overlap.years[1].exclusion
    assert overlap.pooled_total_cents == 100


def test_cutoff_delay_and_consistent_k() -> None:
    a, b, delay, incomplete = bt.evaluate_period("x", bt.DEFAULT, holdout=True).years
    assert a.methods and b.methods
    assert delay.required_through == "201301" and "delay" in delay.exclusion
    assert "performance" in incomplete.exclusion
    assert delay.methods == incomplete.methods == []
    fixed = replace(
        bt.DEFAULT, cohort="fixed", first_vintage=2005, last_vintage=2005, k=16
    )
    assert "unfinished" in bt.annual("x", fixed, 2005).exclusion
    full = bt.annual("x", fixed, 2006)
    assert full.trivial and all(m.capture_pct == 100 for m in full.methods)
    small = bt.annual("x", replace(fixed, min_active=16), 2006)
    assert small.population < 16 and small.methods == [] and "K" in small.exclusion
    changed = bt.annual("x", replace(fixed, dpd=120), 2006)
    assert changed.total_loss_cents == full.total_loss_cents
    assert changed.methods[0].ranking != full.methods[0].ranking


@pytest.mark.usefixtures("postgres")
def test_saved_holdout_gate_is_owner_scoped_and_idempotent(monkeypatch) -> None:
    observed = []
    original = bt.annual

    def track(run_id, plan, year):
        observed.append(year)
        return original(run_id, plan, year)

    monkeypatch.setattr(bt, "annual", track)

    async def check():
        from synthetic_auth import login, private_settings

        app = create_app(private_settings())
        transport = httpx.ASGITransport(app=app)
        url = "/api/backtests"
        async with (
            httpx.AsyncClient(transport=transport, base_url="http://test") as a,
            httpx.AsyncClient(transport=transport, base_url="http://test") as b,
        ):
            plan = asdict(replace(bt.DEFAULT, first_year=2008, last_year=2010))
            assert (await a.post(url, json=plan)).status_code == 401
            login(a)
            login(b)
            assert (
                await a.post(url, json=plan | {"delay_months": 0})
            ).status_code == 422
            assert (
                await a.post(url, json=plan | {"holdout_start": 2008})
            ).status_code == 422
            saved = (await a.post(url, json=plan)).json()
            resource = url + "/" + saved["run_id"]
            assert saved["holdout"] is None and saved["frozen_at"] is None
            assert (await a.post(url, json=plan)).json() == saved
            assert (await b.get(resource)).status_code == 404
            assert (await b.post(resource + "/freeze")).status_code == 404
            assert (await a.post(resource + "/holdout")).status_code == 409
            assert (
                await a.post(resource + "/freeze", json={"k": 1})
            ).status_code == 422
            frozen = (await a.post(resource + "/freeze")).json()
            assert frozen["frozen_at"] and observed == [2008]
            assert (await b.post(resource + "/holdout")).status_code == 404
            result = (await a.post(resource + "/holdout")).json()
            assert result["holdout"]["included"] == ["200912", "201012"]
            assert result["protocol_hash"] == saved["protocol_hash"]
            assert result["development"] == saved["development"]
            assert (await a.post(resource + "/holdout")).json() == result
            assert (await a.get(resource)).json() == result
            assert observed == [2008, 2009, 2010]
            assert len((await a.get(url)).json()) == 1
            assert (await b.get(url)).json() == []

    asyncio.run(check())


def test_public_backtest_is_preset_only() -> None:
    async def check():
        transport = httpx.ASGITransport(app=create_app(Settings()))
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            response = await client.get("/api/backtests/preset?pilot=true")
            assert response.json()["plan"] == asdict(bt.PILOT)
            assert "SYN-" not in response.text
            assert (
                await client.post("/api/backtests", json=asdict(bt.DEFAULT))
            ).status_code == 403

    asyncio.run(check())
