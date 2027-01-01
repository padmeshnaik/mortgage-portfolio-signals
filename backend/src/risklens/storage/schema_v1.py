"""Frozen PostgreSQL baseline for revision 0001. Extend via new migrations."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData()
KEY = ("run_id", "snapshot_month")
PORTFOLIO = (*KEY, "portfolio_id")


def required(name: str, kind: type[sa.types.TypeEngine]) -> sa.Column:
    return sa.Column(name, kind, nullable=False)


def key(*names: str) -> list[sa.Column]:
    return [sa.Column(name, sa.Text, primary_key=True) for name in names]


def parent(name: str, columns: tuple[str, ...]) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(columns, [f"{name}.{field}" for field in columns])


def method_check() -> sa.CheckConstraint:
    return sa.CheckConstraint(
        "method IN ('count_rate', 'balance_rate', 'behind_balance', 'total_balance')"
    )


datasets = sa.Table(
    "datasets",
    metadata,
    *key("dataset_id"),
    required("mode", sa.Text),
    required("release", sa.Text),
    required("cutoff_month", sa.Text),
    required("checksum", sa.Text),
    required("schema", JSONB),
    required("allow_loan_storage", sa.Boolean),
    sa.CheckConstraint("mode IN ('synthetic', 'private')"),
    sa.CheckConstraint("cutoff_month ~ '^[0-9]{4}(0[1-9]|1[0-2])$'"),
)

runs = sa.Table(
    "runs",
    metadata,
    *key(*KEY),
    sa.Column(
        "dataset_id", sa.Text, sa.ForeignKey("datasets.dataset_id"), nullable=False
    ),
    required("parameters", JSONB),
    required("source_revision", sa.Text),
    required("input_digest", sa.Text),
    required("engine_version", sa.Text),
    required("status", sa.Text),
    sa.Column("result_hash", sa.Text),
    sa.Column(
        "started_at",
        sa.DateTime(timezone=True),
        server_default=sa.func.clock_timestamp(),
        nullable=False,
    ),
    sa.Column("finished_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint("snapshot_month ~ '^[0-9]{4}(0[1-9]|1[0-2])$'"),
    sa.CheckConstraint("status IN ('running','complete','failed')"),
    sa.CheckConstraint("(status = 'running') = (finished_at IS NULL)"),
    sa.CheckConstraint("status <> 'complete' OR result_hash IS NOT NULL"),
    sa.Index("ix_runs_published", "status", "snapshot_month", "dataset_id"),
)

metrics = sa.Table(
    "portfolio_metrics",
    metadata,
    *key(*PORTFOLIO),
    parent("runs", KEY),
    required("loans", sa.Integer),
    required("behind_loans", sa.Integer),
    required("balance_cents", sa.BigInteger),
    required("behind_balance_cents", sa.BigInteger),
    sa.CheckConstraint("loans > 0 AND behind_loans BETWEEN 0 AND loans"),
    sa.CheckConstraint(
        "balance_cents > 0 AND behind_balance_cents BETWEEN 0 AND balance_cents"
    ),
    sa.Index("ix_metrics_exposure", *KEY, "balance_cents"),
)

rankings = sa.Table(
    "rankings",
    metadata,
    *key(*PORTFOLIO, "method"),
    parent("portfolio_metrics", PORTFOLIO),
    required("rank", sa.Integer),
    required("selected", sa.Boolean),
    required("numerator", sa.BigInteger),
    required("denominator", sa.BigInteger),
    sa.Column("cutoff_tie", sa.Boolean),
    method_check(),
    sa.CheckConstraint("rank > 0 AND numerator >= 0 AND denominator > 0"),
    sa.UniqueConstraint(*KEY, "method", "rank", name="uq_method_rank"),
    sa.Index(
        "ix_rankings_top", *KEY, "method", "rank", postgresql_where=sa.text("selected")
    ),
)

outcomes = sa.Table(
    "portfolio_outcomes",
    metadata,
    *key(*PORTFOLIO),
    parent("portfolio_metrics", PORTFOLIO),
    sa.Column("net_loss_cents", sa.BigInteger),
    required("unknown_loans", sa.Integer),
    required("unknown_balance_cents", sa.BigInteger),
    sa.CheckConstraint("unknown_loans >= 0 AND unknown_balance_cents >= 0"),
)

comparisons = sa.Table(
    "comparisons",
    metadata,
    *key(*KEY, "method"),
    parent("runs", KEY),
    method_check(),
    required("total_net_loss_cents", sa.BigInteger),
    required("selected_net_loss_cents", sa.BigInteger),
    required("selected_unknown_loans", sa.Integer),
    required("selected_unknown_balance_cents", sa.BigInteger),
    required("selected_balance_cents", sa.BigInteger),
    sa.CheckConstraint(
        "selected_balance_cents > 0 AND selected_unknown_loans >= 0 "
        "AND selected_unknown_balance_cents BETWEEN 0 AND selected_balance_cents"
    ),
)

loans = sa.Table(
    "loan_classifications",
    metadata,
    *key(*KEY, "loan_id"),
    required("portfolio_id", sa.Text),
    parent("portfolio_metrics", PORTFOLIO),
    required("status", sa.Text),
    required("reason", sa.Text),
    required("balance_cents", sa.BigInteger),
    sa.Column("known_loss_cents", sa.BigInteger),
    required("seen_at_end", sa.Boolean),
    sa.Column("exit_code", sa.Text),
    sa.Column("effective_month", sa.Text),
    sa.CheckConstraint("balance_cents >= 0"),
    sa.CheckConstraint(
        "(status IN ('qualifying_missing_loss','other_exit_or_incomplete_followup')) "
        "= (known_loss_cents IS NULL)"
    ),
    sa.Index("ix_loan_filter", *PORTFOLIO, "reason", "loan_id"),
)

validations = sa.Table(
    "validation_results",
    metadata,
    *key(*KEY, "check_name"),
    parent("runs", KEY),
    required("passed", sa.Boolean),
    required("details", JSONB),
)

events = sa.Table(
    "run_events",
    metadata,
    *key(*KEY),
    sa.Column("sequence", sa.Integer, primary_key=True),
    parent("runs", KEY),
    required("event", sa.Text),
    required("details", JSONB),
    sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        server_default=sa.func.clock_timestamp(),
        nullable=False,
    ),
)

artifacts = sa.Table(
    "artifacts",
    metadata,
    *key(*KEY, "artifact_id"),
    parent("runs", KEY),
    required("kind", sa.Text),
    required("uri", sa.Text),
    required("checksum", sa.Text),
    required("size_bytes", sa.BigInteger),
    sa.CheckConstraint("size_bytes >= 0"),
)
