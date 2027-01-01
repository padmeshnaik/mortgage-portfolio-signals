"""Aggregate-only publication evidence, scoped like portfolio reads."""

import re
from dataclasses import replace
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from .access import owner, token
from .engine.parameters import DEMO_RELEASE
from .engine.quality import VERSION, Check, unavailable
from .engine.quality_example import invalid_example
from .experiments.catalog import CUTOFF
from .portfolios import PortfolioContext, _context
from .storage import schema_v1 as t
from .storage.connection import database
from .storage.jobs_v1 import jobs
from .storage.quality import checks


class QualityReport(BaseModel):
    run_id: str
    snapshot_month: str
    context: PortfolioContext | None
    origin: Literal["publication", "replay", "rejected", "unavailable"]
    release: str
    cutoff_month: str
    source_revision: str | None = None
    input_digest: str | None = None
    dataset_checksum: str | None = None
    schema_version: int | None = None
    checks: list[Check]


def _hash(value: str) -> str | None:
    return value if re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", value) else None


def _report(
    conn: sa.Connection, run_id: str, snapshot: str, ctx: PortfolioContext | None
) -> QualityReport:
    registry = unavailable(run_id, snapshot)
    origin = "unavailable"
    for row in conn.execute(
        sa.select(checks)
        .filter_by(run_id=run_id, snapshot_month=snapshot)
        .where(checks.c.rule_version.in_(("1.0", VERSION)))
        .order_by(checks.c.rule_version)
    ):
        if row.name not in registry:
            continue
        origin = row.origin
        registry[row.name] = replace(
            registry[row.name],
            rule_version=row.rule_version,
            status=row.status,
            passed=row.passed,
            count=row.count,
            numerator=row.numerator,
            denominator=row.denominator,
        )
    common = dict(
        run_id=run_id,
        snapshot_month=snapshot,
        context=ctx,
        origin=origin,
        checks=list(registry.values()),
        release=DEMO_RELEASE.name,
    )
    if ctx is None:
        return QualityReport(**common, cutoff_month=CUTOFF)
    r, d = t.runs.c, t.datasets.c
    source = conn.execute(
        sa.select(r.source_revision, r.input_digest, d.checksum, d.schema)
        .select_from(t.runs)
        .join(t.datasets)
        .where(
            r.run_id == run_id,
            r.snapshot_month == snapshot,
            d.mode == "synthetic",
            d.release == DEMO_RELEASE.name,
        )
    ).one_or_none()
    if (
        source is None
        or not ctx.availability
        or not ctx.availability.performance_cutoff
    ):
        raise HTTPException(404, "Unknown run")
    return QualityReport(
        **common,
        cutoff_month=ctx.availability.performance_cutoff,
        input_digest=_hash(source.input_digest),
        dataset_checksum=_hash(source.checksum),
        source_revision=_hash(source.source_revision),
        schema_version=source.schema.get("version"),
    )


def quality_router(enabled: bool) -> APIRouter:
    router = APIRouter()

    @router.get("/api/runs/{run_id}/quality")
    def quality(run_id: str, request: Request, response: Response) -> QualityReport:
        response.headers["Cache-Control"] = "private, no-store"
        with database().connect() as conn:
            if enabled and token(request):
                failed = conn.scalar(
                    sa.select(jobs.c.snapshot_month).where(
                        jobs.c.run_id == run_id,
                        jobs.c.owner_hash == owner(request),
                        jobs.c.status == "failed",
                    )
                )
                if failed:
                    return _report(conn, run_id, failed, None)
            ctx = _context(conn, request, run_id, enabled)
            return _report(conn, run_id, ctx.snapshot_month, ctx)

    @router.get("/api/quality/synthetic-example")
    def example(response: Response) -> list[Check]:
        response.headers["Cache-Control"] = "no-store"
        return invalid_example()

    return router
