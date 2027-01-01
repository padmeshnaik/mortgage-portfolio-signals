"""HTTP adapters for local backtests and two read-only synthetic presets."""

from dataclasses import replace
from functools import cache

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ConfigDict
from pydantic.dataclasses import dataclass

from .access import Owner
from .engine.backtest import DEFAULT, PILOT, Plan, evaluate_period, policy
from .storage import backtests as archive
from .storage.backtests import BacktestReport, SavedProtocol
from .storage.publish import source_revision


@dataclass(config=ConfigDict(extra="forbid"), frozen=True)
class ProtocolRequest(Plan):
    """The release, disclosure delay and horizon are fixed on the server."""


@cache
def _preset(pilot: bool) -> BacktestReport:
    plan = PILOT if pilot else replace(DEFAULT, last_year=2008, holdout_start=None)
    revision = source_revision()
    key = "pilot" if pilot else "preview"
    return BacktestReport(
        run_id=key,
        plan=plan,
        policy=policy(plan),
        revision=revision,
        protocol_hash=archive.fingerprint(plan, revision),
        created_at=None,
        frozen_at=None,
        evaluated_at=None,
        development=evaluate_period(key, plan),
        holdout=None,
    )


async def _empty(request: Request) -> None:
    if await request.body() or request.query_params:
        raise HTTPException(422, "Saved settings cannot be changed")


def _transition(run_id: str, session: str, *, evaluate: bool) -> BacktestReport:
    try:
        action = archive.holdout if evaluate else archive.freeze
        return action(run_id, session)
    except archive.MissingProtocol as exc:
        raise HTTPException(404, str(exc)) from exc
    except archive.ProtocolConflict as exc:
        raise HTTPException(409, str(exc)) from exc


def backtest_router(enabled: bool) -> APIRouter:
    routes = APIRouter(prefix="/api", tags=["Backtests"])

    @routes.get("/backtests/preset")
    def preset(pilot: bool = False) -> BacktestReport:
        return _preset(pilot)

    def local(response: Response) -> None:
        response.headers["Cache-Control"] = "private, no-store"
        if not enabled:
            raise HTTPException(403, "Local synthetic backtests are disabled")

    private = APIRouter(prefix="/backtests", dependencies=[Depends(local)])

    @private.get("")
    def listing(session: Owner) -> list[SavedProtocol]:
        return archive.listing(session)

    @private.get("/{run_id}")
    def report(run_id: str, session: Owner) -> BacktestReport:
        try:
            return archive.report(run_id, session)
        except archive.MissingProtocol as exc:
            raise HTTPException(404, str(exc)) from exc

    @private.post("")
    def save(plan: ProtocolRequest, session: Owner) -> BacktestReport:
        try:
            return archive.save(plan, session)
        except archive.ProtocolLimit as exc:
            raise HTTPException(429, str(exc)) from exc

    @private.post("/{run_id}/freeze", dependencies=[Depends(_empty)])
    def freeze(run_id: str, session: Owner) -> BacktestReport:
        return _transition(run_id, session, evaluate=False)

    @private.post("/{run_id}/holdout", dependencies=[Depends(_empty)])
    def holdout(run_id: str, session: Owner) -> BacktestReport:
        return _transition(run_id, session, evaluate=True)

    routes.include_router(private)
    return routes
