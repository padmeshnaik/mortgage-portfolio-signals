"""Write one complete synthetic panel atomically. No update-on-conflict paths."""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from ..engine.metadata import digest
from ..engine.pipeline import Result
from ..engine.quality import assess, require_publishable
from ..engine.synthetic import demo_runs
from . import schema_v1 as t
from .connection import database
from .quality import has_checks, store_checks
from .schema_current import availability


def source_revision() -> str:
    """Fingerprint the actual shipped engine sources, even in Git-free images."""
    root = Path(__file__).resolve().parents[1] / "engine"
    sources = sorted(root.glob("*.py"))
    if not sources:
        raise RuntimeError("Cannot identify research engine source revision")
    return "sha256:" + digest((p.name, p.read_text(encoding="utf8")) for p in sources)


def _payload(result: Result) -> dict[sa.Table, list[dict]]:
    frozen = result.frozen
    scores = {s.portfolio_id: s for s in frozen.scores}
    rankings = []
    for method in frozen.rankings:
        for rank, portfolio in enumerate(method.ordered, 1):
            value = getattr(scores[portfolio], method.method)
            rankings.append(
                dict(
                    portfolio_id=portfolio,
                    method=method.method,
                    rank=rank,
                    selected=portfolio in method.selected,
                    cutoff_tie=method.cutoff_tie,
                    numerator=value.numerator,
                    denominator=value.denominator,
                )
            )
    snapshot = frozen.snapshot
    return {
        t.metrics: [
            dict(
                portfolio_id=s.portfolio_id,
                loans=s.n,
                behind_loans=s.d,
                balance_cents=s.b,
                behind_balance_cents=s.u,
            )
            for s in scores.values()
        ],
        t.rankings: rankings,
        t.outcomes: [
            dict(
                portfolio_id=p.portfolio_id,
                net_loss_cents=p.disclosed_net_loss_cents,
                unknown_loans=p.unknown_loans,
                unknown_balance_cents=p.unknown_balance_cents,
            )
            for p in result.outcomes.portfolios
        ],
        t.comparisons: [
            {
                c.name: getattr(row, c.name)
                for c in t.comparisons.c
                if c.name not in t.KEY
            }
            for row in result.comparisons
        ],
        t.loans: [
            dict(
                loan_id=row.loan.loan_id,
                portfolio_id=row.loan.portfolio_id,
                balance_cents=row.loan.balance_cents,
                status=row.status,
                reason=row.reason,
                known_loss_cents=row.known_loss_cents,
                seen_at_end=row.seen_at_end,
                exit_code=row.exit_code,
                effective_month=row.effective_month,
            )
            for row in result.outcomes.loans
        ],
        t.validations: [
            dict(
                check_name="population",
                passed=sum(s.n for s in scores.values())
                == len(result.outcomes.loans)
                == len(frozen.starting_ids),
                details={
                    "excluded": snapshot.excluded,
                    "reasons": dict(snapshot.exclusion_counts),
                    "flags": dict(snapshot.flagged),
                    "overlap": [[list(k), v] for k, v in snapshot.overlapping.items()],
                },
            ),
            dict(
                check_name="coverage",
                passed=all(
                    p.disclosed_net_loss_cents is not None
                    for p in result.outcomes.portfolios
                ),
                details={
                    "event_flags": len(result.outcomes.audit),
                    "unknown_loans": sum(
                        p.unknown_loans for p in result.outcomes.portfolios
                    ),
                },
            ),
        ],
    }


