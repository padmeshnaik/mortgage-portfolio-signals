$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    & .\scripts\init-local.ps1
    docker compose --env-file .env --profile test build test
    if ($LASTEXITCODE) { throw 'Test image build failed' }
    docker compose --env-file .env --profile test run --rm --no-deps test ruff check src tests migrations
    if ($LASTEXITCODE) { throw 'Lint failed' }
    docker compose --env-file .env --profile test run --rm --no-deps test ruff format --check src tests migrations
    if ($LASTEXITCODE) { throw 'Format check failed' }
    docker compose --env-file .env --profile test run --rm test
    if ($LASTEXITCODE) { throw 'Tests failed' }
    docker compose --env-file .env --profile test run --rm --no-deps test alembic check
    if ($LASTEXITCODE) { throw 'Schema drift detected' }
    docker compose --env-file .env --profile test run --rm --no-deps test python -m risklens.cli --help
    if ($LASTEXITCODE) { throw 'CLI check failed' }
} finally {
    Pop-Location
}
