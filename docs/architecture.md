# Mortgage Portfolio Signals architecture

[Overview](../README.md#how-it-works) · [API](api.md) · [Security matrix](deployment-modes.md) · [Database operations](database.md)

## Components and ownership

The local stack runs the full service set with the API in public mode. The standalone public stack omits the execution services. The private stack enables authenticated experiment execution. Each uses its own PostgreSQL storage.

```mermaid
flowchart TB
  subgraph Browser
    Routes["React Router pages"] --> Query["TanStack Query and typed fetch"]
    Routes --> Views["ECharts, SVG map and tables"]
  end
  Query -->|Same origin /api| HTTP["FastAPI middleware and routers"]
  HTTP --> Store["SQLAlchemy Core and psycopg"]
  Store --> DB[(PostgreSQL 17)]
  HTTP -->|Read verified panel| Index["Synthetic timeline index"]
  HTTP -->|Backtest requests| BT["Backtest service"]
  BT --> Engine["Python research engine"]
  Dispatch["Dispatcher"] -->|Reserve and recover| DB
  Dispatch -->|Run ID| Queue["Redis broker"]
  Queue --> Worker["Celery worker"]
  Worker -->|Claim and report progress| DB
  Worker --> Engine
  Worker --> Publish["Publication checks"]
  Seed["Seed CLI"] --> Engine
  Seed --> Publish
  Publish -->|Single transaction| DB
```

**Why separate the engine?** [Ranking](../backend/src/risklens/engine/ranking.py) takes a typed snapshot with no future outcome columns. The same rules run in tests and the CLI without a database. The worker supplies inputs, sequences phases and owns the transaction. Backtests have a separate synchronous service and protocol store.

**Why persist the queue state?** An accepted request survives a missed broker delivery. PostgreSQL stores the request, progress, leases, attempts and terminal state. Redis transports a run ID and holds a short-lived dispatcher heartbeat. Losing a broker message need not lose the experiment.

**Why an index for timelines?** The small public panel is deterministic. [Loan endpoints](../backend/src/risklens/loans.py) authorize the requested run and verify its stored result hash against a generated index. Private synthetic replays also require ownership and a permitted role. No client chooses a filesystem path. The [offline verification CLI](offline-pilot.md) has no application data flow.

## Private experiment lifecycle

```mermaid
sequenceDiagram
    participant UI as Browser
    participant A as FastAPI
    participant P as PostgreSQL
    participant D as Dispatcher
    participant R as Redis
    participant W as Celery worker
    UI->>A: Submit settings and idempotency key
    A->>P: Check owner, key, normalized settings and version
    alt Same key and same request
        P-->>A: Existing job ID
    else Same key and different request
        A-->>UI: 409 conflict
    else New authorized request with capacity
        A->>P: Insert queued job with deadline
        A-->>UI: 202 with ID and status URL
        D->>P: Reserve eligible delivery
        D->>R: Enqueue run ID
        R->>W: Deliver ID
        W->>P: Claim attempt and acquire lease
        W->>P: Record cohort, ranking, outcomes and evaluation
        alt Valid result and current attempt
            W->>P: Lock job, publish and complete atomically
        else Failed validation
            W->>P: Record safe failure and rejected checks
        end
    end
    UI->>A: Poll owned status with backoff
    A->>P: Expire overdue jobs and read state
    A-->>UI: Progress or terminal status
```

A user can cancel an owned queued or running job. Cancellation and completion serialize on the job row. A stale worker cannot publish after cancellation, expiry or loss of its attempt. The dispatcher can redeliver queued work and recover a lost lease. There are at most five deliveries, two execution attempts and a 180-second overall deadline. See [lifecycle code](../backend/src/risklens/experiments/lifecycle.py) and [recovery limits](experiments.md#recovery-and-limits).

## Financial lineage

```mermaid
flowchart TD
  A["Synthetic originations and snapshot"] --> B["Match unique loans and audit exclusions"]
  B --> C["Aggregate N, D, B, U and hash inputs"]
  C --> D["Freeze four orders and K selections"]
  D --> E["Read follow-up for starting loans"]
  E --> F["Check effective, reporting and disclosure months"]
  F --> G["Classify signed amounts and unknown reasons"]
  G --> H["One outcome per portfolio and snapshot"]
  D --> I["Reconcile selected membership to outcomes"]
  H --> I
  I --> J{"Blocking checks pass?"}
  J -->|No| K["Reject publication"]
  J -->|Yes| L["Insert results and evidence in transaction"]
  L --> M{"Database completion checks pass?"}
  M -->|No| N["Roll back result transaction"]
  M -->|Yes| O["Commit complete run"]
  O --> P["Authorized queries and versioned reports"]
```

1. The snapshot digest covers normalized inputs, including excluded rows. Parameters, seed and release identify the research setup. The source revision fingerprints engine files. It is distinct from the Git commit and the financial result hash.
2. For each snapshot, the [engine](engine.md) compares exact fractions or integer cents. Equal scores use the ascending portfolio ID. The API exposes later loss separately on the dashboard. Outcome sorting requires the explorer's outcomes view.
3. The denominator sums the signed disclosed loss of each eligible portfolio once, before any expansion across methods. Unknown exposure is a ratio of **summed starting balances**. A missing amount remains unknown. A year-end observation proves presence in one month only.
4. [Publication checks](../backend/src/risklens/engine/quality.py) independently reconstruct selection totals, percentages and coverage. The [database gate](../backend/migrations/versions/0010_availability.py) checks the required evidence, timing policy, K, signed amounts, selected exposure, unknowns and denominator on completion. SQL checks complement the Python calculations.
5. The [publisher](../backend/src/risklens/storage/publish.py) hashes canonical results. Identical replay can add audit evidence and new export versions. Conflicting finalized results cannot be silently replaced. A private experiment uses its job ID as the publication key. A fresh clone has its own identity.

### Trace one decision

In December 2009 open **Compare review budgets → Run quality → Trace a rank**. Follow a portfolio to its snapshot counts and balances, then inspect a permitted synthetic history. Compare the observed classification to the portfolio outcome and the selected sum. On **Inspect disagreements**, subtract A-only losses from B-only losses. Common members cancel, so this must equal the difference between the two full selected sums.

## Persistence relationships

```mermaid
erDiagram
    direction LR
    DATASETS ||--o{ RUNS : identifies
    RUNS ||--o{ PORTFOLIO_METRICS : summarizes
    PORTFOLIO_METRICS ||--o{ RANKINGS : orders
    PORTFOLIO_METRICS ||--o| PORTFOLIO_OUTCOMES : evaluates
    PORTFOLIO_METRICS ||--o{ LOAN_CLASSIFICATIONS : explains
    RUNS ||--o{ COMPARISONS : compares
    RUNS ||--o| RUN_AVAILABILITY : records
    RUNS ||--o{ RUN_EVENTS : traces
    RUNS ||--o{ VALIDATION_RESULTS : validates
    RUNS ||--o{ ARTIFACTS : fingerprints
    RUNS ||--o{ RUN_EXPORTS : exports
    BACKTEST_PROTOCOLS ||--o| BACKTEST_FREEZES : freezes
    BACKTEST_FREEZES ||--o| BACKTEST_HOLDOUTS : evaluates
```

This logical view shows primary relationships. A pair export also references a second run. The [migration files](../backend/migrations/versions) define the physical constraints.

| Scope | Key or invariant |
| --- | --- |
| Published result | `(run_id, snapshot_month)`. The dataset records mode, release, schema, checksum and cutoff. `run_availability` distinguishes the horizon and information policy, including archived retrospective results. |
| Portfolio | Add `portfolio_id`. Joining on state alone would merge vintages and dates. |
| Rank | One row per portfolio and method, plus a unique rank per run, snapshot and method. The frozen order supports cumulative budget curves. |
| Loan outcome | One classification per loan, run and snapshot when storage is enabled. Loss is nullable and signed. |
| Experiment | An owner-scoped idempotency key identifies a request. Failed and cancelled jobs can exist without published financial results. |
| Quality | Rule versions and origins separate publication, replay and rejected checks. Evidence includes phase, severity, counts and safe explanations. |
| Export | Versioned aggregate payload, opaque ID, checksum and associated run keys. An artifact checksum is separate from a downloadable report. |
| Authentication | Expiring `web_sessions` holds login and researcher state. Recovery excludes session data. |

## Access boundaries

```mermaid
flowchart LR
  Public["Anonymous browser"] --> Read["Public API"]
  Read -->|Published presets and prebuilt files| Demo[(Synthetic demo DB)]
  Read -->|Write request| Deny["403"]
  Researcher["Private browser"] --> Auth["Private API and session checks"]
  Auth <-->|Code flow with PKCE| IdP["Configured OIDC provider"]
  Auth -->|Session and roles| Private[(Private PostgreSQL)]
  Auth --> Guard{"Owner and role allowed?"}
  Guard -->|No| Reject["Deny access"]
  Guard -->|Read| Scoped["Authorized data and reports"]
  Guard -->|Write| CSRF{"Exact origin and CSRF valid?"}
  CSRF -->|No| Reject
  CSRF -->|Yes| Action["Bounded operation"]
```

Public and private stacks use separate databases. The browser's reveal switch is a presentation control. Enforcement belongs to the server, including repeat authorization of both runs before downloading a comparison. Private mode requires a configured external identity provider and HTTPS origin. See [deployment modes](deployment-modes.md) for role-specific exceptions and cookie, rate and logging controls.
