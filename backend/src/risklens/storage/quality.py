"""Persist only registry-defined aggregates, never source rows or exception text."""

from dataclasses import asdict

import sqlalchemy as sa

from ..engine.quality import VERSION, Check

checks = sa.table(
    "quality_checks",
    *(
        sa.column(field)
        for field in ("origin", "result_id", "failed_job", *Check.__dataclass_fields__)
    ),
)


def store_checks(conn: sa.Connection, rows: list[Check], origin: str) -> None:
    conn.execute(
        checks.insert(),
        [
            dict(
                **asdict(row),
                origin=origin,
                result_id=row.run_id if origin != "rejected" else None,
                failed_job=row.run_id if origin == "rejected" else None,
            )
            for row in rows
        ],
    )


def has_checks(conn: sa.Connection, run_id: str, snapshot_month: str) -> bool:
    return bool(
        conn.scalar(
            sa.select(sa.func.count())
            .select_from(checks)
            .filter_by(
                run_id=run_id, snapshot_month=snapshot_month, rule_version=VERSION
            )
        )
    )
