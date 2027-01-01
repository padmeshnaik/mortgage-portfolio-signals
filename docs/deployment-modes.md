# Deployment modes

Both Mortgage Portfolio Signals configurations use invented data. Keep the [existing service and configuration identifiers](decisions.md#compatibility-identifiers) when upgrading an installation. Neither configuration connects to mortgage research directories, offline verification reports or cloud services for data. Keep the public and private databases, Compose projects, origins, credentials and backups separate. The root `compose.yaml` is the loopback development stack. Its HTTP interface defaults to public mode. It retains development tools and is unsuitable for hosting.

| Capability | Public demo | Private viewer | Private analyst | Private admin |
| --- | --- | --- | --- | --- |
| Shared synthetic presets, comparisons, timelines, prebuilt downloads | Yes | Yes | Yes | Yes |
| Own experiments, saved backtests and existing reports | No | Read | Read | Read |
| Own verified synthetic experiment loan timelines | No | No | Yes | Yes |
| Submit, clone, cancel, freeze, evaluate, generate reports | No | No | Own only | Own only |
| Read configured limits at `GET /api/admin/status` | No | No | No | Yes |
| Another researcher's runs, jobs, loans or artifacts | No | No | No | No |

## Public

For the hosted synthetic demo, follow the [Render and Neon runbook](public-hosting.md). The hosted reader has a dedicated SQL identity and filtered views. Keep the standalone Compose database and the private workspace separate from the hosted project.

`compose.public.yaml` defines a separate PostgreSQL volume, schema migration, seed-42 initialization and a non-root API. The API receives the application database password only. It uses read-only PostgreSQL transactions. The initializer creates synthetic presets and prebuilds their exports. There is no broker, dispatcher or worker in this configuration. Build the frontend in public mode with `VITE_PUBLIC_MODE=true` or let it read the server policy. Neither the browser flag nor the retired bounded-demo switch can enable execution.

The API refuses writes before dispatch, including experiment submissions, cancellations, backtests and export generation. A preset comparison accepts two distinct published synthetic runs. Budget previews use stored orders. `GET /api/runs/{run_id}/exports` resolves existing files. The opaque artifact endpoint verifies every referenced run and payload digest. There is no upload handler, arbitrary SQL handler or file-serving route for raw inputs.

## Private

`compose.private.yaml` is a separate standalone configuration. It reuses the runtime image and synthetic initializer, enables a private broker and worker, and pins the API to private mode. Its Compose project has a separate named volume. Do not override the project names to share a database. Both configurations bind the API to loopback. A separately managed HTTPS web host must serve the built SPA, route client paths to its index, and forward `/api` on the same origin. Preserve the browser Origin header. Disable logging of request paths, query strings, cookies, bodies and authorization headers at the proxy. Only expose the HTTPS origin. No reverse proxy or identity provider is provisioned here.

The variable names, placeholders and exact callback example are in [the environment template](../.env.example). Use a dedicated confidential OIDC client, authorization code flow with S256 PKCE, client secret basic authentication, RS256 signed ID tokens and the `openid` scope. Configure explicit HTTPS authorization, token and JWKS URLs from the trusted issuer. Set one HTTPS `RISKLENS_ORIGIN` without a trailing slash. Register exactly that origin followed by `/api/auth/callback`. The example URI is `https://research.example.invalid/api/auth/callback`. Keep all secrets in the server environment. Never pass them through Vite.

1. `GET /api/auth/session` returns the mode, current role and session CSRF token. A private browser with no session sees only sign-in. Health, readiness and the sign-in endpoints remain reachable.
2. `GET /api/auth/login` starts a five-minute one-time transaction. Authlib holds the state, nonce and verifier in a server-side PostgreSQL session. Only a random cookie handle goes to the browser.
3. The callback consumes that transaction and exchanges the code. Authlib verifies the ID token. Require a signed `roles` array containing at least one of `viewer`, `analyst` or `admin`. The highest recognized role applies. No HTTP identity headers are trusted. The stable owner key derives from issuer and subject, independent of email or browser session. Previously anonymous experiments remain unassigned to OIDC identities.
4. Successful login rotates the session. The absolute lifetime is one hour. The database stores the hashed handle, role, pseudonymous owner, CSRF value, expiry and configuration binding. Access and refresh tokens are discarded. Both host-only cookies use Secure, HttpOnly, SameSite=Lax and path `/`. Reauthenticate to pick up changed role grants. Expired rows are removed on subsequent session creation. Protect session storage and exclude live session rows when restoring from backup.
5. Send the session token as `X-CSRF-Token` on every POST together with the configured Origin. Use JSON for request bodies. `POST /api/auth/logout` invalidates the local session and clears the cookie. It does not sign out of the identity provider.

The private application requires the database and broker settings as well as the issuer, client ID, secret, origin and three provider URLs. Missing required values fail startup. The application validates configuration locally. Actual provider connectivity, trust, claims and redirects require a separate integration check with your provider. No secrets belong in source control.

## Authentication after recovery

Follow the [session-free backup and restore procedure](database.md#backup-and-recovery) separately for each environment. Use its Compose file and a new isolated project for recovery. Keep the API offline until the restored session table is empty and the schema, results and grants have been verified. Never copy browser session data, active login transactions or Redis state into a recovered application. Require a fresh sign-in. A role change takes effect on fresh authentication. Existing grants can persist until session expiry or revocation. A viewer may still download an existing owned report but cannot generate one or inspect private loan timelines.

## Limits and diagnostics

The default body cap is 16 KiB, checked against declared and streamed bytes. Queries are limited to 8 KiB. Expensive actions are limited to 60 per minute per API process by authenticated owner or direct peer address. Logout remains available. The in-memory window resets on restart. Clients sharing a proxy share the anonymous allowance. For multiple replicas configure a shared ingress limit as well. The worker and experiment queue retain their independent bounds.

History listing and individual status reads each have their own per-owner allowance set by `RISKLENS_EXPENSIVE_PER_MINUTE` (default 60 for each). All run IDs share the status allowance. Another session for the same researcher shares these limits. Authenticated writes, run and loan reads, comparisons, reports, demo data, backtests, validation, readiness and sign-in operations use the existing expensive-action allowance. Health, session bootstrap and static catalog reads remain outside these budgets. The API returns 429 with the remaining whole seconds rounded up in `Retry-After`. The client delays automatic status retries and never automatically resubmits a write.

The app returns a fresh `X-Request-ID` and no-store headers. It suppresses raw validation values, unhandled exception details and request URL logs. Use the ID for correlation. The server does not trust forwarded identity headers. Direct external traffic should never reach the internal database or broker.

## Local verification without deployment

From Windows CMD, check the service lists with placeholder settings. These commands do not start either environment. The last command runs the isolated synthetic tests with Edge.

```cmd
docker compose --env-file .env.example -f compose.public.yaml config --services
docker compose --env-file .env.example -f compose.private.yaml config --services
set "PLAYWRIGHT_CHANNEL=msedge"
node scripts\check.mjs
```

PowerShell users can also run individual checks after local initialization.

```powershell
docker compose --env-file .env.example -f compose.public.yaml config --services
docker compose --env-file .env.example -f compose.private.yaml config --services
docker compose --env-file .env --profile test run --rm --build test
Set-Location frontend
npm.cmd test
npm.cmd run lint
npm.cmd run build
```

The isolated suite migrates only `risklens_test` on `db-test`. It uses a signed, in-memory synthetic identity provider and test-only session fixtures. The latter check the test database and client host. They live under `backend/tests` and are absent from the runtime image. There is no test login route. Configuring `RISKLENS_TEST_IDENTITY` fails startup. The historical anonymous smoke scripts cannot submit to either mode.

Implementation references include [Authlib's HTTP client and PKCE guidance](https://docs.authlib.org/en/stable/oauth2/client/http/index.html), [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html) and [OWASP's CSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
