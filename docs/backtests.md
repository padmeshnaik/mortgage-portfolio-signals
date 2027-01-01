# Historical backtests

Open **Backtests** at `/backtests`. The annual preview and the original 2007 pilot are read-only synthetic presets. Authenticated private analysts and admins also have **New protocol**. The [local setup](../README.md#run-locally) applies migrations on a new installation. For an existing installation, follow the [database runbook](database.md#backup-and-recovery).

## Reproduce a split

1. Choose **New protocol**. Use December 2004 through December 2012, with holdout starting in 2009. The default uses the preceding five completed origination years. December 2008 therefore includes 2003 through 2007. Alternatively, choose two inclusive fixed vintage endpoints. A snapshot is excluded if any requested vintage is still in progress or in the future.
2. Choose the minimum number of active loans per state-vintage, one review budget K, two methods for paired differences and a delinquency threshold. The inclusive numeric buckets for 60, 90 and 120 DPD are 2, 3 and 4. All four methods run on the same eligible cohort. A year below K is excluded. K equal to the population is flagged as trivial and remains eligible.
3. Choose **Save and run development**. Inspect annual outcomes, exclusions and frozen orders. Under **Protocol and calculation details**, check the settings hash, engine revision and timestamps. A changed configuration saves a separate protocol. Identical submissions by the same owner reopen the existing one.
4. Choose **Freeze protocol**, then **Evaluate holdout**. The first action records the freeze without evaluating held-out years. The second uses only the saved settings and rejects a changed release or engine. Reopening a completed run reads the stored results. Development and holdout have separate summaries.
5. Select a December or use **Inspect year** to see its vintage range, horizon, disclosure month, unknown balance, snapshot digest and ordered state-vintage IDs. Expand a method for its selection and the remaining ranks. Stability compares only consecutive included years within a period.

## Release and interpretation

New protocols freeze both the synthetic performance cutoff (`cutoff`) and the evaluation information cutoff (`information_cutoff`). Both are 201212 for this release. Each annual row records its own `horizon_end` and `required_through`. The engine filters reports and disclosures using the [evaluation policy](engine.md#information-available-for-evaluation). The annual evaluation excludes December 2011 even though a separate read-only dashboard preset exists. Historical protocols without a saved information cutoff show unverified timing. Existing results stay readable. A changed engine or timing policy requires a new protocol before evaluating a holdout.

The retrospective `synthetic-annual-v1` panel uses seed 42 and the `risklens-synthetic-v1` dictionary. It supports December snapshots from 2004 through 2012 and origination years 1999 through 2011. The December 2007 snapshot extract is intentionally absent. Synthetic outcome observations are supplied separately. The pilot uses the original synthetic 2007 cohort in December 2009, K 10, 90 DPD and at least one active loan. Its follow-up covers January through December 2010.

The [synthetic disclosure policy](experiments.md) requires the next 12 calendar months and one additional month through the December 2012 cutoff. December 2010 clears the buffer. December 2011 requires January 2013. December 2012 lacks complete performance. The cutoff and delay are server-controlled. See [research assumptions](pilot-spec.md#research-attribution) for the differences from published definitions. Revised inputs are possible and this exercise cannot establish prospective performance or statistical superiority. The freeze applies to this protocol only. It cannot prevent an analyst from examining similar years in a different protocol.

Each snapshot has one row per active loan. The generator uses the same exit and December presence rules across snapshots. A loan can return after a reporting gap and cannot return after termination. Screening uses the existing compatibility checks for each vintage, then freezes one combined ranking per method before reading subsequent outcomes. Reappearing portfolios retain their state-vintage IDs. The run ID and snapshot always distinguish their results. Missing outcomes remain unknown. Coverage measures starting principal with known outcomes divided by total starting principal. A portfolio with entirely unknown outcomes prevents evaluation of the year.

- Each year's denominator sums disclosed signed net losses once per eligible portfolio. Capture is selected signed loss divided by that year's total, expressed as a percentage. Nonpositive totals yield undefined capture. Signed gains and percentages outside 0–100 are retained.
- B minus A uses signed selected losses in cents. Selection overlap is the intersection of the two top K sets divided by K. Stability measures that same overlap for one method relative to the prior December.
- The common year list for each period requires defined capture for all four methods. The equal-weight mean averages those annual ratios. The pooled percentage uses the sum of selected signed cents divided by the sum of distinct annual denominators over exactly those years. Empty sets produce unavailable summaries. Annual January–December windows are disjoint. If windows overlap, the later row is flagged for possible repeated outcomes and excluded from both summaries.

## Storage and API

`GET /api/backtests/preset` serves the development preview. Use `?pilot=true` for the separate pilot. The following calls require a private [OIDC session](deployment-modes.md) and the owner's permission. Writes also require an analyst or admin role and CSRF token.

- `POST /api/backtests` saves the protocol with the development results. `GET /api/backtests` lists the owner's saved protocols. `GET /api/backtests/{run_id}` reads one.
- `POST /api/backtests/{run_id}/freeze` and `POST /api/backtests/{run_id}/holdout` accept no overrides. The latter requires a committed freeze. Both actions are idempotent.
- Migration `0007_backtests` adds three append-only tables. Each holdout references a freeze, which references its saved protocol. Transactions serialize submissions for one owner. The owner limit is 50 distinct protocols. Stored evidence includes only configuration, release information, hashes, dates, aggregate metrics and portfolio orders. No loan-level history is archived here.

Run `docker compose --profile test run --rm --build test` for the isolated suite. Run `npm.cmd test` from `frontend` for UI tests. Private save and holdout transitions are covered by isolated authenticated integration tests.
