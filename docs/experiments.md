# Bounded synthetic experiments

Public mode serves read-only synthetic presets. New experiments require [private mode](deployment-modes.md), an authenticated analyst or admin, the exact configured Origin and a session CSRF header. Anonymous submission is disabled.

## Client workflow

1. Sign in with the configured OIDC provider. Read `GET /api/auth/session` for the CSRF token and `GET /api/catalog` for supported configurations.
2. Submit the catalog default or a supported variant to `POST /api/experiments` with `X-CSRF-Token` and a unique `Idempotency-Key` of 1–100 letters, digits, underscores, dots, colons or hyphens. A 202 response includes the run ID, status URL and Location header.
3. Poll `GET /api/experiments/{run_id}` for cohort, ranking, outcomes, evaluation and publication progress. Each phase is pending (0) or done (100). Completed responses include four method summaries. `GET /api/experiments` lists the owner's latest 50 runs.
4. Submit `POST /api/experiments/{run_id}/cancel` with the CSRF token for an owned queued or running job. Repeating cancellation returns the cancelled state. Completion and cancellation serialize on the same row. Completion wins with HTTP 409 if publication committed first. A foreign run returns 404, and missing private sessions return 401.

An identical retry by the same owner returns the original ID. Changed parameters with the same key return 409. Unsupported settings return 422. A new key requests a new run. Experiment results stay out of shared preset lists.

List results sort newest first with ascending run ID for simultaneous submissions. The API expires overdue jobs for this owner, limits the page to 50 and batch-loads the four comparison rows and release metadata for completed jobs using both run ID and snapshot month. Listing skips individual portfolio outcomes. The client backs off to eight seconds, waits at least the server's `Retry-After` delay on a throttled read and allows two retries. Automatic polling pauses after 210 seconds. Refresh status to resume. A client timeout never declares a job successful or failed.

## Data contract

