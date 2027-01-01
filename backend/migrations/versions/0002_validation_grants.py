"""Permit the writer's publication trigger to inspect aggregate results."""

from alembic import op

revision = "0002_validation_grants"
down_revision = "0001_results"


def upgrade() -> None:
    op.execute("""
        GRANT SELECT ON portfolio_metrics,rankings,portfolio_outcomes,
            comparisons,validation_results TO risklens_writer
    """)


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
