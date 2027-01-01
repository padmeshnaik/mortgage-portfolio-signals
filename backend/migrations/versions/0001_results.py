"""Create the versioned research store, publication guards and role grants."""

from alembic import op

from risklens.storage.schema_v1 import metadata

revision = "0001_results"
down_revision = None

CHILDREN = (
    "portfolio_metrics",
    "rankings",
    "portfolio_outcomes",
    "comparisons",
    "loan_classifications",
    "validation_results",
    "run_events",
    "artifacts",
)


def upgrade() -> None:
    metadata.create_all(op.get_bind(), checkfirst=False)
    op.execute("""
    CREATE FUNCTION protect_result() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
        rid text;
        snap text;
        permitted boolean;
    BEGIN
        IF TG_OP = 'UPDATE' AND
            (OLD.run_id, OLD.snapshot_month) <> (NEW.run_id, NEW.snapshot_month)
        THEN RAISE EXCEPTION 'Moving result rows is forbidden'; END IF;
        IF TG_OP = 'DELETE' THEN
            rid := OLD.run_id;
            snap := OLD.snapshot_month;
        ELSE
            rid := NEW.run_id;
            snap := NEW.snapshot_month;
        END IF;
        SELECT d.allow_loan_storage INTO permitted
        FROM runs r JOIN datasets d USING (dataset_id)
        WHERE r.run_id = rid AND r.snapshot_month = snap AND r.status = 'running'
        FOR UPDATE OF r;
        IF NOT FOUND THEN RAISE EXCEPTION 'Run is absent or finalized'; END IF;
        IF TG_TABLE_NAME = 'loan_classifications' AND NOT permitted THEN
            RAISE EXCEPTION 'Loan storage not authorized';
        END IF;
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END $$""")
    for table in CHILDREN:
        op.execute(f"""
        CREATE TRIGGER protect_result BEFORE INSERT OR UPDATE OR DELETE ON {table}
        FOR EACH ROW EXECUTE FUNCTION protect_result()
        """)
    op.execute("""
    CREATE FUNCTION protect_run() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
        n integer;
        k integer;
        rid text := NEW.run_id;
        snap text := NEW.snapshot_month;
    BEGIN
        IF TG_OP = 'INSERT' THEN
            IF NEW.status <> 'running' THEN
                RAISE EXCEPTION 'Must start running';
            END IF;
            RETURN NEW;
        END IF;
        IF OLD.status <> 'running' THEN RAISE EXCEPTION 'Run is finalized'; END IF;
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        IF (NEW.run_id,NEW.snapshot_month,NEW.dataset_id) <>
            (OLD.run_id,OLD.snapshot_month,OLD.dataset_id)
        THEN RAISE EXCEPTION 'Run identity is immutable'; END IF;
        IF NEW.status = 'complete' THEN
            k := (NEW.parameters->>'k')::integer;
            SELECT count(*) INTO n FROM portfolio_metrics
              WHERE run_id = rid AND snapshot_month = snap;
            IF k IS NULL OR k < 1 OR k > n OR
              (SELECT count(*) FROM rankings
                WHERE run_id = rid AND snapshot_month = snap
                AND rank <= n AND selected = (rank <= k)) <> 4*n OR
              (SELECT count(*) FROM portfolio_outcomes WHERE run_id = rid
                AND snapshot_month = snap AND net_loss_cents IS NOT NULL) <> n OR
              (SELECT count(*) FROM comparisons
                WHERE run_id = rid AND snapshot_month = snap) <> 4 OR
              (SELECT bool_and(passed) FROM validation_results WHERE run_id = rid
                AND snapshot_month = snap) IS NOT TRUE
            THEN RAISE EXCEPTION 'Incomplete or invalid results'; END IF;
        END IF;
        RETURN NEW;
    END $$""")
    op.execute("""
    CREATE TRIGGER protect_run BEFORE INSERT OR UPDATE OR DELETE ON runs
    FOR EACH ROW EXECUTE FUNCTION protect_run()
    """)
    op.execute("""
    GRANT SELECT ON datasets,runs,portfolio_metrics,rankings,portfolio_outcomes,
      comparisons TO risklens_app
    """)
    op.execute("GRANT SELECT,INSERT ON datasets,runs TO risklens_writer")
    op.execute(
        "GRANT UPDATE(status,finished_at,result_hash) ON runs TO risklens_writer"
    )
    for table in CHILDREN:
        op.execute(f"GRANT INSERT ON {table} TO risklens_writer")


def downgrade() -> None:
    raise RuntimeError("Forward-only migration. Restore into a new database.")