def _result_hash(payload: dict[sa.Table, list[dict]]) -> tuple[str, int]:
    raw = json.dumps(
        {table.name: rows for table, rows in payload.items()},
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    return hashlib.sha256(raw).hexdigest(), len(raw)


def synthetic_result_hash(result: Result) -> str:
    return _result_hash(_payload(result))[0]


def publish_synthetic(
    conn: sa.Connection,
    result: Result,
    revision: str,
    *,
    experiment_id: str | None = None,
    dataset_version: str | None = None,
) -> bool:
    meta = result.frozen.snapshot.metadata
    params = meta.params
    if params.release.name != "risklens-synthetic-v1":
        raise ValueError("Synthetic publisher requires the demo release")
    key = dict(run_id=experiment_id or meta.run_id, snapshot_month=params.snapshot)
    checks = assess(result, key["run_id"])
    require_publishable(checks)
    config = asdict(params)
    if experiment_id:
        config["experiment"] = True
        config["dataset_version"] = dataset_version
    config["release"]["buckets"] = sorted(params.release.buckets)
    config["release"]["jurisdictions"] = sorted(params.release.jurisdictions)
    payload = _payload(result)
    result_hash, size_bytes = _result_hash(payload)
    checksum = digest([meta.input_digest, payload[t.loans]])
    dataset = dict(
        mode="synthetic",
        release=params.release.name,
        cutoff_month=result.outcomes.availability.performance_cutoff,
        checksum=checksum,
        allow_loan_storage=True,
        schema={
            "version": 1,
            "money": "integer_cents",
            "dates": "YYYYMM",
            "loan_id": "synthetic_string",
            "portfolio": "jurisdiction_vintage",
        },
    )
    dataset_id = digest([dataset])
    previous = conn.execute(sa.select(t.runs).filter_by(**key)).one_or_none()
    if previous is None:
        conn.execute(
            insert(t.datasets)
            .values(dataset_id=dataset_id, **dataset)
            .on_conflict_do_nothing()
        )
        created = conn.scalar(
            insert(t.runs)
            .values(
                **key,
                dataset_id=dataset_id,
                parameters=config,
                engine_version=meta.engine_version,
                source_revision=revision,
                input_digest=meta.input_digest,
                status="running",
            )
            .on_conflict_do_nothing()
            .returning(t.runs.c.run_id)
        )
        if created is None:
            previous = conn.execute(sa.select(t.runs).filter_by(**key)).one()
    if previous is not None:
        # Pre-0010 datasets used horizon end in the dataset identity. Only
        # accept an exact match of the old digest and canonical result.
        old_id = digest([dataset | {"cutoff_month": params.window[1]}])
        if (
            previous.status != "complete"
            or previous.result_hash != result_hash
            or previous.input_digest != meta.input_digest
            or previous.dataset_id not in (dataset_id, old_id)
        ):
            raise ValueError(
                "Run identity already exists with different results or status"
            )
        if not has_checks(conn, **key):
            store_checks(conn, checks, "replay")
        return False

    conn.execute(
        availability.insert().values(**key, policy=asdict(result.outcomes.availability))
    )
    store_checks(conn, checks, "publication")
    conn.execute(
        t.events.insert().values(
            **key,
            sequence=1,
            event="frozen",
            details={"input_digest": meta.input_digest},
        )
    )
    for table, rows in payload.items():
        conn.execute(table.insert(), [key | row for row in rows])
    conn.execute(
        t.artifacts.insert().values(
            **key,
            artifact_id="result",
            kind="canonical-json",
            uri="urn:sha256:" + result_hash,
            checksum=result_hash,
            size_bytes=size_bytes,
        )
    )
    conn.execute(
        t.events.insert().values(
            **key, sequence=2, event="published", details={"result_hash": result_hash}
        )
    )
    conn.execute(
        t.runs.update()
        .filter_by(**key)
        .values(
            status="complete",
            result_hash=result_hash,
            finished_at=sa.func.clock_timestamp(),
        )
    )
    return True


def seed_demo(seed: int = 42) -> int:
    revision = source_revision()
    panel = tuple(demo_runs(seed))
    with database("writer").begin() as conn:
        added = sum(publish_synthetic(conn, result, revision) for result in panel)
        if seed == 42:
            from .exports import prebuild

            prebuild(conn)
        return added
