# Engineering decisions

These decisions explain how Mortgage Portfolio Signals keeps a portfolio review reproducible, separates information available at different dates and protects published results. See the [architecture diagrams](architecture.md) for component and data flows.

## Freeze the review before measuring loss

A review list must be reproducible from the snapshot alone. The [ranking function](../backend/src/risklens/engine/ranking.py) accepts a typed snapshot. It compares exact fractions or integer cents and uses portfolio ID to resolve ties. All four methods see the same eligible population. The pipeline requests follow-up only after it has frozen the scores, orders and selections.

The dashboard reveal fetches subsequent outcomes separately. Filtering the explorer or changing a preview budget leaves the saved rankings, population and denominator unchanged. A different eligibility rule requires a separate experiment.

## Preserve incomplete information

The [outcome rules](engine.md#information-available-for-evaluation) distinguish an exit's effective month, the reporting month and the date a signed amount became available. A final-month record proves presence for that month alone. An unknown amount stays null. Mixed portfolios retain unknown loan counts and starting balances. A portfolio with no known amounts blocks evaluation.

The synthetic release uses a one-month disclosure delay. December 2011 remains a retrospective example because the required January 2013 disclosure month falls beyond the December 2012 cutoff. New experiments and annual evaluations enforce the cutoff.

## Reconcile each snapshot independently

A state and origination vintage can recur across snapshots. Joining on portfolio ID alone can pair a ranking with the wrong year. PostgreSQL keys include the run and snapshot, with a portfolio key for metrics and outcomes and a method key for ranks. Each eligible portfolio contributes its signed loss once to the denominator, even if several methods select it.

Before publication, Python independently reconstructs the selected totals and percentages. PostgreSQL checks required evidence, timing and financial invariants during the completion transition. The transaction protects readers from partial results. Matching replays can add versioned evidence and reports without replacing the original financial results. See [financial lineage](architecture.md#financial-lineage).

## Make job recovery independent of the broker

PostgreSQL owns experiment status and deadlines. The dispatcher sends only run IDs through Redis. A worker claims an attempt with a lease and checks that attempt again before publication. Owner-scoped idempotency keys protect retries. Cancellation and completion serialize on the same job row. The API also expires overdue work if the dispatcher is unavailable.

A single batched query fetches the comparison summaries for the authorized history page. Together with expiry and listing, the [measured workload](testing.md#experiment-history-benchmark) uses three SQL executions for 1, 10 and 50 completed jobs.

## Separate protocol design from holdout evaluation

[Annual backtests](backtests.md) use a separate denominator for each December cohort. A saved freeze locks settings before the holdout is evaluated. The equal-weight summary and the pooled ratio use the same years with defined capture. Missing evidence and overlapping horizons are flagged. The retrospective design cannot establish prospective performance.

## Limit access to research artifacts

The [public configuration](deployment-modes.md#public) serves synthetic presets, verified timelines and prebuilt exports. Private access requires an authenticated session, an authorized role and ownership where applicable. The server checks both runs again when serving a comparison artifact. [Recovery](database.md#backup-and-recovery) excludes authentication session data.

The [offline verifier](offline-pilot.md) runs separately from the web application. It reads explicit inputs and writes aggregate findings. Its reports do not feed the dashboard, API or application database.

## Keep the interchange format independent of research sources

The stream loader and offline verifier accept the [Mortgage Portfolio Signals pipe format](offline-pilot.md#raw-declaration-and-synthetic-example). Both reject unexpected widths. The raw verifier also requires a matching layout declaration. This keeps source-specific extraction separate from the synthetic engine and prevents a wider file from being interpreted by accident. The saved reconciliation tables, portfolio equations and outcome rules are unchanged.

## Compatibility identifiers

Mortgage Portfolio Signals is the public name. Existing integrations still use the following technical identifiers.

- The Python distribution, imports and CLI use `risklens`. Keep the paths in the lockfile, Alembic configuration and commands such as `python -m risklens.cli`.
- `RISKLENS_*` settings, session and login cookie names, Celery task names, Redis keys and the request logger remain stable for authentication, in-flight work and monitoring.
- PostgreSQL databases and roles, historical migrations, Compose project and image names, storage paths and backup filenames keep their existing identifiers. Changing them could select a different database, volume or recovery target.
- `risklens-synthetic-v1` is a release ID used in reproducible results and machine-readable exports. The interface displays it as **Synthetic release v1**. The offline reader requires the existing `risklens-pipe-v1` layout declaration.
- New report bundles use storage version 3. The JSON manifest schema stays at version 2. Read-only lookup can still serve a version 2 bundle until a new one is prepared. Existing opaque IDs, bytes and checksums remain unchanged.

## Public hosting and isolation

The [hosted demo](public-hosting.md) uses a dedicated PostgreSQL 17 or 18 database. Only the local initializer receives credentials for schema changes or publication. A nonmember reader sees security-barrier views scoped to completed synthetic presets. Public readiness reads the published data. Frequent health probes avoid SQL so an idle database can sleep.

Python and SQL independently check the supported server major versions. For Neon, provision disabled SQL roles, rotate all three passwords through the control plane and then enable logins. This avoids sending active passwords through SQL on services that reject precomputed verifiers. The public rehearsal accepts either version and restores a checksummed archive into a second temporary database before browser tests. Local Compose remains pinned to PostgreSQL 17.

The dashboard batches frozen metrics and selected ranks by run and snapshot. Loading three snapshots takes three statements. Outcomes remain a separate request. Only public startup GETs have bounded wake-up retries. A failed write always requires a user decision. The production rehearsal checks the same compiled frontend against the restricted reader without touching either interactive workspace.
