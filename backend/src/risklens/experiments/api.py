"""Synthetic experiments scoped to the authenticated researcher."""

from datetime import datetime
from typing import Annotated, Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel

from ..access import Owner
from ..dashboard import MethodOutcome, _published, method_summaries
from ..engine.availability import Availability
from ..engine.parameters import DEMO_RELEASE
from ..storage.connection import database
from ..storage.jobs_v1 import jobs
from ..storage.schema_current import availability
from ..storage.schema_v1 import comparisons, datasets, runs
from .catalog import Catalog, Configuration
from .lifecycle import ACTIVE, Capacity, Conflict, expire, j, submit, terminal


class Accepted(BaseModel):
    run_id: str
    status_url: str


class Experiment(BaseModel):
    availability: Availability | None = None
    run_id: str
    status: Literal["queued", "running", "completed", "failed", "cancelled"]
    parameters: Configuration
    progress: dict[str, int]
    attempts: int
    failure: str | None
    created_at: datetime
    finished_at: datetime | None
    summaries: list[MethodOutcome]
    release: str
    result_hash: str | None


def views(conn: sa.Connection, rows: list[sa.Row]) -> list[Experiment]:
    """Batch only the completed results on the already authorized page."""
    groups: dict[tuple[str, str], dict[str, sa.Row]] = {
        (row.run_id, row.snapshot_month): {}
        for row in rows
        if row.status == "completed"
    }
    if groups:
        r, a = runs.c, availability.c
        query = (
            sa.select(comparisons, datasets.c.release, r.result_hash, a.policy)
            .select_from(runs)
            .join(datasets)
            .join_from(runs, comparisons)
            .join_from(
                runs,
                availability,
                sa.and_(a.run_id == r.run_id, a.snapshot_month == r.snapshot_month),
            )
            .where(
                sa.tuple_(r.run_id, r.snapshot_month).in_(list(groups)),
                r.status == "complete",
            )
        )
        for item in conn.execute(query):
            groups[item.run_id, item.snapshot_month][item.method] = item
    results = []
    for row in rows:
        group = groups.get((row.run_id, row.snapshot_month))
        if group is not None and len(group) != 4:
            raise HTTPException(500, "Incomplete experiment results")
        info = next(iter(group.values())) if group else None
        results.append(
            Experiment(
                **row._mapping,
                availability=info.policy if info else None,
                summaries=method_summaries(group) if group else [],
                release=info.release if info else DEMO_RELEASE.name,
                result_hash=info.result_hash if info else None,
            )
        )
    return results


def router(enabled: bool) -> APIRouter:
    def local_demo(response: Response) -> None:
        response.headers["Cache-Control"] = "private, no-store"
        if not enabled:
            raise HTTPException(403, "Experiment execution is disabled")

    routes = APIRouter(
        prefix="/api", tags=["Experiments"], dependencies=[Depends(local_demo)]
    )

    @routes.get("/catalog")
    def catalog() -> Catalog:
        return Catalog()

    @routes.post("/experiments", status_code=202)
    def create(
        config: Configuration,
        session: Owner,
        idempotency_key: Annotated[str, Header(pattern=r"^[A-Za-z0-9_.:-]{1,100}$")],
        request: Request,
        response: Response,
    ) -> Accepted:
        try:
            run_id = submit(session, idempotency_key, config)
        except Conflict as exc:
            raise HTTPException(
                409, "Key already used for different parameters"
            ) from exc
        except Capacity as exc:
            raise HTTPException(
                429, "Demo limit reached", headers={"Retry-After": "60"}
            ) from exc
        path = f"/api/experiments/{run_id}"
        request.state.submitted_run_id = run_id
        response.headers["Location"] = path
        return Accepted(run_id=run_id, status_url=path)

    @routes.get("/experiments")
    def listing(session: Owner) -> list[Experiment]:
        with database().begin() as conn:
            expire(conn, session)
            rows = conn.execute(
                sa.select(jobs)
                .where(j.owner_hash == session)
                .order_by(j.created_at.desc(), j.run_id.asc())
                .limit(50)
            ).all()
            return views(conn, list(rows))

    def find(
        conn: sa.Connection, session: str, run_id: str, lock: bool = False
    ) -> sa.Row:
        expire(conn, session, run_id)
        query = sa.select(jobs).where(j.owner_hash == session, j.run_id == run_id)
        row = conn.execute(query.with_for_update() if lock else query).one_or_none()
        if not row:
            raise HTTPException(404, "Unknown experiment")
        return row

    @routes.get("/experiments/{run_id}")
    def status(run_id: str, session: Owner) -> Experiment:
        with database().begin() as conn:
            return views(conn, [find(conn, session, run_id)])[0]

    @routes.post("/experiments/{run_id}/cancel")
    def cancel(run_id: str, session: Owner) -> Experiment:
        with database().begin() as conn:
            row = find(conn, session, run_id, True)
            if row.status in ACTIVE:
                row = conn.execute(
                    jobs.update()
                    .where(j.run_id == run_id)
                    .values(**terminal("cancelled"))
                    .returning(jobs)
                ).one()
            if row.status == "cancelled":
                return views(conn, [row])[0]
        # Commit an overdue transition even when cancellation lost the race.
        raise HTTPException(409, "Experiment already finished")

    return routes


def readiness(enabled: bool) -> dict[str, str]:
    try:
        with database().connect() as conn:
            if enabled:
                conn.execute(sa.select(j.run_id).limit(1))
            else:
                conn.execute(_published().limit(1)).one()
        if enabled:
            from .dispatcher import HEARTBEAT, broker
            from .tasks import app

            with broker() as redis:
                if (
                    not redis.get(HEARTBEAT)
                    or not app.control.inspect(timeout=1).ping()
                ):
                    raise RuntimeError("Missing worker or dispatcher")
    except Exception as exc:
        raise HTTPException(503, "Dependencies unavailable") from exc
    return {"status": "ready"}
