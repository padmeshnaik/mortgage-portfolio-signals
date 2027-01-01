-- Run as the migration owner. Never grant the reader access to base tables.
-- Views use the owner's permissions and expose only complete seed-42 runs.
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION public.protect_run(), public.protect_result(),
    public.guard_experiment(), public.check_quality_gate() FROM PUBLIC;

CREATE OR REPLACE VIEW risklens_demo.runs WITH (security_barrier=true) AS
SELECT r.* FROM public.runs r JOIN public.datasets d USING (dataset_id)
WHERE d.mode='synthetic' AND d.release='risklens-synthetic-v1'
  AND r.status='complete' AND r.snapshot_month IN ('200912','201012','201112')
  AND r.parameters->>'experiment' IS NULL
  AND r.parameters @> '{"vintage":2007,"seed":42,"horizon":12,"min_active":1,"k":10,"serious_bucket":3}';

CREATE OR REPLACE VIEW risklens_demo.datasets WITH (security_barrier=true) AS
SELECT d.* FROM public.datasets d
WHERE EXISTS (SELECT FROM risklens_demo.runs r WHERE r.dataset_id=d.dataset_id);

DO $views$
DECLARE relation text;
BEGIN
    FOREACH relation IN ARRAY ARRAY[
        'portfolio_metrics','rankings','portfolio_outcomes','comparisons',
        'run_availability','portfolio_disclosures','export_exclusions'
    ] LOOP
        EXECUTE format(
            'CREATE OR REPLACE VIEW risklens_demo.%I WITH (security_barrier=true) AS
             SELECT x.* FROM public.%I x JOIN risklens_demo.runs USING (run_id,snapshot_month)',
            relation, relation);
    END LOOP;
END
$views$;

CREATE OR REPLACE VIEW risklens_demo.quality_checks WITH (security_barrier=true) AS
SELECT q.* FROM public.quality_checks q JOIN risklens_demo.runs r USING (run_id,snapshot_month)
WHERE q.result_id = r.run_id AND q.failed_job IS NULL;

CREATE OR REPLACE VIEW risklens_demo.run_exports WITH (security_barrier=true) AS
SELECT e.* FROM public.run_exports e
JOIN risklens_demo.runs a USING (run_id,snapshot_month)
WHERE e.prebuilt AND (e.other_id IS NULL OR EXISTS (
    SELECT FROM risklens_demo.runs b
    WHERE b.run_id=e.other_id AND b.snapshot_month=e.other_month
));

GRANT SELECT ON risklens_demo.runs, risklens_demo.datasets,
    risklens_demo.portfolio_metrics, risklens_demo.rankings,
    risklens_demo.portfolio_outcomes, risklens_demo.comparisons,
    risklens_demo.run_availability, risklens_demo.portfolio_disclosures,
    risklens_demo.quality_checks, risklens_demo.export_exclusions,
    risklens_demo.run_exports TO risklens_public;
