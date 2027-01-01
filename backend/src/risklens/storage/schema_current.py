"""Current Alembic comparison target. Keep historical migration metadata frozen."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from . import jobs_v1, schema_v1
from .schema_v1 import key, required

metadata = sa.MetaData()
for base in (schema_v1.metadata, jobs_v1.metadata):
    for table in base.sorted_tables:
        table.to_metadata(metadata)

availability = sa.Table(
    "run_availability",
    metadata,
    *key(*schema_v1.KEY),
    required("policy", JSONB),
    schema_v1.parent("runs", schema_v1.KEY),
)


def availability_column() -> sa.ColumnElement:
    runs = schema_v1.runs
    return (
        sa.select(availability.c.policy)
        .where(*(availability.c[k] == runs.c[k] for k in schema_v1.KEY))
        .correlate(runs)
        .scalar_subquery()
        .label("availability")
    )


metrics = metadata.tables["portfolio_metrics"].c
ranks = metadata.tables["rankings"].c
sa.Index(
    "ix_portfolio_state",
    metrics.run_id,
    metrics.snapshot_month,
    sa.func.split_part(metrics.portfolio_id, "_", 1),
    metrics.portfolio_id,
)
sa.Index(
    "ix_portfolio_loans",
    metrics.run_id,
    metrics.snapshot_month,
    metrics.loans,
    metrics.portfolio_id,
)
sa.Index(
    "ix_frozen_score",
    ranks.run_id,
    ranks.snapshot_month,
    ranks.method,
    ranks.numerator,
    ranks.denominator,
)

sa.Table(
    "quality_checks",
    metadata,
    *key("run_id", "snapshot_month", "rule_version", "name"),
    sa.Column("result_id", sa.Text),
    sa.Column("failed_job", sa.Text, sa.ForeignKey("experiments.run_id")),
    *[
        required(n, sa.Text)
        for n in ("origin", "phase", "severity", "status", "explanation", "unit")
    ],
    sa.Column("passed", sa.Boolean),
    *[sa.Column(n, sa.BigInteger) for n in ("numerator", "denominator", "count")],
    sa.ForeignKeyConstraint(
        ["result_id", "snapshot_month"], ["runs.run_id", "runs.snapshot_month"]
    ),
)


def timestamp(name: str) -> sa.Column:
    return sa.Column(
        name,
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.clock_timestamp(),
    )


sa.Table(
    "backtest_protocols",
    metadata,
    *key("run_id"),
    required("owner_hash", sa.Text),
    required("protocol_hash", sa.Text),
    required("plan", JSONB),
    required("policy", JSONB),
    required("revision", sa.Text),
    required("development", JSONB),
    timestamp("created_at"),
    sa.UniqueConstraint("owner_hash", "protocol_hash"),
)
sa.Table(
    "backtest_freezes",
    metadata,
    sa.Column(
        "run_id", sa.Text, sa.ForeignKey("backtest_protocols.run_id"), primary_key=True
    ),
    timestamp("frozen_at"),
)
sa.Table(
    "backtest_holdouts",
    metadata,
    sa.Column(
        "run_id", sa.Text, sa.ForeignKey("backtest_freezes.run_id"), primary_key=True
    ),
    required("holdout", JSONB),
    timestamp("evaluated_at"),
)

sa.Table(
    "run_exports",
    metadata,
    *key("artifact_id"),
    required("version", sa.Integer),
    required("run_id", sa.Text),
    required("snapshot_month", sa.Text),
    sa.Column("other_id", sa.Text),
    sa.Column("other_month", sa.Text),
    required("kind", sa.Text),
    sa.Column(
        "prebuilt",
        sa.Boolean,
        nullable=False,
        server_default=sa.text("(current_user = 'risklens_writer')"),
    ),
    required("checksum", sa.Text),
    required("payload", sa.LargeBinary),
    timestamp("created_at"),
    schema_v1.parent("runs", schema_v1.KEY),
    sa.ForeignKeyConstraint(
        ["other_id", "other_month"],
        ["runs.run_id", "runs.snapshot_month"],
        match="FULL",
    ),
    sa.UniqueConstraint(
        "version",
        "run_id",
        "snapshot_month",
        "other_id",
        "other_month",
        "kind",
        postgresql_nulls_not_distinct=True,
    ),
)

sessions = sa.Table(
    "web_sessions",
    metadata,
    *key("digest"),
    required("kind", sa.Text),
    required("payload", JSONB),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("kind IN ('login','researcher')"),
    sa.Index("web_sessions_expiry", "expires_at"),
)
