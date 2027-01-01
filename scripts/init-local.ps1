$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$path = Join-Path $root '.env'
if (Test-Path -LiteralPath $path) {
    Write-Output 'Local configuration already exists. No changes made.'
    return
}
git -C $root check-ignore --quiet --no-index -- .env
if ($LASTEXITCODE -ne 0) { throw 'Refusing to create a configuration that Git could track.' }
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
try {
    $lines = foreach ($prefix in @('', 'TEST_')) {
        foreach ($role in @('POSTGRES', 'MIGRATOR', 'WRITER', 'APP')) {
            $bytes = New-Object byte[] 32
            $rng.GetBytes($bytes)
            $secret = [BitConverter]::ToString($bytes).Replace('-', '')
            "$prefix${role}_PASSWORD=$secret"
        }
    }
    $payload = [Text.Encoding]::ASCII.GetBytes(($lines -join "`n") + "`n")
    $file = [IO.File]::Open($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $file.Write($payload, 0, $payload.Length) } finally { $file.Dispose() }
} finally {
    $rng.Dispose()
}
Write-Output 'Created ignored local development configuration.'
