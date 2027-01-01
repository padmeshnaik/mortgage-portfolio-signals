"""Expose counts of qualifying synthetic exits without exposing loan records."""

from alembic import op

revision = "0005_disclosures"
down_revision = "0004_portfolio_views"


def upgrade() -> None:
    op.execute("""
        CREATE VIEW portfolio_disclosures WITH (security_barrier = true) AS
        SELECT l.run_id, l.snapshot_month, l.portfolio_id,
               count(*) AS classified,
               count(*) FILTER (WHERE l.exit_code IN ('02','03','09','15'))
                   AS qualifying_events,
               count(l.known_loss_cents)
                   FILTER (WHERE l.exit_code IN ('02','03','09','15'))
                   AS disclosed_events
        FROM loan_classifications l
        JOIN runs r USING (run_id, snapshot_month)
        JOIN datasets d USING (dataset_id)
        WHERE r.status = 'complete' AND d.mode = 'synthetic'
          AND d.allow_loan_storage
        GROUP BY l.run_id, l.snapshot_month, l.portfolio_id
    """)
    op.execute("GRANT SELECT ON portfolio_disclosures TO risklens_app")


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
