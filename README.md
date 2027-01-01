# Mortgage Portfolio Signals

Which warning signal should guide a mortgage review team? Mortgage Portfolio Signals compares how many mortgages are seriously behind with how much outstanding principal they represent. It freezes each portfolio ranking at the snapshot, then measures how much of the following year's disclosed net loss falls in the selected portfolios.

[Product tour](docs/product-tour.md) | [Architecture](docs/architecture.md) | [Run locally](#run-locally) | [API documentation](docs/api.md) | [Testing](docs/testing.md)

## Which ten portfolios would you review?

A credit risk team can review ten portfolios. Should it rank them by the share of loans that are seriously delinquent or by the share of outstanding principal those loans represent?

In the **December 2009 synthetic example**, 840 loans form 16 state–vintage portfolios. The two rates agree on nine picks. Weighting by balance replaces Colorado with California. That one change accounts for **$51,777.56 more in subsequent disclosed net loss** within the selected portfolios.

![Mortgage Portfolio Signals dashboard for December 2009 with the frozen top ten and selected exposure across four methods](docs/images/dashboard.png)

| Ranking rule | Score | Selected net loss | Loss capture |
| --- | --- | ---: | ---: |
| Delinquent loan rate | D / N | $193,300.50 | 60.86% |
| Delinquent balance rate | U / B | $245,078.06 | 77.16% |
| Delinquent principal | U | $223,104.82 | 70.25% |
| Total principal | B | $128,525.77 | 40.47% |

All four methods use the same $317,603.50 denominator across the 16 portfolios. The demo uses fictional records generated with seed 42.

> Loss capture measures how much subsequent disclosed net loss fell within the selected portfolios. It does not estimate preventable losses or financial savings.

## Engineering Highlights

- **258 automated tests passed locally** for this release, including a real Celery worker and desktop and narrow browser tests. [Verify a pull request on GitHub Actions](docs/testing.md#github-actions-verification).
- **Experiment history.** Batch loading reduced SQL executions **from 151 to 3** for 50 completed experiments. Median handler latency fell **87.6%**, from 90.903 ms to 11.259 ms, in a [local synthetic benchmark](docs/testing.md#experiment-history-benchmark).
- **Asynchronous experiments** use owner-scoped idempotency keys, bounded retries and durable job status in PostgreSQL.
- **Financial reconciliation and data lineage** connect input digests to frozen rankings and signed outcomes. Failed blocking checks prevent publication.
- **Historical backtesting** separates development and holdout years. In private mode, analysts freeze the research protocol before evaluating the holdout.

## Technology stack

| Layer | Implementation |
| --- | --- |
| Web application | React, TypeScript, React Router, TanStack Query, Vite, Tailwind CSS, ECharts |
| Research and API | Python 3.12, FastAPI, Pydantic, ReportLab |
| Persistence | PostgreSQL 17, SQLAlchemy Core, psycopg, Alembic |
| Experiment execution | Celery, Redis, Docker Compose |
| Verification | pytest, Ruff, Vitest, React Testing Library, Playwright, GitHub Actions workflow |

Private mode implements OpenID Connect with Authlib and PKCE. Local tests use synthetic identities. Integration with a live identity provider remains unverified.

## Explore the decision

| Locate the selected portfolios | Change the review budget |
| --- | --- |
| [![US risk map with California selected and top-ten borders](docs/images/risk-map.png)](docs/images/risk-map.png) | [![Four signed loss bars and cumulative capture curves at K equals ten](docs/images/comparison.png)](docs/images/comparison.png) |
| **Explain a change in membership** | **Check the evidence across years** |
| [![Colorado and California swap with a signed reconciliation](docs/images/disagreements.png)](docs/images/disagreements.png) | [![Annual backtest including a missing snapshot](docs/images/backtests.png)](docs/images/backtests.png) |

- Filter portfolios and trace a score to individual synthetic mortgages. Distinguish gaps in reporting from recorded zero loss.
- Inspect all four ranks and cutoff ties. Preview a different review budget (K) without changing the saved run.
- Compare runs, inspect validation results and download aggregate CSV, PDF or JSON reports. Public downloads are prebuilt.

## Run locally

Use Windows CMD with Git, Docker Desktop running Linux containers, Compose 2.29+ and Node.js 26 with npm. Docker supplies Python and the data services. Leave ports 8000 and 5173 free.

These steps assume a **fresh checkout**. For an existing database, first read the [backup and migration runbook](docs/database.md#backup-and-recovery).

Copy the repository's clone URL from **Code**. In CMD, paste it when prompted.

```cmd
set /p "REPO_URL=Repository clone URL: "
git clone "%REPO_URL%" mortgage-portfolio-signals
cd mortgage-portfolio-signals
powershell.exe -NoProfile -File .\scripts\init-local.ps1
```

If PowerShell blocks the initializer, use the [CMD fallback](docs/database.md#windows-cmd-initialization) before continuing. Both methods create random local credentials once. Keep the ignored `.env` with its database volume.

```cmd
docker compose --env-file .env up -d --build --wait api worker dispatcher
docker compose --env-file .env ps -a
curl.exe -fsS http://127.0.0.1:8000/api/ready
```

Startup applies Alembic migrations and seeds three synthetic snapshots. Expect `{"status":"ready"}` and successful exits for `migrate` and `seed`.

From the same folder, start the frontend.

```cmd
cd frontend
npm ci --no-audit --no-fund
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [the dashboard](http://127.0.0.1:5173/) and choose **Dec 2009 → Balance rate → Reveal historical outcomes**. No login is needed. To stop, press Ctrl+C, return to the repository root and run `docker compose --env-file .env stop`. Named volumes persist.

### Try the API

In a second CMD window, inspect the preset parameters and frozen selections. The outcome response is separate.

```cmd
curl.exe -fsS http://127.0.0.1:8000/api/health
curl.exe -fsS http://127.0.0.1:8000/api/demo/runs
set /p "RUN_ID=Paste the December 2009 run_id without quotes: "
curl.exe -fsS "http://127.0.0.1:8000/api/demo/runs/%RUN_ID%/outcomes"
```

[API examples and units](docs/api.md) · [Local OpenAPI explorer](http://127.0.0.1:8000/docs)

## How it works

```mermaid
flowchart LR
  UI["React + TypeScript"] -->|HTTP| API["FastAPI"]
  API -->|Reads and private requests| DB[(PostgreSQL)]
  D["Dispatcher"] -->|Reserve jobs| DB
  D -->|Run ID| R["Redis"]
  R --> W["Celery worker"]
  W --> E["Python research engine"]
  W -->|Publish results| DB
  S["Synthetic seed"] --> E
  S --> DB
```

The typed browser client reads published results through FastAPI. In private mode, the dispatcher reserves jobs in PostgreSQL and sends only run IDs through Redis. Workers call the independent Python engine and publish validated results in a transaction. The standalone public configuration omits the job services.

Run, snapshot and portfolio keys keep annual results separate. PostgreSQL enforces unique ranks per method and protects completed results. The map uses locally bundled US Atlas geometry.

[System diagrams and design decisions](docs/architecture.md) · [Database operations](docs/database.md) · [Frontend guide](frontend/README.md)

## Financial methodology

1. **Define the cohort.** The synthetic pilot uses the 2007 origination vintage and a threshold of 90 days past due. At the snapshot, **N** counts all eligible loans and **D** counts seriously delinquent loans. **B** is total outstanding principal and **U** is outstanding principal on seriously delinquent loans.
2. **Freeze the selection.** Rank exact fractions or integer cents in descending order. Break ties by ascending portfolio ID and freeze the top K before loading outcomes.
3. **Measure the next 12 calendar months.** Count each eligible portfolio's signed disclosed net loss once in the denominator. Capture equals 100 × selected net loss / total net loss. A nonpositive denominator gives undefined capture. Net gains can take capture outside 0–100%.
4. **Reconcile the results.** Track the number and starting balance of loans with unknown outcomes separately. An entirely unknown portfolio blocks evaluation. Recompute selected totals from frozen membership before publication.

[Equations and eligibility](docs/engine.md) · [Historical backtests](docs/backtests.md) · [Lineage and reconciliation](docs/architecture.md#financial-lineage)

## Tests and performance

From the repository root, stop Vite and leave ports 5173, 18080 and 18081 free. With Microsoft Edge installed, run the following in CMD.

```cmd
set "PLAYWRIGHT_CHANNEL=msedge"
node scripts\check.mjs
```

The local suite uses disposable PostgreSQL and Redis instances, a real Celery worker and desktop and narrow browser tests. The [pull request workflow](.github/workflows/ci.yml) specifies locked installs, migrations, lint, builds and tests with read-only repository permissions.

Run `node scripts\check.mjs history` to measure the current batched history query. The [benchmark](docs/testing.md#experiment-history-benchmark) used one synthetic owner and seven timed calls after warmup on Windows with Linux containers and PostgreSQL 17. It measures in-process handler time and excludes HTTP, authentication, JSON serialization and concurrent traffic.

## Security, privacy and limits

- The default API permits read-only synthetic exploration. [Private mode](docs/deployment-modes.md) requires authentication for research operations and enforces server-side sessions, role and ownership checks, CSRF protection and request limits.
- No actual mortgage data ships with the demo. The [offline verifier](docs/offline-pilot.md) is separate from the application and its database. The [research attribution](docs/pilot-spec.md#research-attribution) explains which Freddie Mac definitions informed the demo and where its synthetic assumptions differ.
- December 2011 is a retrospective preset only. It needs disclosure through January 2013, beyond the December 2012 synthetic cutoff. Sparse observations do not prove uninterrupted reporting.
- The example does not establish forecasting accuracy or statistical superiority. The local stack includes development credentials and tooling. Production capacity remains unverified.

[Experiment lifecycle](docs/experiments.md) · [Engineering decisions](docs/decisions.md) · [Compatibility identifiers](docs/decisions.md#compatibility-identifiers) · [Third-party notices](THIRD_PARTY_NOTICES.md)
