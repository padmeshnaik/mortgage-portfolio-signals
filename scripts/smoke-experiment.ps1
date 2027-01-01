param(
    [string]$BaseUrl = 'http://127.0.0.1:8000',
    [ValidateRange(5, 300)][int]$TimeoutSeconds = 120
)
$ErrorActionPreference = 'Stop'
$base = [Uri]$BaseUrl
if (-not $base.IsLoopback -or $base.Scheme -notin @('http','https')) {
    throw 'Use the loopback demo API.'
}
$origin = $base.GetLeftPart([UriPartial]::Authority)
$catalog = Invoke-RestMethod -Uri "$origin/api/catalog" -SessionVariable session -TimeoutSec 10
if ($catalog.mode -ne 'bounded_demo' -or !$catalog.default) {
    throw 'Bounded demo catalog unavailable.'
}
$headers = @{ 'Idempotency-Key' = [guid]::NewGuid().ToString('N') }
$body = ConvertTo-Json $catalog.default -Compress
$accepted = Invoke-RestMethod -Method Post -Uri "$origin/api/experiments" -WebSession $session -Headers $headers -ContentType 'application/json' -Body $body -TimeoutSec 10
if ($accepted.run_id -notmatch '^[a-f0-9]{32}$' -or
    $accepted.status_url -ne "/api/experiments/$($accepted.run_id)") {
    throw 'Invalid experiment response.'
}
$timer = [Diagnostics.Stopwatch]::StartNew()
while ($timer.Elapsed.TotalSeconds -lt $TimeoutSeconds) {
    $remaining = [Math]::Ceiling($TimeoutSeconds - $timer.Elapsed.TotalSeconds)
    $requestTimeout = [Math]::Max(1, [Math]::Min(10, [int]$remaining))
    $run = Invoke-RestMethod -Uri "$origin$($accepted.status_url)" -WebSession $session -TimeoutSec $requestTimeout
    if ($run.run_id -ne $accepted.run_id) { throw 'Status belongs to another run.' }
    switch ($run.status) {
        'completed' {
            $expected = @('count_rate','balance_rate','behind_balance','total_balance')
            if ($run.summaries.Count -ne 4 -or (Compare-Object $expected @($run.summaries.method))) {
                throw 'Expected four distinct method summaries.'
            }
            Write-Output "Completed run ID $($run.run_id)"
            return
        }
        'queued' { Start-Sleep -Milliseconds 500 }
        'running' { Start-Sleep -Milliseconds 500 }
        default { throw "Experiment $($accepted.run_id) ended with status $($run.status) $($run.failure)" }
    }
}
throw "Timed out waiting for $($accepted.run_id)"
