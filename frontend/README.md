# Mortgage Portfolio Signals dashboard and experiments

The dashboard uses React, React Router, TanStack Query, Tailwind through its Vite plugin, and ECharts. All data is synthetic. No login or source data is required.

Start the development API from the repository root as described in the [root README](../README.md). Run the following commands in PowerShell inside `frontend/`.

```powershell
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

Vite proxies `/api` unchanged to `http://127.0.0.1:8000`. Use a same-origin reverse proxy for a separately hosted production build. The development server is sufficient for the demo.

## Read paths

- `GET /api/demo/runs` returns parameters, aggregate portfolio scores and frozen selections for the synthetic snapshots. The review list follows the server's ordered IDs, including the cutoff tie rule. The default method is balance rate.
- `GET /api/demo/runs/{run_id}/outcomes` returns historical aggregate losses and coverage. Only the reveal action enables this query. Changing snapshots hides outcomes again. Hiding results is a presentation control, not access control.
- The four bars compare selected exposure before reveal and signed loss capture afterward. The table toggle exposes the same values as text. The strongest observed method has the highest defined capture for that snapshot. Tied methods are listed together. A nonpositive total produces unavailable capture.
- The central client in `src/api.ts` uses generated contracts. Amounts are integer cents until display. Rate fractions are multiplied by 100 for display. Percentage fields are already scaled. Missing loss displays as unknown, distinct from zero. Unknown exposure is the percentage of selected starting balance associated with unknown outcomes.

## Experiments

Public `/simulate` previews a preset. For live synthetic jobs, sign in as an analyst or admin in [private mode](../docs/deployment-modes.md). The form reads supported settings from `/api/catalog`. It shows the outcome period and explains why dates with insufficient follow-up are disabled. All four ranking methods run together. Each submission has a unique idempotency key. If the network fails, retry from the unchanged form to reuse that key.

`/experiments` lists the last 50 runs for the authenticated researcher. Follow a run link to `/experiments/:runId` to see progress, parameters and results. Active runs refresh after 1, 2, 4 and then 8 seconds. Completed, failed and cancelled runs stop polling. Sign in again with the same identity to revisit a saved URL. **Clone settings** opens an editable copy. Submitting the copy creates a separate run.

With two completed runs, choose **Run A** and **Run B** and select **Compare runs**. Review changes, warnings and selection overlap before interpreting capture. Download a CSV, printable PDF or JSON manifest from a single run or comparison. The public demo offers prebuilt exports only at the saved review budget. See [history and exports](../docs/experiments.md#history-and-exports).

The public workspace uses read-only presets when the API disables execution (catalog HTTP 403) or when built with `VITE_PUBLIC_MODE=true`. The budget slider uses the first K entries of each saved ranking from `GET /api/demo/presets`. It updates the preview URL and recomputes aggregate totals locally. The saved budget, hash and order stay unchanged. Keep execution disabled on the server for public deployments. A frontend flag alone cannot restrict API access. Configure the web host to serve `index.html` for client routes and proxy `/api` separately.

## US map

Use the dashboard map or open `/map` for a larger view. Snapshot metrics follow the ranking method. Reveal historical outcomes to enable signed loss and unknown balance percentage. Select a state, territory or region table row to see individual vintage links. See [geography, accessibility and calculations](../docs/geography.md) for asset provenance, license and weighting.

## Portfolio explorer

Open **Browse all portfolios** from the dashboard or **Browse frozen portfolios** on a completed experiment. Both `/runs/:runId/portfolios` and `/runs/:runId/portfolios/:portfolioId` support direct links. The authenticated owner can revisit a private experiment. Public presets use their published K, even after a local budget preview.

Apply filters to update the URL. The API handles portfolio ID search, state or territory, vintage, inclusive balance and serious delinquency ranges, minimum loans, method and selection. Enter dollar amounts with up to two decimal places. The URL stores cents. D/N bounds are percentages from 0 to 100. The method determines which frozen rank and selection flag to use. Sorting ties use ascending portfolio ID. The detail view keeps the list query for the return link.

View filters leave K, rank, eligibility and the capture denominator unchanged. The **Score formulas** drawer explains N, D, B, U, ties and balance coverage. In private analyst or admin mode, **Change eligible universe** lets you submit a new run with another catalog minimum where the snapshot is supported. The confirmation shows when a dashboard preset will switch to the experiment dataset. Public mode offers no submission.

## Verification

```powershell
npm.cmd run lint
npm.cmd test
npm.cmd run build
```

The browser test needs the API running. It starts and stops its own Vite instance. With Microsoft Edge installed, run the following in PowerShell.

```powershell
$env:PLAYWRIGHT_CHANNEL = 'msedge'
npm.cmd run test:browser
```

To use Playwright Chromium instead, leave the channel unset and install the browser with `npx.cmd playwright install chromium`. The browser check verifies the API request sequence, unchanged ranking order, snapshot switch, chart and table, mobile menu and layout widths.

The default browser check also verifies the read-only preset slider without submitting a job. Set `$env:CHECK_EXPORTS = '1'` to check all three prebuilt downloads. The isolated API suite tests private ownership, submission, cloning and cancellation. The public browser test cannot start jobs.

After changing the FastAPI contracts, enable the development API and run `npm.cmd run schema` here. This regenerates `src/schema.d.ts` from `http://127.0.0.1:8000/openapi.json` using an isolated, pinned OpenAPI generator. Run the checks again afterward.
