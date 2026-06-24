<#
  sse-check.ps1 — verify that /ask/stream delivers Server-Sent Events
  incrementally (live) rather than buffered all-at-once.

  Usage:
    .\scripts\sse-check.ps1
    .\scripts\sse-check.ps1 -BaseUrl http://localhost:8000 -User hr -Password hr123 `
        -Question "Compare parental leave in Poland versus the UK and explain why"

  Requires: curl.exe (bundled with Windows 10+), a reachable API (e.g. via
  kubectl port-forward svc/hr-hub-api 8000:80).
#>
param(
  [string]$BaseUrl  = "http://localhost:8000",
  [string]$User     = "hr",
  [string]$Password = "hr123",
  [string]$Question = "Compare parental leave in Poland versus the UK and explain why they differ"
)

$ErrorActionPreference = "Stop"

Write-Host "1) Logging in as '$User'..." -ForegroundColor Cyan
try {
  $login = Invoke-RestMethod -Method Post -Uri "$BaseUrl/auth/login" `
            -ContentType "application/json" `
            -Body (@{ username = $User; password = $Password } | ConvertTo-Json)
} catch {
  Write-Host "   Login failed: $($_.Exception.Message)" -ForegroundColor Red
  Write-Host "   Is the API reachable at $BaseUrl ? (kubectl port-forward svc/hr-hub-api 8000:80)" -ForegroundColor Yellow
  exit 1
}
$tok = $login.access_token
Write-Host "   OK (role: $($login.role))" -ForegroundColor Green

Write-Host "2) Streaming /ask/stream (watch the timestamps)..." -ForegroundColor Cyan
$body = (@{ question = $Question } | ConvertTo-Json -Compress)

# Timestamp every line as it arrives. With true streaming the early stages
# print quickly and there is a visible pause before 'generate'/'done'.
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$times = New-Object System.Collections.Generic.List[double]
$stages = New-Object System.Collections.Generic.List[string]

# --no-buffer (-N) makes curl flush each chunk immediately.
& curl.exe --no-buffer -N -s -X POST "$BaseUrl/ask/stream" `
    -H "Authorization: Bearer $tok" `
    -H "Content-Type: application/json" `
    -d $body |
  ForEach-Object {
    $line = $_
    if ($line -like "data:*") {
      $ms = [math]::Round($sw.Elapsed.TotalMilliseconds)
      $times.Add($ms)
      $json = $line.Substring(5).Trim()
      $stage = "?"
      try { $stage = (ConvertFrom-Json $json).stage } catch {}
      $stages.Add($stage)
      $tag = if ($stage -eq "generate") {
        try { " ($((ConvertFrom-Json $json).model))" } catch { "" }
      } else { "" }
      Write-Host ("   [{0,6} ms] {1}{2}" -f $ms, $stage, $tag) -ForegroundColor Gray
    }
  }

Write-Host "3) Verdict:" -ForegroundColor Cyan
if ($times.Count -lt 2) {
  Write-Host "   Only $($times.Count) event(s) seen — could not assess. Check the API logs." -ForegroundColor Yellow
  exit 2
}

# Spread of arrival times. If everything lands within a tiny window, it buffered.
$spread = $times[$times.Count - 1] - $times[0]
Write-Host ("   events: {0} | first->last spread: {1} ms" -f $times.Count, [math]::Round($spread))

if ($spread -ge 150) {
  Write-Host "   STREAMING ✓  events arrived incrementally over time." -ForegroundColor Green
  exit 0
} else {
  Write-Host "   BUFFERED ✗  all events arrived together (spread < 150 ms)." -ForegroundColor Red
  Write-Host "   Likely a proxy/ingress buffering text/event-stream, or compression" -ForegroundColor Yellow
  Write-Host "   middleware. On plain 'kubectl port-forward' this should stream." -ForegroundColor Yellow
  exit 3
}
