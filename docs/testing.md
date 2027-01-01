# Synthetic checks and local measurements

## First run

Use a Linux Docker engine with Compose v2.29 or newer, Node.js 26 and npm. Run from the repository root. No host Python, configured application, identity provider or research files are needed. Leave loopback ports 5173, 18080 and 18081 free. A development API on 8000 can stay running.

On a fresh checkout, install the locked frontend packages and the Chromium build matched to Playwright.

```cmd
cd frontend
npm ci --no-audit --no-fund
node_modules\.bin\playwright.cmd install chromium
cd ..
node scripts\check.mjs
```

If Windows already has Edge, omit the Chromium install and set `set PLAYWRIGHT_CHANNEL=msedge` in CMD before the check. PowerShell users can run the same suite with Edge using

```powershell
$env:PLAYWRIGHT_CHANNEL = 'msedge'
.\scripts\check-local.ps1
$LASTEXITCODE
```

When script execution is restricted, use the CMD entry point above. Both use the same Node runner. The runner preserves installed frontend packages and uses `npm ci` if Playwright is absent. Run `npm ci` explicitly after a lockfile change. CI installs from scratch. The existing locked Playwright dependency supplies the test runner through `playwright/test`.

| Command from repository root | Scope |
| --- | --- |
| `node scripts/check.mjs backend` | Locked development image, disposable services, migrations, schema drift, seed, Ruff, CLI and pytest |
| `node scripts/check.mjs history` | Disposable synthetic history measurements and PostgreSQL recovery drill |
| `npm --prefix frontend run test:ci` | Vitest and React Testing Library in non-watch mode |
| `npm --prefix frontend run test:e2e` | Fresh services, real worker smoke test and both Playwright projects |
| `node scripts/check.mjs` | All of the above, ESLint and a production frontend build |
| `node scripts/check.mjs benchmark` | Opt-in local measurement only |

PowerShell accepts `all`, `backend`, `browser` and `benchmark` through `-Mode`. Use Node directly for `history`. The Node runner exits with 0 on success, 2 on invalid arguments, 10 on tooling or image failure, 20 on database or seed failure, 30 on Python or recovery checks, 40 on frontend checks, 50 on live services or worker smoke, 60 on browser tests, 70 on cleanup alone and 80 on benchmark failure. A cleanup failure alongside another error retains the first code.

## GitHub Actions verification

Opening a pull request or pushing another commit to its branch triggers [Synthetic checks](../.github/workflows/ci.yml). A push to a branch without an open pull request does not trigger this workflow.

1. Open the pull request's **Commits** tab and copy the latest commit SHA. In **Checks**, select that commit and open the **tests** job under **Synthetic checks**. Confirm the run is for the same pull request and head SHA. An earlier run can still be green after a new push.
2. Expand the `actions/checkout` step in the job log. Record the checked-out commit SHA near the end of that step. The workflow tests GitHub's temporary merge of the branch into the base branch, so this SHA can differ from the head SHA. Keep the run URL and both SHAs together.
3. Review each step on Ubuntu 24.04. Check the pytest summaries for the backend, history regression and worker smoke test, then the Vitest and Playwright totals. Check lint, formatting, migrations, schema drift, recovery and the production build separately. If a step fails, inspect the first error and note any skipped steps.

## Isolation and coverage

The local release baseline passed **258 tests**. It covers backend unit and integration tests, the experiment history query regression, a real Celery worker, Vitest and Playwright across desktop and narrow viewports. Use the logs for the specific pull request to report hosted results. Count the Playwright project results once each and keep the recovery drill and build checks separate from the test total.

### Experiment history benchmark

The [history regression](../backend/tests/history_cost.py) exercises the handler used by the experiment list. With 50 completed jobs, batching removed 148 of 151 executions (98.0%). The measured median fell by 79.644 ms from 90.903 ms (87.6%). These numbers describe a local, single-owner workload. They do not estimate concurrent capacity or end-to-end latency. The [handler](../backend/src/risklens/experiments/api.py) expires overdue jobs, loads the owner's page and fetches completed results in one batch keyed by run and snapshot. The current checkout reproduces the optimized workload. The table preserves the earlier measurement, since the baseline handler has been replaced.

Run `node scripts\check.mjs history` from CMD for an isolated history measurement and restore. The full runner also performs both checks. The workload creates one owner, seed 42, alternating eligible snapshots, cycling DPD and review budgets, and equal creation timestamps. Each job executes the real calculation and publication code. The test verifies the 50-row limit, run ID ordering on ties, ownership and agreement with stored summaries.

The table records local Windows and Linux Docker measurements using PostgreSQL 17. Each size has one warmup and seven timed in-process list-handler calls. SQLAlchemy's `before_cursor_execute` counts statements. Median elapsed time includes database access and Python response construction. It excludes job setup, session authentication, HTTP and JSON serialization.

| Completed jobs | Original SQL | Batched SQL | Original median ms | Batched median ms |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 4 | 3 | 3.674 | 3.142 |
| 10 | 31 | 3 | 21.376 | 4.302 |
| 50 | 151 | 3 | 90.903 | 11.259 |

A separate post-change run measured 4.673, 6.281 and 10.876 ms respectively. The one-row result varied in both directions. Treat timings as local observations. The regression limit is three SQL statements, with no timing threshold. Existing owner/creation, status/expiry and composite result indexes cover the lookups. The change removes per-run round trips without adding an index.