The [experiment screens](../frontend/README.md#experiments) use the catalog lists for dataset version, vintage, snapshot, horizon, minimum active loans, DPD and K. The catalog maps each unavailable snapshot to the last month needed for disclosure. Each job response includes the synthetic release and a nullable result hash. Only a completed job has a published hash.

`min_active` accepts 1, 45 or 50 loans per portfolio. All three choices support the largest budget for both eligible snapshots. The worker generates follow-up in the full snapshot's loan order. Filtering a portfolio out cannot change the synthetic events assigned to the remaining loans. A minimum of one preserves the original default and idempotency fingerprint.

`GET /api/demo/presets` exposes completed, seed-42 dashboard runs with full frozen portfolio orders and aggregate balance, loss and unknown coverage fields. It excludes session experiments and loan records. These original dashboard presets include December 2011. That preset can be explored locally even though new jobs must meet the additional disclosure buffer.

The fixed `synthetic-experiments-v1` panel uses seed 42 and vintage 2007. It has an independent synthetic snapshot generator with distinct delinquency buckets, so changing the threshold changes the loans contributing to affected balance. Existing dashboard fixtures are unchanged. The catalog offers K of 1, 5 or 10. DPD values of 60, 90 and 120 map to inclusive bucket thresholds 2, 3 and 4.

The synthetic release ends in 201212. New evaluations use 201212 as the information cutoff and require 12 complete following months plus one month for disclosure. The server revalidates both before queueing and at execution. All methods share the active loan IDs, exposure and outcome window. Missing follow-up stays unknown. An entirely unknown portfolio blocks scoring. The [timing rules](engine.md#information-available-for-evaluation) are synthetic assumptions. See [research attribution](pilot-spec.md#research-attribution) for the scope of these assumptions.

| Snapshot | Outcome end | Required through | New experiment or annual evaluation |
| --- | --- | --- | --- |
| 200912 | 201012 | 201101 | Eligible |
| 201012 | 201112 | 201201 | Eligible |
| 201112 | 201212 | 201301 | Ineligible. Read-only legacy preset only |

The December 2011 dashboard preset retains its original retrospective results. Its warning also appears in run views and version 2 exports. A local budget preview does not change eligibility. Earlier archived runs remain retrospective even where their windows fit the release. In API responses and JSON manifests, `availability.disclosure_eligible` describes window sufficiency. Only `mode=synthetic_as_of` indicates that the synthetic time filter ran. A historical information cutoff can be null.

## Portfolio reads

`GET /api/runs/{run_id}/portfolios` and its `/{portfolio_id}` detail route read only completed synthetic results. Private experiments require an authenticated owner. The public subset matches the dashboard. Both routes use the run and snapshot keys and private, non-cacheable responses. They return aggregate rows only.

Use `state`, `vintage`, `min_balance_cents`, `max_balance_cents`, `min_rate_pct`, `max_rate_pct`, `min_loans`, `method`, `selected_only` and `search` to filter. Search is a case-insensitive literal substring of portfolio ID. Sort by an allowed column with `sort` and `direction`. Pages start at one and `page_size` accepts 1–100. Rate inputs are percentages of loans. Returned rates and coverage are fractions. Coverage is one minus unknown starting balance divided by total starting balance.

The default `view=snapshot` and `view=ranks` allow ranking order, ID, N, D, B, U and snapshot rates. Only `view=outcomes` also permits `net_loss_cents`, `unknown_loans`, `unknown_balance_cents` and `coverage`. The API rejects incompatible sort requests with 422. The browser removes incompatible or malformed sorting, direction and page parameters before fetching and falls back to method rank. Switching tabs never changes membership, K or the signed loss denominator. This is a presentation safeguard. Authorized aggregate outcome fields are still part of the response.

Migration `0004_portfolio_views` adds indexes for jurisdiction, loan count and equal-score detection. The existing exposure, method rank and selected indexes remain in use. Filtering precedes pagination. Equal scores are checked against the full frozen cohort, and the denominator comes from the published comparison. No ranking or evaluation code runs on these reads.

## Run quality

Open **Run quality** from a comparison or an experiment. The page at `/runs/:runId/quality` reads `GET /api/runs/{run_id}/quality`. A published preset is public. Private experiments require an authenticated owner, including rejected experiments. The registry returns aggregate findings and fixed explanations. Only the separate authorized synthetic loan route can disclose contributing records.

The source panel shows the run's synthetic release, stored cutoff, layout version, dataset checksum, input digest and original engine source revision. The snapshot digest covers ordered inputs, including rows later excluded. A verified replay checks the original input and canonical result hashes before attaching versioned findings. The original results and hashes stay immutable. A run with no saved evidence shows unavailable checks.

### Reading the registry

Each entry records run, snapshot, rule name, rule version, phase, severity, status, nullable pass flag, count, numerator, denominator, unit and a fixed explanation. Executed means passed or failed. Skipped checks lack a prerequisite or do not apply, such as the K+1 comparison at full capacity. Unavailable checks lack evidence. Neither gets an invented zero. Inspection of a single invariant uses zero or one violations out of one test. For unknown principal the count is loans, while the numerator and denominator are integer cents in the API. Informational rules report measurements. Warnings preserve findings without changing the baseline.

The registry checks typed input layout and release, snapshot identity, unique IDs, joins, distinct exclusions and overlapping reasons, synthetic state and status dictionaries, score bounds, balance reconciliation, ranking inputs, exact ties, the unique top K and distinct-portfolio signed loss. Event checks cover malformed months, repeated effective exits, differing report months, defect dates with amounts, follow-up, undisclosed qualifying amounts and unknown exposure. Year-end observation is evidence for one month only. Continuous reporting requires all horizon months, so a loan with a known early payoff can lack continuous history.

Select a method and rank under **Trace a frozen rank** to see its stored score, formula, N, D, B and U. Public presets link to synthetic contributions. Analysts and admins can inspect their own verified synthetic histories. Viewers see aggregate evidence. The synthetic dictionary does not establish vendor release validity.

### Publication and reproduction

The publisher rejects a missing, failed or unevaluated blocking rule. PostgreSQL separately requires the versioned blocking checks before finalizing a run. Successful checks and results commit together. Rejected worker jobs retain safe aggregate evidence without publishing results. Failures before a check can run may have no evidence.

Version 2.0 independently selects portfolio outcomes by each frozen top K set. It compares count, signed loss, starting balance, unknown principal, unknown loans, exact capture, unknown share and coverage against each comparison. Coverage is 100 × (selected principal − unknown principal) / selected principal. Nonpositive universe loss requires null capture and the matching reason. PostgreSQL recomputes the stored totals and K from the inserted rows at finalization. Percentages are derived from those integers. The denominator counts each portfolio once per run and snapshot.

Use these PowerShell commands with the development stack for an upgrade. The replay command handles older completed synthetic experiments with no evidence for the active rule version. It skips unsupported configurations or hash mismatches.

```powershell
docker compose --env-file .env exec -T api alembic upgrade head
docker compose --env-file .env exec -T api python -m risklens.cli seed-demo --seed 42
docker compose --env-file .env exec -T api python -m risklens.cli quality-replay
docker compose --env-file .env restart worker
```

Choose **Run invalid example** or run the following command. The fixed synthetic fixture has D greater than N and an excluded row with multiple failures. The CLI prints aggregate findings and deliberately exits with code 1. The example uses the publication guard in memory and writes nothing. The isolated PostgreSQL tests also exercise rejection through the real publisher and the independent database guard.

```powershell
docker compose --env-file .env exec -T api python -m risklens.cli quality-example
```

## Reviewing budgets

Choose **Compare review budgets** after revealing dashboard outcomes or from a completed run. The page at `/runs/:runId/compare` uses `GET /api/runs/{run_id}/compare` with the same access checks as portfolio reads. Apply Alembic revision `0005_disclosures` with the existing migration command. The API role can read the synthetic aggregate view and still cannot select loan records.

The response includes the run context, universe disclosure counts, a shared capture availability reason and four method curves. Each curve has one point per eligible budget in rank order. Entry `context.k - 1` gives the run's frozen selection. The slider inspects other budgets locally. It leaves the saved ranks, selection and eligible population unchanged.

- Review capacity is K divided by the population. Selected balance and unknown principal are sums of starting balances. Unknown share divides the selected unknown principal by the selected balance.
- Signed capture is 100 times cumulative disclosed net loss divided by the total across unique eligible portfolios. Gains can reduce the curve or push capture outside 0–100%. When the total is zero or negative, all capture values are null and the graph shows cumulative signed dollars. With a positive denominator every full-population result is 100%.
- Disclosure completeness counts qualifying exits with a reported amount divided by all qualifying exits. Codes 02, 03, 09 and 15 qualify. Reported zeros and gains count as disclosed. With no qualifying events the percentage is null.

**Export aggregate CSV** downloads one row per method and budget. Monetary columns contain integer cents and percentages use percentage points. Blank percentages preserve nulls. The run-level denominator and disclosure fields repeat for context and should never be summed across rows.

## History and exports

Select two completed runs in **Experiments**. The URL keeps A as the current run and B as the comparison. Each uses its own frozen selections, dates and distinct signed loss denominator. Warnings identify changes in cohort inputs, eligibility, scoring definitions, method sets, implementation, dates, K and denominators. The shared count matches state-vintage portfolio IDs under the same method. The two overlap percentages divide that count by the respective K. Shared portfolios across dates can contain different loans.

**Clone settings** creates an editable configuration and submits with a new idempotency key. The original publication, timestamps, source revision, rankings and artifact bytes remain unchanged. The history list shows the owner's latest 50 runs. Downloads recheck ownership even after reauthentication.

- **Aggregate CSV** covers every feasible budget for each method. Filter `is_saved_budget` to 1 for the frozen configuration. The run column uses A and B in display order. Formula-like text is escaped, signed cents remain numeric and unavailable percentages stay blank.
- **Printable PDF** includes a signed dollar chart, selected exposures, capture and disclosure, frozen portfolio IDs in rank order, repeating table headers, page numbers and caveats. A two-run report opens with the changes and overlap. The report uses bundled Vera fonts with a CID fallback for Han characters. Font coverage depends on the PDF viewer for that fallback.
- **Run manifest** is versioned JSON containing the synthetic release and cutoff, dataset and input checksums, result hash, saved engine and source revision, publication timestamps, parameters, selected metrics, overlap, aggregate exclusions and caveats. Exclusion reasons can overlap. Individual loans and filesystem paths are excluded.

Downloads use the `mortgage-portfolio-signals-` filename prefix. New PDFs display Mortgage Portfolio Signals. Previous downloads retain their original content and checksums. The [bundle version](decisions.md#compatibility-identifiers) is separate from the JSON schema version.

Migration `0008_run_exports` adds immutable files in PostgreSQL. Rebuild the API image after updating its dependency lock, run `alembic upgrade head` and run `python -m risklens.cli seed-demo --seed 42` in the API container. Seeding prebuilds single presets and ordered pairs. Repeating it reuses existing exports. Only the seed writer creates public files. The local application prepares missing session exports on demand. Each requested run or ordered pair consumes storage once per report version. Include this table in database backups.

`GET /api/runs/{run_id}/history-comparison?compare={second_id}` returns differences and selection overlap. `GET /api/runs/{run_id}/exports` resolves existing exports. Private analysts and admins can POST to that URL to prepare their own reports. Each operation accepts the optional same comparison query and returns three opaque artifact IDs, sizes and SHA-256 digests. `GET /api/artifacts/{artifact_id}` rechecks access to every source run, verifies the checksum and returns a non-cacheable attachment. Public requests can resolve prebuilt synthetic exports only. A changed local slider value has no export. New report formats should increment the export version and retain older bytes.

## Inspecting disagreements

Choose **Inspect disagreements** on the comparison page. The URL `/runs/:runId/disagreements?a=count_rate&b=balance_rate` preserves both choices. The page reads all pages of the authorized, unfiltered portfolio list in portfolio ID order. It checks for unique portfolios, consecutive ranks and selection flags consistent with the frozen K. Changing methods uses the loaded aggregate rows.

Overlap is the number of shared picks divided by K. The page subtracts the signed loss of A from B and separately subtracts the A-only subtotal from the B-only subtotal. Shared losses cancel. A missing portfolio loss makes any subtotal containing it unknown. If missing values prevent either calculation, reconciliation remains unavailable. A known zero stays zero. Individual unknown outcomes remain reflected in coverage. Selected coverage divides the known starting principal by the total selected starting principal.

The cutoff uses published tie flags and ranks. Display rounding can make distinct scores look equal. Average loan size is B/N and affected average is U/D when D is positive. Displayed averages round half cents up. The two lists show historical differences in membership, with no assumption that changing a ranking rule changes loan performance.

## Synthetic loan histories

Open a published demo portfolio, choose a synthetic loan and select **View loan history**. The link opens `/runs/:runId/loans/:loanId`. Returning to the portfolio preserves the explorer filters.

- `GET /api/runs/{run_id}/portfolios/{portfolio_id}/loans` lists the preset's synthetic loan choices and outcome reasons for that portfolio.
- `GET /api/runs/{run_id}/loans/{loan_id}` reads one indexed history. Neither route accepts query parameters or file paths. The API returns 404 for unavailable records. In private mode the owner needs analyst or admin access to inspect their synthetic experiment.
- API setup builds a bounded in-memory index from the three deterministic seed-42 presets once per process. Each request checks the published synthetic run, snapshot, release, loan-storage permission and canonical result hash in PostgreSQL. A changed result fails closed. For owned experiments, a small in-memory cache holds only synthetic timelines verified against the published result hash by deterministic replay. All reads check authorization before cache access. No research files or offline verifier inputs are involved.

The supported release is `risklens-synthetic-v1`. Jurisdiction comes from the synthetic origination and vintage from the run. Five explicitly illustrative months before each snapshot demonstrate outstanding principal, status and special values RA and XX. These are independent per-run examples. Only the actual synthetic snapshot row contributes to N, D, B and U. No modification history, original balance or interest rate is mapped.

The sparse synthetic outcome stream supplies reporting months, exits, effective months and signed amounts. It has no later principal or status fields. The UI distinguishes a missing observation from an unavailable field and from months after an exit. Known payoff loss is zero, negative amounts are gains, and unknowns retain a reason. Code 09 is used for a fictional REO test only. The fixture does not establish compatibility with any historical release.

## Recovery and limits

- PostgreSQL holds the request, normalized fingerprint, dataset version, owner hash, progress, lease, status and finalized results. The dispatcher reserves queued rows before sending only their run IDs to Redis. Redis has no public port, result backend or persistence requirement.
- A queued job is eligible for up to five deliveries. Redelivery intervals are 10, 20, then 30 seconds, capped at 30. Broker publish errors leave the row recoverable. Duplicate messages cannot claim a running or terminal run.
- The worker has one process slot, prefetch one, a 512 MiB container limit and one CPU. Tasks have 40-second soft and 50-second hard limits. A 60-second lease fences stale workers. A lost worker permits one more execution attempt. Each progress write and final publication verifies ownership of the attempt.
- Redis has a 64 MiB no-eviction limit inside a 128 MiB container. An owner can have four active jobs. The stack accepts at most 16 active jobs and 60 new submissions per minute. Excess requests receive 429.
- The overall deadline is 180 seconds. The dispatcher and submission process expire overdue active rows. A private API watchdog also sweeps PostgreSQL every 15 seconds without Redis. Owner-scoped list, status and cancellation requests and worker claims enforce expiry even without the dispatcher. Expiry records `deadline_exceeded` while retaining owner, attempts and phase evidence. Recovery resumes after PostgreSQL becomes available. Terminal rows cannot transition again. Result publication and completion share one transaction. Cooperative cancellation stops further work at phase boundaries and blocks publication.
- `GET /api/health` checks process liveness. `GET /api/ready` checks the database and, in private mode, the dispatcher heartbeat and a Celery ping through Redis. Check `docker compose --env-file .env ps -a` if readiness fails. Rebuild or restart the dispatcher and worker after Python changes since only the development API reloads automatically.
