"""Durable dispatch and scoped experiment lifecycle."""

from alembic import op

from risklens.storage.jobs_v1 import jobs

revision = "0003_experiments"
down_revision = "0002_validation_grants"


def upgrade() -> None:
    jobs.create(op.get_bind())
    op.execute("GRANT SELECT, INSERT ON experiments TO risklens_app")
    op.execute("""
        GRANT UPDATE(status, lease_until, failure, finished_at) ON experiments
        TO risklens_app
    """)
    op.execute("""
        GRANT SELECT, UPDATE(status, lease_until, progress, failure, attempts,
            next_delivery, deliveries, finished_at) ON experiments TO risklens_writer
    """)
    op.execute("""
        CREATE FUNCTION guard_experiment() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.status IN ('completed', 'failed', 'cancelled') THEN
                RAISE EXCEPTION 'Experiment already terminal';
            END IF;
            IF NEW.status = 'completed' AND NOT EXISTS (
                SELECT FROM runs WHERE run_id = NEW.run_id
                AND snapshot_month = NEW.snapshot_month AND status = 'complete'
            ) THEN RAISE EXCEPTION 'Missing finalized results'; END IF;
            RETURN NEW;
        END $$""")
    op.execute("""
        CREATE TRIGGER guard_experiment BEFORE UPDATE ON experiments
        FOR EACH ROW EXECUTE FUNCTION guard_experiment()
    """)


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
