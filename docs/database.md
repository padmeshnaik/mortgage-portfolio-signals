# Local PostgreSQL operations

Run commands from the Mortgage Portfolio Signals repository root. See [compatibility identifiers](decisions.md#compatibility-identifiers) before changing any service or database names. This stack uses a pinned PostgreSQL 17 image, SQLAlchemy 2 Core, psycopg 3 and Alembic. Only generated synthetic runs are seeded. The research engine has no database imports. See [relationships and key constraints](architecture.md#persistence-relationships).

## Hosted synthetic database

Use the [trusted Neon initializer](public-hosting.md#initialize-an-isolated-neon-database) for a dedicated hosted database. The following Compose instructions apply to local development.

## Windows CMD initialization

Follow the [quick start](../README.md#run-locally) on a fresh clone. If PowerShell script execution is restricted and no local configuration exists, this CMD alternative uses Node to generate the same eight independent development passwords. It first checks Git exclusion, uses exclusive creation and prints no values. It makes no policy changes. Run it once, then resume with the Compose startup command. If creation fails, stop and check the error. Keep an existing file paired with its database.

```cmd
git check-ignore --quiet --no-index -- .env && node -e "const fs=require('node:fs'),crypto=require('node:crypto');const lines=['','TEST_'].flatMap(p=>['POSTGRES','MIGRATOR','WRITER','APP'].map(r=>p+r+'_PASSWORD='+crypto.randomBytes(32).toString('hex')));fs.writeFileSync('.env',lines.join('\n')+'\n',{flag:'wx',mode:0o600})"
```

Check the running development stack from CMD. The demo CLI computes in memory. It does not publish a new run.

```cmd
docker compose --env-file .env exec -T api alembic current
docker compose --env-file .env exec -T api python -m risklens.cli --help
docker compose --env-file .env exec -T api python -m risklens.cli demo --seed 42
```

## Startup and credentials

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\init-local.ps1
docker compose --env-file .env config --quiet
docker compose --env-file .env up -d --build api
docker compose --env-file .env ps -a
```

The initializer uses exclusive creation and independent random passwords. It checks for an existing file without opening it. The example file contains placeholders. Never share the generated file, paste expanded Compose configuration into reports or put passwords in command arguments. PostgreSQL initializes roles only on a new data volume. Keep credentials with the matching volume. Regenerating them does not rotate existing PostgreSQL passwords.

- The database is reachable as `db` on the internal storage network. No host database port is published. PostgreSQL data remains in the project-scoped `pgdata` volume.
- The bootstrap administrator stays in the database container. `risklens_migrator` creates schema objects. `risklens_writer` inserts synthetic data, reads aggregate validation inputs and may complete a run. `risklens_app` has read access to aggregate tables and no loan-table privileges.
- The development API receives all three non-admin credentials so Alembic and CLI commands work inside it. HTTP handlers use the application role, with read-only result access plus limited experiment submission and status permissions. A production web process should receive only `RISKLENS_APP_PASSWORD`, `RISKLENS_DB_HOST` and `RISKLENS_DB_NAME`. Run administrative jobs separately. The one-shot publisher is named `seed`. The long-running Celery worker and dispatcher use the writer role.
- A separate `db-test` service uses `risklens_test`, its own internal network, distinct passwords and temporary memory-backed storage. Its test runner has no development database credentials or storage network. Stopping that test database discards its temporary contents.

## Migrations

For a new installation, the API depends on a successful seed job, which depends on a successful migration after the database health check. Use these read-only checks in the running development API.

```powershell
docker compose --env-file .env exec -T api alembic current
docker compose --env-file .env exec -T api alembic heads
docker compose --env-file .env exec -T api alembic check
```

For existing installations review the new revisions, quiesce writers and verify a restored backup first. Use the [dedicated migration service](#safe-development-upgrade). For a future change, keep the versioned baseline immutable, create a new Alembic revision and update the target metadata for schema comparison. Revisions are forward-only. Do not use destructive rollback or remove named volumes as a migration strategy.

### Upgrading through 0010_availability

Use the backup procedure below before upgrading a persistent development database. Upgrade with the new image and run the seed command below to prepare the current preset reports. This forward migration adds an immutable `run_availability` record keyed by run and snapshot. Read its policy for the outcome end, performance cutoff and disclosure dates. New dataset records use the synthetic release cutoff of 201212.

Earlier dataset identities included the horizon end in `datasets.cutoff_month`. Those original records, run hashes and version 1 files remain unchanged. For existing completed synthetic runs the migration records the actual release cutoff separately and labels the evaluation retrospective with an unverified information cutoff. Reseeding accepts the historical dataset identity only when the input and result hashes match. It can append replay evidence and separate report bundles without replacing past exports. Replay cannot prove historical information availability.

## Publication and reads

```powershell
docker compose --env-file .env exec -T api python -m risklens.cli seed-demo --seed 42
docker compose --env-file .env exec -T api python -m risklens.cli seed-demo --seed 42
```

Once startup has seeded the panel, both commands should report zero new runs. A fresh unseeded database receives three runs on the first invocation. The public demo reads only completed synthetic runs for seed 42. Other seed values generate separate stored panels. The original health, demo list and per-run history response contracts are unchanged.

The transaction covers every snapshot in a panel. The run ID identifies frozen ranking inputs. Dataset metadata includes the synthetic release, schema, cutoff and a digest of the normalized input fingerprint and classifications. The source revision fingerprints the shipped research engine Python sources without mounting Git metadata. The result hash covers canonical JSON for metrics, ordered ranking records, outcomes, comparisons, classifications and validation summaries. The artifact row identifies this logical serialization by its checksum and size, with no public download URL.

A repeated insert waits for any competing insert on the same key, then verifies the finalized dataset and result hash. Conflicting output fails without replacing it. Validation results, event history and artifacts share the run/snapshot key. Database triggers reject changes to finalized results, reject unauthorized loan classifications and check ranking cardinality, outcomes, comparisons and validation before publication. A failed batch rolls back including its events. A missing loss stays SQL NULL and signed amounts remain integer cents.

The optional monthly writer streams Arrow batches to a new private directory per dataset on the `monthly` volume mounted by `seed`. Partitions use `reporting_month=YYYYMM`. Existing directories cannot be overwritten. A failed file write may leave an unpublished directory. Inspect it before any cleanup. The synthetic demo computes observations in memory and needs no monthly file copies.

## Tests

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\check.ps1
```

The test fixture verifies the host, configured database name and connected database before applying migrations. For a fresh test cluster without changing any existing service, use a new Compose project.

```powershell
$project = 'risklens-test-' + [guid]::NewGuid().ToString('N')
docker compose --env-file .env -p $project --profile test run --build --rm test
```

## Backup and recovery

Use [recovery.sh](../scripts/recovery.sh) for PostgreSQL schemas at revision `0009_private_sessions` or later. An unrestricted dump retained authentication material. The script runs `pg_dump --exclude-table-data=public.web_sessions`. It retains the table, indexes and grants while excluding researcher sessions, CSRF values, pending OIDC transactions, nonce and PKCE state. On backup and restore, the archive directory must include the table definition and omit its data. Treat older unrestricted dumps as sensitive and create a new sanitized backup from the trusted source.

### Windows CMD backup

Use an existing, protected directory outside the repository and replace the example tag with a unique value. Quiesce writers, including the API, dispatcher and worker, during a maintenance window. Leave PostgreSQL running. Stop on any command error. Pass the script to the database container and copy the binary archive using Docker.

```cmd
set "TAG=unique_backup_tag"
set "SAFE=D:\protected-backups"
docker compose --env-file .env exec -T db sh -s -- backup "%TAG%" < scripts\recovery.sh
docker compose --env-file .env cp "db:/tmp/risklens-%TAG%.dump" "%SAFE%\risklens-%TAG%.dump"
certutil -hashfile "%SAFE%\risklens-%TAG%.dump" SHA256
```

Match the digest to the one printed by the backup and keep a trusted copy separately. Protect the archive and staged files. They include ownership, history and financial data. Cluster passwords and external Parquet files are outside the archive. Back up any corresponding monthly partitions separately with the same tag. No automatic file deletion occurs.

### Windows CMD restore

Only restore a trusted checksum-verified archive into a new Compose project with fresh storage and matching role names. Replace the example project suffix with a unique value. Start only PostgreSQL before restoring. Leave the source project intact.

```cmd
set "RESTORE=risklens-restore-uniqueid"
docker compose --env-file .env -p "%RESTORE%" up -d --wait db
docker compose --env-file .env -p "%RESTORE%" cp "%SAFE%\risklens-%TAG%.dump" "db:/tmp/risklens-%TAG%.dump"
docker compose --env-file .env -p "%RESTORE%" exec -T db sh -s -- restore "%TAG%" < scripts\recovery.sh
docker compose --env-file .env -p "%RESTORE%" exec -T db psql -U postgres -d risklens -c "SELECT count(*) FROM public.web_sessions"
docker compose --env-file .env -p "%RESTORE%" run --build --rm migrate alembic current
```

The script refuses a populated public schema, restores in a single transaction and requires zero authentication rows. Verify that count before starting an API. Old browser and pending login handles cannot resolve. Require fresh authentication and new CSRF state. Compare schema revision, result hashes, financial totals, history and audit evidence with the source. Restore any matched monthly partitions separately. Confirm identity configuration, role mapping and ownership before enabling private access.

### Safe development upgrade

The availability migration `0010_availability` follows `0009_private_sessions`. After a verified backup and while writers are stopped, run the following from CMD against the intended local project. Stop on any error.

```cmd
docker compose --env-file .env run --build --rm migrate alembic current
docker compose --env-file .env run --build --rm migrate alembic upgrade head
docker compose --env-file .env run --rm migrate alembic check
docker compose --env-file .env up -d --build --wait api worker dispatcher
```

Development startup reruns the idempotent seed. Use the separate [disposable check](testing.md) for verification without accessing any development volume.
