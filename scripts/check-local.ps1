[CmdletBinding()]
param(
    [ValidateSet('all', 'backend', 'browser', 'benchmark')]
    [string]$Mode = 'all'
)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Error 'Install Node.js with npm before running checks.' -ErrorAction Continue
    exit 10
}
& node (Join-Path $PSScriptRoot 'check.mjs') $Mode
exit $LASTEXITCODE
