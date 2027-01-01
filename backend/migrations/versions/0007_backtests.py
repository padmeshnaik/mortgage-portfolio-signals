"""Append-only local synthetic backtest archive."""

from alembic import op

revision = "0007_backtests"
down_revision = "0006_quality"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE backtest_protocols (
            run_id text PRIMARY KEY,
            owner_hash text NOT NULL,
            protocol_hash text NOT NULL,
            plan jsonb NOT NULL,
            policy jsonb NOT NULL,
            revision text NOT NULL,
            development jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            UNIQUE(owner_hash, protocol_hash)
        )
    """)
    op.execute("""
        CREATE TABLE backtest_freezes (
            run_id text PRIMARY KEY REFERENCES backtest_protocols,
            frozen_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("""
        CREATE TABLE backtest_holdouts (
            run_id text PRIMARY KEY REFERENCES backtest_freezes,
            holdout jsonb NOT NULL,
            evaluated_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("""
        GRANT SELECT, INSERT ON backtest_protocols, backtest_freezes,
            backtest_holdouts TO risklens_app
    """)


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
