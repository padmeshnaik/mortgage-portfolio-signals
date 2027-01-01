"""Server-side private login transactions and expiring browser sessions."""

from alembic import op

revision = "0009_private_sessions"
down_revision = "0008_run_exports"


def upgrade() -> None:
    op.execute("""
      CREATE TABLE web_sessions (
        digest text PRIMARY KEY,
        kind text NOT NULL CHECK (kind IN ('login','researcher')),
        payload jsonb NOT NULL,
        expires_at timestamptz NOT NULL
      )
    """)
    op.execute("CREATE INDEX web_sessions_expiry ON web_sessions(expires_at)")
    op.execute("GRANT SELECT,INSERT,DELETE ON web_sessions TO risklens_app")


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
