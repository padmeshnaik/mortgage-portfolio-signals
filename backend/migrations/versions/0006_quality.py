"""Append-only aggregate validation evidence, independent of canonical result hashes."""

from alembic import op

revision = "0006_quality"
down_revision = "0005_disclosures"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE quality_checks (
            run_id text NOT NULL, snapshot_month text NOT NULL,
            result_id text, failed_job text REFERENCES experiments(run_id),
            origin text NOT NULL CHECK(origin IN ('publication','replay','rejected')),
            rule_version text NOT NULL, name text NOT NULL, phase text NOT NULL,
            severity text NOT NULL CHECK(severity IN ('blocking','warning','info')),
            status text NOT NULL CHECK(status IN
                ('passed','failed','skipped','unavailable')),
            passed boolean, numerator bigint, denominator bigint, count bigint,
            explanation text NOT NULL, unit text NOT NULL,
            PRIMARY KEY(run_id, snapshot_month, rule_version, name),
            FOREIGN KEY(result_id, snapshot_month)
                REFERENCES runs(run_id,snapshot_month),
            CHECK (num_nonnulls(result_id, failed_job) = 1
                AND coalesce(result_id,failed_job) = run_id
                AND (origin = 'rejected') = (failed_job IS NOT NULL)),
            CHECK (passed IS NOT DISTINCT FROM CASE status
                WHEN 'passed' THEN true WHEN 'failed' THEN false END),
            CHECK (count >= 0 AND denominator >= 0)
        )
    """)
    op.execute("GRANT SELECT ON quality_checks TO risklens_app")
    op.execute("GRANT SELECT, INSERT ON quality_checks TO risklens_writer")
    op.execute("""
        CREATE FUNCTION check_quality_gate() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.status = 'complete' AND (
                SELECT count(*) FILTER (
                    WHERE severity='blocking' AND passed IS TRUE
                    AND name IN ('input_layout','release_version','input_hash',
                        'unique_loan_ids','counts','balances','ranking_inputs',
                        'balance_reconciliation','unique_top_k','duplicate_exits',
                        'malformed_months','outcome_reconciliation','denominator')
                ) <> 13 OR bool_or(severity='blocking' AND passed IS NOT TRUE)
                FROM quality_checks
                WHERE run_id=NEW.run_id AND snapshot_month=NEW.snapshot_month
                  AND result_id=NEW.run_id AND rule_version='1.0'
                  AND origin='publication'
            ) THEN RAISE EXCEPTION 'Incomplete or failed blocking quality checks';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("""
        CREATE TRIGGER quality_gate BEFORE UPDATE OF status ON runs
        FOR EACH ROW EXECUTE FUNCTION check_quality_gate()
    """)


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
