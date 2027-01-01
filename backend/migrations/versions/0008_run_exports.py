"""Immutable export bytes, separate from finalized research results."""

from alembic import op

revision = "0008_run_exports"
down_revision = "0007_backtests"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE run_exports (
            artifact_id text PRIMARY KEY,
            version integer NOT NULL,
            run_id text NOT NULL, snapshot_month text NOT NULL,
            other_id text, other_month text,
            kind text NOT NULL CHECK (kind IN ('csv','pdf','json')),
            prebuilt boolean NOT NULL DEFAULT (current_user = 'risklens_writer'),
            checksum text NOT NULL,
            payload bytea NOT NULL CHECK (octet_length(payload) BETWEEN 1 AND 5242880),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            FOREIGN KEY (run_id,snapshot_month) REFERENCES runs,
            FOREIGN KEY (other_id,other_month) REFERENCES runs MATCH FULL,
            CHECK (other_id IS DISTINCT FROM run_id),
            UNIQUE NULLS NOT DISTINCT
                (version,run_id,snapshot_month,other_id,other_month,kind)
        )
    """)
    op.execute("""
        GRANT SELECT, INSERT (artifact_id,version,run_id,snapshot_month,
            other_id,other_month,kind,checksum,payload)
        ON run_exports TO risklens_writer,risklens_app
    """)
    op.execute("GRANT SELECT ON portfolio_disclosures TO risklens_writer")
    op.execute("""
        CREATE VIEW export_exclusions WITH (security_barrier=true) AS
        SELECT v.run_id,v.snapshot_month,
               (v.details->>'excluded')::int AS excluded,
               v.details->'reasons' AS reasons
        FROM validation_results v JOIN runs r USING (run_id,snapshot_month)
        JOIN datasets d USING (dataset_id)
        WHERE d.mode='synthetic' AND r.status='complete' AND v.check_name='population'
    """)
    op.execute("GRANT SELECT ON export_exclusions TO risklens_writer,risklens_app")


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