The recovery drill creates both authentication kinds, calls the same backup and restore helper as the manual procedure and checks a second database in the disposable cluster. It requires zero restored session rows, preserved access to the empty table and matching content digests for runs, metadata, experiments, rankings, outcomes, financial summaries, validations, events and reports. No dump leaves the disposable container.

Readiness tests use refused loopback connections for unavailable PostgreSQL and Redis, a missing heartbeat for the dispatcher and an isolated broker with no responding worker. The live project separately verifies healthy services. Private tests check a role change after reauthentication, expired sessions, access to existing artifacts, cross-owner denials, deadline recovery, rate windows and cancellation. Portfolio tests exercise stale URLs and tab changes at both browser widths.

### Financial validation and disclosure timing

To exercise the financial and disclosure regressions with Edge on Windows, run the full suite from the repository root in CMD.

```cmd
set "PLAYWRIGHT_CHANNEL=msedge"
node scripts\check.mjs
echo %ERRORLEVEL%
```

`backend/tests/test_stage23a.py` changes each selected metric independently, injects a wrong stored amount after Python validation, checks late evidence and verifies timing in the API and three export formats. Storage tests cover immutability and corrected release metadata. Offline tests use fictional files only. The dashboard test checks the legacy warning before outcome reveal. To check the presentation manually, select December 2011 in a seeded dashboard. Confirm that January 2013 is required, the release ends in December 2012 and the snapshot is unavailable for new experiments.

Each invocation chooses random project names and disposable database passwords. Compose uses `compose.test.yaml` and the placeholder `.env.example`. PostgreSQL and Redis have no published ports. Their data lives in tmpfs. The database initializer is the only host bind mount. The image uses the backend allowlist and `uv sync --locked`. Project cleanup runs on success and ordinary failure, without a volume reset, Docker prune or shutdown of the development project.

The unit and integration suite runs separately from the live services so tests controlling their own tasks cannot race the dispatcher. Both start from an empty database, upgrade to Alembic head, check schema drift and seed synthetic runs with seed 42. The live smoke test waits for PostgreSQL, Redis, Celery, the dispatcher and both HTTP APIs. It submits twice with one key, denies a second identity access and cancellation, polls for at most 75 seconds and expects one attempt, all phases complete and four methods.

Playwright starts Vite at `http://127.0.0.1:5173` in strict-port mode. Starting a fresh server prevents accidental reuse of a development proxy. Only E2E mode changes the public API upstream to loopback port 18080. The analyst test obtains an isolated session through Docker exec and forwards browser requests to the private test API on loopback port 18081. The test adapter supplies the synthetic cookie and translates the local origin to the fixture origin. The application still supplies the CSRF token. This tests authenticated application behavior. It does not exercise a live identity provider or production TLS cookie transport. The runtime image excludes the fixture code.

The 1440 × 960 and 360 × 800 projects exercise keyboard selection, tooltips, dialog dismissal, equivalent tables, responsive width, frozen results, filters, loan history, public denials, private execution, saved runs, method changes, signed reconciliation, blocked validation and downloads. Keyboard checks complement manual screen reader testing.

The PR workflow uses a read-only contents permission, a checkout without persisted credentials and no repository secrets, privileged PR trigger, report uploads or benchmark. Keep local test output private. Tracing, screenshots and videos are off. Temporary browser files stay under the ignored frontend cache. HTTP logs contain only the event type, server-generated request ID, status, elapsed milliseconds and a validated run ID for successful run-scoped operations. Other requests have a null run ID. The response carries the same ID in `X-Request-ID`. No query strings, paths, cookies, bodies, loan keys or user identities enter those events.

## Measuring a change to dashboard reads

1. Record the baseline revision, any uncommitted changes and Docker CPU and memory settings privately. Close competing workloads. Run `node scripts/check.mjs benchmark` from the root.
2. Keep only the two aggregate JSON lines in a private note outside Git. They describe the host and workload. Check that failures are zero and that 20 warm requests succeeded.
3. Make one optimization, for example batching the database reads used to assemble the dashboard snapshots. Run the correctness suite again. Repeat the identical benchmark command using the same host, Docker limits, dependency locks and seed.
4. Compare first-request latency, warm mean, p50, p95 and peak API RSS only when snapshot row counts and successful samples agree. Repeat paired runs to gauge noise before attributing a difference to code. A single sample is not a performance guarantee.

Each run starts a fresh single-process Uvicorn server inside the disposable Linux container. The client uses only `127.0.0.1:18765`, with no proxy, redirects, target argument or external traffic. A health probe precedes one cold and 20 warm sequential GETs of `/api/demo/runs`. Cold means first dashboard read after process startup. Database and OS caches may already be warm from seeding. Timings include opening a connection and reading the response, excluding JSON validation, image build and startup. Each request has a two-second socket timeout and the loop has a 30-second deadline. Changed or invalid responses, timeouts and unattempted samples count as failures. Percentiles use nearest ranks among successful warm reads. Rows count loan and portfolio observations per snapshot, so recurring identities count once per snapshot. Linux reports peak RSS for the API child process only. The client, database and idle Redis container are outside that memory measurement. Raw responses and server output are discarded.
