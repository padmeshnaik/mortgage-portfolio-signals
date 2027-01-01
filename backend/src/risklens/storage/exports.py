"""Immutable, versioned, synthetic report snapshots. No filesystem storage."""

from hashlib import sha256
from itertools import permutations
from typing import Literal
from uuid import uuid4

import sqlalchemy as sa
from pydantic import BaseModel

from ..compare import RunComparison, frozen_comparison
from ..dashboard import _published
from ..portfolios import PortfolioContext, published_context
from ..reports import (
    Manifest,
    ReportRun,
    aggregate_csv,
    differences,
    selection_summary,
)
from . import schema_v1 as t

# The PDF layout changed independently of the machine-readable manifest schema.
BUNDLE_VERSION = 3
Kind = Literal["csv", "json", "pdf"]
files = sa.table(
    "run_exports",
    *(
        sa.column(name)
        for name in (
            "artifact_id",
            "version",
            "run_id",
            "snapshot_month",
            "other_id",
            "other_month",
            "kind",
            "prebuilt",
            "checksum",
            "payload",
        )
    ),
)


class Artifact(BaseModel):
    artifact_id: str
    kind: Kind
    checksum: str
    size_bytes: int


def project(
    conn: sa.Connection, ctx: PortfolioContext
) -> tuple[ReportRun, RunComparison]:
    key = dict(run_id=ctx.run_id, snapshot_month=ctx.snapshot_month)
    row = conn.execute(sa.select(t.runs).filter_by(**key)).one()
    dataset = conn.execute(
        sa.select(t.datasets).filter_by(dataset_id=row.dataset_id, mode="synthetic")
    ).one()
    exclusions = conn.execute(
        sa.text("""
        SELECT excluded,reasons FROM export_exclusions
        WHERE run_id=:run_id AND snapshot_month=:snapshot_month
    """),
        key,
    ).one_or_none()
    count = conn.scalar(sa.select(sa.func.sum(t.metrics.c.loans)).filter_by(**key))
    data, orders = frozen_comparison(conn, ctx)
    methods, overlap = selection_summary(data, orders)
    total = data.methods[0].curve[-1]
    params = row.parameters
    if not ctx.availability or not ctx.availability.performance_cutoff:
        raise ValueError("Missing release metadata")
    report = ReportRun(
        parameters=ctx,
        horizon_months=params["horizon"],
        seed=params["seed"],
        eligibility_mode=params["mode"],
        dataset_version=params.get("dataset_version", dataset.dataset_id),
        release=dataset.release,
        cutoff_month=ctx.availability.performance_cutoff,
        dataset_checksum=dataset.checksum,
        input_digest=row.input_digest,
        result_hash=row.result_hash,
        source_revision=row.source_revision,
        engine_version=row.engine_version,
        started_at=row.started_at,
        finished_at=row.finished_at,
        eligible_loans=count,
        starting_balance_cents=total.selected_balance_cents,
        unknown_balance_cents=total.unknown_balance_cents,
        excluded=exclusions.excluded if exclusions else None,
        exclusion_reasons=exclusions.reasons if exclusions else None,
        capture_unavailable_reason=data.capture_unavailable_reason,
        methods=methods,
        selection_overlap=overlap,
    )
    return report, data


def bundle(
    conn: sa.Connection, contexts: list[PortfolioContext], *, build: bool
) -> list[Artifact]:
    a = contexts[0]
    b = contexts[1] if len(contexts) == 2 else None
    key = dict(
        run_id=a.run_id,
        snapshot_month=a.snapshot_month,
        other_id=b.run_id if b else None,
        other_month=b.snapshot_month if b else None,
    )
    if build:
        lock_key = int(sha256(str(key).encode()).hexdigest()[:15], 16)
        conn.execute(sa.select(sa.func.pg_advisory_xact_lock(lock_key)))
    c = files.c
    query = (
        sa.select(
            c.artifact_id,
            c.kind,
            c.checksum,
            sa.func.octet_length(c.payload).label("size_bytes"),
        )
        .filter_by(**key, prebuilt=not a.experiment)
        .order_by(c.kind)
    )

    def existing(version: int) -> list[Artifact]:
        rows = conn.execute(query.where(c.version == version)).mappings()
        return [Artifact.model_validate(r) for r in rows]

    saved = existing(BUNDLE_VERSION)
    if saved:
        return saved
    if not build:
        # Read-only installations may still have the previous prebuilt bundle.
        return existing(2)

    from ..report_pdf import printable

    pairs = [project(conn, ctx) for ctx in contexts]
    runs = [run for run, _ in pairs]
    manifest = Manifest(runs=runs, comparison=differences(*runs) if b else None)
    artifacts = {
        "json": manifest.model_dump_json(indent=2).encode(),
        "csv": aggregate_csv(manifest, [data for _, data in pairs]),
        "pdf": printable(manifest),
    }
    for kind, content in artifacts.items():
        conn.execute(
            files.insert().values(
                **key,
                version=BUNDLE_VERSION,
                artifact_id=uuid4().hex,
                kind=kind,
                checksum=sha256(content).hexdigest(),
                payload=content,
            )
        )
    return existing(BUNDLE_VERSION)


def prebuild(conn: sa.Connection) -> None:
    presets = [published_context(conn, row) for row in conn.execute(_published())]
    for ctx in presets:
        bundle(conn, [ctx], build=True)
    for a, b in permutations(presets, 2):
        bundle(conn, [a, b], build=True)
