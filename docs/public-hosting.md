# Public synthetic demo on Render and Neon

This runbook prepares a signed-out demo from a reviewed Git revision. Provisioning and billing require separate approval. The hostnames below are proposals until Render assigns them. Keep the local private workspace, its credentials, identity provider and data entirely separate.

## Rehearse locally

Use Windows CMD from the repository root with Node 26, npm, Docker Desktop in Linux mode and Edge. Use a clean checkout with locked frontend dependencies. The published configuration needs only a static frontend, the runtime API and PostgreSQL. The full regression suite also exercises private functionality with disposable services.

```cmd
npm --prefix frontend ci --no-audit --no-fund
set "PLAYWRIGHT_CHANNEL=msedge"
set "MPS_E2E_PORT=15174"
node scripts\check.mjs
node scripts\check-public.mjs
```

Stop on any failure. The first runner uses ports 15174, 18080 and 18081. The second uses 15175 and a dynamically allocated loopback API port. It builds the final Docker stage and a public production frontend, creates a temporary PostgreSQL 17 cluster with a test TLS certificate, and provisions the database through a non-superuser owner. It verifies denied SQL, seeds twice per initialization, repeats initialization, disconnects idle reader sessions, checks reconnection and exercises both browser widths. A pause between viewport projects respects the normal request limit. The API has a 512 MiB memory limit. The reported cgroup peak includes filesystem cache. The test proxy approximates Render's routing. It cannot verify the provider's edge behavior.

## Initialize an isolated Neon database

