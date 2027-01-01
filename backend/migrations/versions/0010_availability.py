"""Append release timing and enforce independent financial reconciliation."""

from alembic import op

revision = "0010_availability"
down_revision = "0009_private_sessions"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE run_availability (
            run_id text NOT NULL, snapshot_month text NOT NULL,
            policy jsonb NOT NULL,
            PRIMARY KEY (run_id, snapshot_month),
            FOREIGN KEY (run_id, snapshot_month) REFERENCES runs
        )
    """)
    # Old cutoff_month meant horizon end. Preserve both the original dataset
    # identity and the original results. Old runs never enforced an as-of filter.
    op.execute("""
        WITH archived AS (
          SELECT r.run_id, r.snapshot_month,
              to_date(r.snapshot_month,'YYYYMM')
                + make_interval(months => (r.parameters->>'horizon')::int) AS horizon
          FROM runs r JOIN datasets d USING (dataset_id)
          WHERE r.status='complete' AND d.mode='synthetic'
            AND d.release='risklens-synthetic-v1'
        )
        INSERT INTO run_availability
        SELECT run_id, snapshot_month, jsonb_build_object(
            'mode','retrospective_compatibility',
            'performance_cutoff','201212',
            'information_cutoff',NULL,
            'outcome_end',to_char(horizon,'YYYYMM'),
            'required_through',to_char(horizon + interval '1 month','YYYYMM'),
            'disclosure_eligible',horizon + interval '1 month' <= date '2012-12-01',
            'legacy_exception',snapshot_month='201112'
        ) FROM archived
    """)
    op.execute("GRANT SELECT ON run_availability TO risklens_app")
    op.execute("GRANT SELECT, INSERT ON run_availability TO risklens_writer")
    op.execute("""
        CREATE TRIGGER protect_result BEFORE INSERT OR UPDATE OR DELETE
        ON run_availability FOR EACH ROW EXECUTE FUNCTION protect_result()
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION check_quality_gate()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.status <> 'complete' THEN RETURN NEW; END IF;
          IF (
            SELECT count(*) FILTER (
              WHERE severity='blocking' AND passed IS TRUE AND name IN (
                'input_layout','release_version','input_hash','unique_loan_ids',
                'counts','balances','ranking_inputs','balance_reconciliation',
                'unique_top_k','duplicate_exits','malformed_months',
                'outcome_reconciliation','denominator','selected_financials',
                'availability','inconsistent_exit_evidence'
              )
            ) <> 16 OR bool_or(severity='blocking' AND passed IS NOT TRUE)
            FROM quality_checks WHERE result_id=NEW.run_id AND run_id=NEW.run_id
              AND snapshot_month=NEW.snapshot_month AND rule_version='2.0'
              AND origin='publication'
          ) OR NOT EXISTS (
            SELECT 1 FROM run_availability a JOIN datasets d
              ON d.dataset_id=NEW.dataset_id
            CROSS JOIN LATERAL (
              SELECT to_date(NEW.snapshot_month,'YYYYMM') +
                make_interval(months => (NEW.parameters->>'horizon')::int) AS horizon
            ) h
            WHERE a.run_id=NEW.run_id AND a.snapshot_month=NEW.snapshot_month
              AND d.mode='synthetic' AND d.release='risklens-synthetic-v1'
              AND d.cutoff_month='201212'
              AND a.policy->>'performance_cutoff'=d.cutoff_month
              AND a.policy->>'outcome_end'=to_char(h.horizon,'YYYYMM')
              AND a.policy->>'required_through' =
                to_char(h.horizon + interval '1 month','YYYYMM')
              AND (
                (h.horizon + interval '1 month' <= date '2012-12-01'
                 AND a.policy->>'information_cutoff'=d.cutoff_month
                 AND a.policy @> '{"mode": "synthetic_as_of",
                   "legacy_exception": false, "disclosure_eligible": true}')
                OR
                (NEW.snapshot_month='201112' AND h.horizon=date '2012-12-01'
                 AND NOT (NEW.parameters ? 'experiment')
                 AND a.policy @> '{"mode": "retrospective_compatibility",
                   "information_cutoff": null, "legacy_exception": true,
                   "disclosure_eligible": false}')
              )
          ) THEN RAISE EXCEPTION 'Incomplete or failed blocking quality checks';
          END IF;
          -- Compute the denominator before expanding the universe by method.
          IF (
            WITH universe AS (
              SELECT sum(net_loss_cents) AS total FROM portfolio_outcomes
              WHERE run_id=NEW.run_id AND snapshot_month=NEW.snapshot_month
            ), selected AS (
              SELECT r.method, count(*) AS n, sum(o.net_loss_cents) AS net,
                     sum(m.balance_cents) AS balance, sum(o.unknown_loans) AS missing,
                     sum(o.unknown_balance_cents) AS exposure
              FROM rankings r JOIN portfolio_metrics m
                USING (run_id,snapshot_month,portfolio_id)
                JOIN portfolio_outcomes o USING (run_id,snapshot_month,portfolio_id)
              WHERE r.run_id=NEW.run_id AND r.snapshot_month=NEW.snapshot_month
                AND r.selected
              GROUP BY r.method
            )
            SELECT count(*) FROM comparisons c JOIN selected s USING (method)
              CROSS JOIN universe u
            WHERE c.run_id=NEW.run_id AND c.snapshot_month=NEW.snapshot_month
              AND s.n=(NEW.parameters->>'k')::integer
              AND c.selected_net_loss_cents=s.net AND c.total_net_loss_cents=u.total
              AND c.selected_balance_cents=s.balance
              AND c.selected_unknown_loans=s.missing
              AND c.selected_unknown_balance_cents=s.exposure
          ) <> 4 THEN RAISE EXCEPTION 'Stored financial results do not reconcile';
          END IF;
          RETURN NEW;
        END $$
    """)


def downgrade() -> None:
    raise RuntimeError("Use a reviewed forward migration")
