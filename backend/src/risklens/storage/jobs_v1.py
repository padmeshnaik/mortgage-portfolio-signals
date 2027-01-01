"""Experiment lifecycle records double as a transactional dispatch outbox."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData()
timestamp = sa.DateTime(timezone=True)
jobs = sa.Table(
    "experiments",
    metadata,
    sa.Column("run_id", sa.Text, primary_key=True),
    sa.Column("owner_hash", sa.Text, nullable=False),
    sa.Column("idempotency_key", sa.Text, nullable=False),
    sa.Column("fingerprint", sa.Text, nullable=False),
    sa.Column("parameters", JSONB, nullable=False),
    sa.Column("dataset_version", sa.Text, nullable=False),
    sa.Column("snapshot_month", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("progress", JSONB, nullable=False),
    sa.Column("failure", sa.Text),
    sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
    sa.Column("deliveries", sa.Integer, nullable=False, server_default="0"),
    sa.Column("created_at", timestamp, nullable=False, server_default=sa.func.now()),
    sa.Column("expires_at", timestamp, nullable=False),
    sa.Column("next_delivery", timestamp, nullable=False, server_default=sa.func.now()),
    sa.Column("lease_until", timestamp),
    sa.Column("finished_at", timestamp),
    sa.UniqueConstraint("owner_hash", "idempotency_key"),
    sa.CheckConstraint(
        "status in ('queued','running','completed','cancelled','failed')"
    ),
    sa.CheckConstraint("(status = 'running') = (lease_until IS NOT NULL)"),
    sa.CheckConstraint("(status IN ('queued','running')) = (finished_at IS NULL)"),
    sa.Index("ix_experiment_owner", "owner_hash", "created_at"),
    sa.Index("ix_experiment_dispatch", "status", "next_delivery"),
    sa.Index("ix_experiment_expiry", "status", "expires_at"),
)
