"""Attach evidence to older completed synthetic experiments after exact replay."""

import sqlalchemy as sa

from ..engine.parameters import DEMO_RELEASE
from ..engine.pipeline import run
from ..engine.quality import VERSION, assess, require_publishable
from ..engine.synthetic import experiment_inputs, history
from ..experiments.catalog import VERSION as DATASET_VERSION
from ..experiments.catalog import Configuration
from . import schema_v1 as t
from .connection import database
from .jobs_v1 import jobs
from .publish import synthetic_result_hash
from .quality import checks, store_checks


def replay_experiments() -> tuple[int, int]:
    r = t.runs.c
    complete = (
        sa.select(
            r.run_id, r.snapshot_month, r.result_hash, r.input_digest, jobs.c.parameters
        )
        .select_from(t.runs)
        .join(t.datasets)
        .join(
            jobs,
            sa.and_(
                jobs.c.run_id == r.run_id, jobs.c.snapshot_month == r.snapshot_month
            ),
        )
        .where(
            t.datasets.c.mode == "synthetic",
            t.datasets.c.release == DEMO_RELEASE.name,
            r.status == "complete",
            jobs.c.status == "completed",
            jobs.c.dataset_version == DATASET_VERSION,
            r.parameters["experiment"].astext == "true",
            ~sa.exists(
                sa.select(1)
                .select_from(checks)
                .where(
                    checks.c.run_id == r.run_id,
                    checks.c.snapshot_month == r.snapshot_month,
                    checks.c.rule_version == VERSION,
                )
            ),
        )
    )
    added = skipped = 0
    with database("writer").begin() as conn:
        for row in conn.execute(complete):
            try:
                params = Configuration.model_validate(row.parameters).parameters()
                origins, rows = experiment_inputs(params)
                ids = frozenset(r.loan_id for r in rows)
                result = run(
                    params,
                    origins,
                    rows,
                    lambda _, ids=ids, params=params: history(ids, params),
                    capture_synthetic=True,
                )
                if (
                    params.snapshot != row.snapshot_month
                    or result.frozen.snapshot.metadata.input_digest != row.input_digest
                    or synthetic_result_hash(result) != row.result_hash
                ):
                    skipped += 1
                    continue
                findings = assess(result, row.run_id)
                require_publishable(findings)
            except (TypeError, ValueError):
                skipped += 1
                continue
            store_checks(conn, findings, "replay")
            added += 1
    return added, skipped
