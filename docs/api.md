# Mortgage Portfolio Signals API field guide

The [local development API](http://127.0.0.1:8000/docs) serves OpenAPI at `/openapi.json`. The browser uses [generated TypeScript contracts](../frontend/src/schema.d.ts) and a [shared client](../frontend/src/api.ts). The examples below use Windows CMD and the [default read-only setup](../README.md#run-locally).

## Read a synthetic run

```cmd
set "API=http://127.0.0.1:8000/api"
curl.exe -fsS "%API%/health"
curl.exe -fsS "%API%/ready"
curl.exe -fsS "%API%/demo/runs"
set /p "RUN_ID=Paste the 200912 run_id without quotes: "
curl.exe -fsS "%API%/demo/runs/%RUN_ID%/outcomes"
curl.exe -fsS "%API%/runs/%RUN_ID%/portfolios?state=CA&view=snapshot"
curl.exe -fsS "%API%/runs/%RUN_ID%/compare"
curl.exe -fsS "%API%/runs/%RUN_ID%/quality"
curl.exe -fsS "%API%/runs/%RUN_ID%/exports"
```

The dashboard reads the snapshot and selection first. Its reveal action reads the other resource without recomputing the score. In the seed-42 December 2009 outcome response, `total_net_loss_cents` is `31760350`. The `balance_rate` method has `selected_net_loss_cents` of `24507806`. Their ratio multiplied by 100 gives 77.16% when rounded for display.

| Contract | Interpretation |
| --- | --- |
| `*_cents` | Integer cents. Negative loss denotes a net gain. `null` means unavailable. |
| `count_rate`, `balance_rate` | Fractions. Multiply by 100 for percentage display. |
| `capture_pct`, `selected_unknown_balance_pct` | Already percentages. A nonpositive universe loss gives null capture. Check `capture_unavailable_reason` on the comparison. |
| `snapshot`, `snapshot_month` | Calendar month in YYYYMM format. Outcome window, data cutoff and disclosure requirement are separate. |
| `run_id`, `portfolio_id` | Opaque run identifier and jurisdiction–vintage key. Resolve identifiers from responses. |

## Explore without changing the run

All paths below begin with `/api`. Substitute identifiers returned by the API. Quote URLs containing `&` in CMD.

| GET resource | Use |
| --- | --- |
| `/demo/presets` | Full frozen orders for bounded budget previews |
| `/runs/{run_id}/portfolios` | Filter by state, vintage, balance, rate, size, search, method and selection. Default page size 10, maximum 100. `sort=net_loss_cents` requires `view=outcomes`. |
| `/runs/{run_id}/portfolios/{portfolio_id}/loans` | List authorized synthetic choices and outcome reasons |
| `/runs/{run_id}/loans/{loan_id}` | Snapshot contribution, illustrative history, gaps and subsequent evidence |
| `/runs/{run_id}/compare` | Four cumulative curves, disclosure completeness and signed results across K |
| `/runs/{run_id}/history-comparison?compare={other_id}` | Check configuration changes, warnings, denominators and overlap before comparing two runs |
| `/runs/{run_id}/exports?compare={other_id}` | Resolve prebuilt files for a pair. Omit `compare` for one run. |
| `/artifacts/{artifact_id}` | Download one authorized file after access and digest checks |
| `/backtests/preset` | Preview annual development results. Add `?pilot=true` for the single-vintage pilot. |

## Private writes

The default public API refuses experiment submissions and returns 403 for the private catalog. In a [configured private session](deployment-modes.md#private), an analyst or admin can read `GET /api/catalog` and submit its `default` object to `POST /api/experiments`. A supported example is shown below.

```json
{
  "dataset_version": "synthetic-experiments-v1",
  "vintage": 2007,
  "snapshot_month": "200912",
  "horizon_months": 12,
  "dpd": 90,
  "k": 10,
  "min_active": 1
}
```

The browser supplies its session cookie, exact configured origin, JSON content type, `X-CSRF-Token` and an `Idempotency-Key`. A successful request returns 202 with `run_id` and `status_url`. Reuse the same key and settings for a retry. Changed settings with the same key return 409. Read `Retry-After` on 429. Treat 404 as unavailable to the current principal. Use `X-Request-ID` for diagnostics without copying tokens or loan records.

See [job states and limits](experiments.md), [saved backtests](backtests.md#storage-and-api) and [authorized reports](experiments.md#history-and-exports).