1. In the Neon console, create a **new dedicated project** on Free. Prefer PostgreSQL 17 and AWS US East (Ohio) if available. Select the intended branch, then create an empty database named `risklens` with the project's owner role. Do not reuse a project with other applications. The bootstrap changes database-wide default privileges and creates project roles.
2. In **Connect**, select that database and owner, turn connection pooling off and copy the direct host, owner name and password into a password manager. Use the host alone without a scheme, port, user or query. The initializer requires an owner with database ownership, schema privileges and permission to create roles. Leave the four application roles to the SQL bootstrap. Console-created roles may inherit elevated Neon privileges. See [Neon roles](https://neon.com/docs/manage/roles), [direct connections](https://neon.com/docs/connect/connection-pooling) and [TLS verification](https://neon.com/docs/connect/connect-securely).
3. From a trusted Windows machine, use a user-only, non-synced directory outside the checkout. In CMD the following creates an exclusive settings file with three independent random passwords. On later runs reuse the existing file and credentials. If creation fails, stop and check the existing file. Never paste passwords into command arguments, browser build settings or logs.

```cmd
set "MPS_INIT=%LOCALAPPDATA%\mps-neon-init.env"
node -e "const fs=require('node:fs'),c=require('node:crypto');const a=['MPS_OWNER=replace-owner','MPS_OWNER_PASSWORD=replace-owner-password','RISKLENS_DB_HOST=replace-direct-host','RISKLENS_DB_NAME=risklens','RISKLENS_MODE=public','RISKLENS_DB_APP_USER=risklens_public'];for(const k of ['MIGRATOR','WRITER','APP'])a.push('RISKLENS_'+k+'_PASSWORD='+c.randomBytes(32).toString('hex'));fs.writeFileSync(process.env.MPS_INIT,a.join('\n')+'\n',{flag:'wx'})"
notepad "%MPS_INIT%"
```

Replace only the owner name, owner password and host placeholders. Docker env files use plain `NAME=value` lines without surrounding quotes. Save without a second extension. Keep the file protected like a password vault. The only password to copy into the API service is `RISKLENS_APP_PASSWORD`, generated for `risklens_public`.

4. Run from the root of the exact release checkout. The initializer works for either Render plan. Docker receives configuration only at runtime. The SQL scripts are mounted read-only and stay out of the runtime image.

```cmd
docker build --target runtime -t mps-public-init:local backend
docker run --rm --env-file "%MPS_INIT%" --mount "type=bind,source=%CD%\scripts\public,target=/setup,readonly" mps-public-init:local python /setup/initialize.py
```

The initializer forces certificate and hostname verification with the image's trusted roots. It creates roles, applies [bootstrap.sql](../scripts/public/bootstrap.sql), runs `alembic upgrade head`, `alembic current` and `alembic check` as the migrator, then installs [reader.sql](../scripts/public/reader.sql). The expected head for this release is `0010_availability`. The writer calls the same `seed_demo(42)` used by `python -m risklens.cli seed-demo --seed 42` twice. The second pass must add zero runs and preserve the original identities, result hashes and artifact metadata. The reader then checks privileges and payload hashes. Expect three runs and 27 version-3 files across three individual bundles and six ordered pairs.

| Identity | Responsibility |
| --- | --- |
| `MPS_OWNER` with `MPS_OWNER_PASSWORD` | Trusted bootstrap only. SQL creates restricted logins using SCRAM verifiers. |
| `risklens_migrator` with `RISKLENS_MIGRATOR_PASSWORD` | Alembic, trigger permissions and filtered views |
| `risklens_writer` with `RISKLENS_WRITER_PASSWORD` | Publish the deterministic presets and prebuild CSV, PDF and manifest payloads |
| `risklens_app` | Non-login compatibility role for existing migrations in this dedicated database |
| `risklens_public` with `RISKLENS_APP_PASSWORD` | Read approved synthetic views only |

Stop if the setup reports role drift, a failed migration or a checksum mismatch. Inspect the failed phase privately. Never fix a grant error by substituting the owner login. Existing local projects use their original role and migration history.

## Render services

Create both services from the reviewed `main` revision of `padmeshnaik/mortgage-portfolio-signals`. Initially turn automatic deployments off. Verify the assigned hostnames before sharing. If a name changes, update the exact frontend origin and both API rewrite destinations. See [Render monorepos](https://render.com/docs/monorepo-support), [Docker builds](https://render.com/docs/docker) and [port binding](https://render.com/docs/web-services#port-binding).

### Web service

Choose **Docker**, name `mortgage-portfolio-signals-api`, Ohio when available, root `backend`, Dockerfile `./Dockerfile`, context `.`. Leave the Docker command blank to keep the final non-root Uvicorn command on `0.0.0.0:8000`. Set the continuous health check to `/api/health`. Leave pre-deploy commands and persistent disks empty.

| API environment | Value or purpose |
| --- | --- |
| `PORT` | `8000` |
| `RISKLENS_MODE` | `public` |
| `RISKLENS_DEVELOPMENT` | `false` |
| `RISKLENS_ORIGIN` | `https://mortgage-portfolio-signals.onrender.com` without a trailing slash |
| `RISKLENS_DB_HOST` | Direct Neon hostname |
| `RISKLENS_DB_NAME` | `risklens` |
| `RISKLENS_DB_APP_USER` | `risklens_public` |
| `RISKLENS_APP_PASSWORD` | Secret reader password only |
| `PGSSLROOTCERT` | Optional CA bundle path. The Linux default is `/etc/ssl/certs/ca-certificates.crt`. |

The reader forces `verify-full`, a read-only transaction default and the restricted search path. The pool has three regular slots, one overflow slot, ten-second connect and checkout timeouts and a checkout ping to replace stale connections. No keepalive loop is required. Leave the request cap and per-process limits at their defaults initially. Uvicorn ignores untrusted forwarded headers, so several users may share a proxy's rate allowance. Check actual 429 behavior. No broker, worker, login settings or writer credentials belong on this service.

### Static site

Choose **Static Site**, name `mortgage-portfolio-signals`, root `frontend`, publish directory `dist`. Set `NODE_VERSION=26.15.1`, `SKIP_INSTALL_DEPS=true` and `VITE_PUBLIC_MODE=true`. Build with `npm ci --no-audit --no-fund && npm run build`. Only the public mode flag needs to reach the browser. See [Static Sites](https://render.com/docs/static-sites) and [Node versions](https://render.com/docs/node-version).

In **Redirects/Rewrites**, use **Rewrite** in this order. The first two rules reserve the API namespace, including the bare path. The last serves React Router on a direct visit. Keep the development proxy in Vite unchanged.

| Source | Destination |
| --- | --- |
| `/api` | `https://mortgage-portfolio-signals-api.onrender.com/api` |
| `/api/*` | `https://mortgage-portfolio-signals-api.onrender.com/api/*` |
| `/*` | `/index.html` |

[Render rewrite rules](https://render.com/docs/redirects-rewrites) accept public destination URLs. Confirm status, content type, query strings and report bytes on the actual sites.

### Cost and startup

[Render Free](https://render.com/docs/free) can sleep after 15 minutes and take about a minute to resume. The [paid 0.5 CPU service](https://render.com/pricing) costs $7/month and avoids idle spin-down. Both choices have 512 MB RAM. With the static site and [Neon Free](https://neon.com/pricing) within their allowances, the expected base total is $0 or $7/month. Check quotas and billing before provisioning.

[Render checks](https://render.com/docs/health-checks) run every few seconds. Use `/api/ready` for a manual deploy check only. Its database query can prevent [Neon Free suspension after five minutes](https://neon.com/docs/introduction/scale-to-zero). Avoid scheduled warmups. The static public build retries only session startup and frozen dashboard reads for transient failures. Each has a 95-second ceiling and at most seven attempts. A delay message appears after four seconds. Writes always require an explicit action.

## Signed-out release checks

After provisioning, replace both proposed hostnames below with the assigned URLs. Run once in CMD. Inspect the status and content type. Expect JSON 200 for health, readiness and dashboard, JSON 404 for the missing API route and 403 for a direct write.

```cmd
set "SITE=https://mortgage-portfolio-signals.onrender.com"
set "API=https://mortgage-portfolio-signals-api.onrender.com"
curl.exe -i "%API%/api/health"
curl.exe -i "%API%/api/ready"
curl.exe -i "%SITE%/api/demo/runs"
curl.exe -i "%SITE%/api/missing"
curl.exe -i -X POST "%API%/api/experiments" -H "Content-Type: application/json" -d "{}"
```

1. In an InPrivate window, load December 2009 after an idle interval. Expect 840 loans, 16 portfolios and K = 10, with historical outcomes initially hidden. Reveal and compare the four rates to the [README](../README.md). Confirm the December 2011 warning.
2. Open the map and select a state. Follow a portfolio link, filter, paginate and reload a portfolio and a synthetic loan URL directly. Confirm the expected filter query reaches the API.
3. Open `/simulate`. Move K to 16 and check all four capture values reach 100% for a positive denominator. No execution form should appear. Reopen a frozen run and verify its original K.
4. Check comparisons, disagreements, validation and both backtest presets. From Experiments compare two runs and download the prebuilt PDF, CSV and JSON. Check the file types, sizes and checksums against export metadata. Confirm no private session or write endpoint is available.

## Troubleshooting and rollback

- HTML instead of JSON usually indicates a sleeping service or an incorrect rewrite. Check the API hostname directly, then the ordered routes. Wait for the bounded startup attempt before retrying manually.
- If health succeeds and readiness fails, check Neon quotas, TLS hostname, direct endpoint, grants and the three seeded runs. Do not disable certificate verification. A 429 requires waiting for the indicated retry interval.
- For a bad release, pause automatic deploys. In **Deploys** on the affected Render service choose **Rollback** next to the previous compatible successful release, then **Rollback to this deploy**. Check both services, routing and environment settings together. If unavailable, redeploy the last reviewed compatible revision. [Render rollback documentation](https://render.com/docs/rollbacks).
- Application rollback leaves PostgreSQL intact. Stop if the previous application cannot read the current schema. Review a forward repair or a separate restored branch before switching. Do not downgrade migrations or replace finalized results automatically.
