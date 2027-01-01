"""Celery only carries run IDs. Database leases fence stale workers."""

import os

import sqlalchemy as sa
from celery import Celery

from ..engine.evaluation import evaluate
from ..engine.outcomes import measure
from ..engine.pipeline import Result, SyntheticSource
from ..engine.preprocessing import preprocess
from ..engine.quality import PublicationBlocked, inspect_source
from ..engine.ranking import rank
from ..engine.synthetic import experiment_inputs, history
from ..storage.connection import database
from ..storage.jobs_v1 import jobs
from ..storage.publish import publish_synthetic, source_revision
from ..storage.quality import store_checks
from .catalog import Configuration
from .lifecycle import PHASES, LostLease, advance, claim, owns, terminal

BROKER = os.environ.get("RISKLENS_BROKER_URL", "redis://redis:6379/0")
app = Celery("risklens", broker=BROKER)
app.conf.update(
    task_ignore_result=True,
    task_serializer="json",
    accept_content=["json"],
    worker_prefetch_multiplier=1,
    worker_concurrency=1,
    task_acks_late=True,
    task_reject_on_worker_lost=False,
    task_publish_retry=False,
    task_soft_time_limit=40,
    task_time_limit=50,
    worker_max_tasks_per_child=50,
    worker_max_memory_per_child=300000,
    broker_connection_retry_on_startup=True,
    broker_connection_max_retries=5,
    broker_transport_options={
        "visibility_timeout": 75,
        "socket_timeout": 2,
        "socket_connect_timeout": 2,
        "max_retries": 0,
    },
)


def compute(run_id: str, attempt: int, config: Configuration) -> Result:
    params = config.parameters()
    origins, rows = experiment_inputs(params)
    try:
        snapshot = preprocess(params, origins, rows)
    except (ValueError, TypeError):
        evidence = inspect_source(
            run_id, params, SyntheticSource(origins, tuple(rows), ()), None
        )
        raise PublicationBlocked(list(evidence.values())) from None
    advance(run_id, attempt, "cohort")
    frozen = rank(snapshot)
    advance(run_id, attempt, "ranking")
    # Keep each synthetic loan's random draws fixed across minimum-size filters.
    # measure() restricts this stream to the frozen cohort.
    observations = tuple(history(frozenset(r.loan_id for r in rows), params))
    source = SyntheticSource(origins, tuple(rows), observations)
    try:
        outcomes = measure(frozen, observations)
    except (ValueError, TypeError):
        evidence = inspect_source(run_id, params, source, frozen.starting_ids)
        raise PublicationBlocked(list(evidence.values())) from None
    advance(run_id, attempt, "outcomes")
    comparisons = evaluate(frozen, outcomes.portfolios)
    advance(run_id, attempt, "evaluation")
    return Result(frozen, outcomes, comparisons, source)


@app.task(name="risklens.execute", max_retries=0)
def execute(run_id: str) -> None:
    row = claim(run_id)
    if not row:
        return
    attempt = row.attempts
    try:
        config = Configuration.model_validate(row.parameters)
        result = compute(run_id, attempt, config)
        with database("writer").begin() as conn:
            # Cancellation and publication serialize on the same row.
            if not conn.scalar(
                sa.select(jobs.c.run_id).where(owns(run_id, attempt)).with_for_update()
            ):
                return
            publish_synthetic(
                conn,
                result,
                source_revision(),
                experiment_id=run_id,
                dataset_version=config.dataset_version,
            )
            updated = conn.scalar(
                jobs.update()
                .where(owns(run_id, attempt))
                .values(**terminal("completed"), progress=dict.fromkeys(PHASES, 100))
                .returning(jobs.c.run_id)
            )
            if not updated:
                raise LostLease
    except LostLease:
        return
    except Exception as exc:
        # Never put raw exceptions, connection strings or loan fields in status.
        with database("writer").begin() as conn:
            failed = conn.scalar(
                jobs.update()
                .where(owns(run_id, attempt))
                .values(**terminal("failed", "computation_failed"))
                .returning(jobs.c.run_id)
            )
            if failed and isinstance(exc, PublicationBlocked):
                store_checks(conn, exc.checks, "rejected")
        raise RuntimeError("Experiment computation failed") from None
