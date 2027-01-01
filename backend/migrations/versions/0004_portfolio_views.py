"""Indexes for scoped portfolio filters and frozen score ties."""

from alembic import op

revision = "0004_portfolio_views"
down_revision = "0003_experiments"


def upgrade() -> None:
    op.execute("""
        CREATE INDEX ix_portfolio_state ON portfolio_metrics
        (run_id, snapshot_month, split_part(portfolio_id, '_', 1), portfolio_id)
    """)
    op.create_index(
        "ix_portfolio_loans",
        "portfolio_metrics",
        ["run_id", "snapshot_month", "loans", "portfolio_id"],
    )
    op.create_index(
        "ix_frozen_score",
        "rankings",
        ["run_id", "snapshot_month", "method", "numerator", "denominator"],
    )


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
