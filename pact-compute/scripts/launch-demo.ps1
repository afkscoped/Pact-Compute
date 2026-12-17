param([string]$Choice, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
if (-not $Choice) {
    Write-Host @"
PACT Compute
[1] Independent local demo
[2] Shared cluster server
[3] Join existing shared cluster
[4] Offline evidence and replay
[5] System diagnostics
[6] Stop local demo services
[7] Archive and reset an isolated profile
[8] Prepare dependencies for offline use
[9] Check a running independent or replay demo
"@
    $Choice = Read-Host 'Choose 1 to 9'
}
if ($Choice -eq '3') {
    $url = (Read-Host 'Private Tailscale HTTPS origin').Trim().TrimEnd('/')
    if ($url -notmatch '^https://[a-z0-9-]+\.([a-z0-9-]+\.)+ts\.net$') { throw 'Enter a private HTTPS origin without a path.' }
    $health = Invoke-RestMethod -Uri "$url/api/health" -MaximumRedirection 0 -TimeoutSec 8
    if ($health.status -ne 'ok') { throw 'Health check failed.' }
    if (-not $NoBrowser) { Start-Process -FilePath "$url/?start=sign-in" }
    exit 0
}
$python = '.\.venv-demo\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = '.\.venv\Scripts\python.exe' }
$ready = (Test-Path $python) -and (Test-Path frontend/dist/index.html)
if ($ready -and $Choice -in '1','2','4') {
    & $python -c 'import psutil, sqlalchemy, httpx, uvicorn, fastapi, numpy' 2>$null
    $ready = $LASTEXITCODE -eq 0
    if (-not $ready -and $Choice -eq '4') { throw 'Offline dependencies incomplete. Use option 8 while connected.' }
}
if ($Choice -eq '5') {
    Write-Host "Built console and local environment present: $ready"
    foreach ($tool in 'python','npm.cmd','nvidia-smi','tailscale','kubectl','docker') {
        Write-Host "$tool available:" ([bool](Get-Command $tool -ErrorAction SilentlyContinue))
    }
    if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { & nvidia-smi --query-gpu=name,memory.free,temperature.gpu,driver_version --format=csv }
    if (Test-Path $python) { & $python -m pip check }
    if (-not $PSBoundParameters.ContainsKey('Choice')) { Read-Host 'Press Enter to close' }
    exit 0
}
if ($Choice -eq '8' -or ($Choice -in '1','2' -and -not $ready)) {
    & "$PSScriptRoot\demo.ps1" -PrepareOnly
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    if ($Choice -eq '8') { exit 0 }
    $python = '.\.venv-demo\Scripts\python.exe'
}
if (-not (Test-Path $python)) { throw 'Run option 8 before disconnecting.' }
if ($Choice -eq '9') {
    $profile = Read-Host 'Running profile (independent or replay)'
    if ($profile -cnotin 'independent','replay') { throw 'Local validation only.' }
    $env:PACT_DEMO_PROFILE = $profile
    & $python scripts/demo.py --validate --no-browser --no-gpu
    $result = $LASTEXITCODE
    if (-not $result) { Read-Host 'Press Enter to close' }
    exit $result
}
if ($Choice -in '6','7') {
    $profile = Read-Host 'Profile to stop (independent, replay or shared)'
    if ($profile -cnotin 'independent','replay','shared') { throw 'Unknown profile.' }
    if ($profile -eq 'shared') {
        if ($Choice -eq '7') { throw 'Shared reset is disabled.' }
        if ((Read-Host 'Type DRAINED after checking all leases and stopping dispatch') -cne 'DRAINED') { exit 1 }
    }
    $env:PACT_DEMO_PROFILE = $profile
    & $python scripts/demo.py --stop
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    if ($Choice -eq '7' -and (Test-Path ".local\$profile")) {
        $folder = Get-Item -LiteralPath ".local\$profile"
        if (($folder.Attributes -band [IO.FileAttributes]::ReparsePoint) -or ((Get-Item .local).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Cannot archive a linked profile.' }
        $archive = "$profile-archive-" + (Get-Date -Format yyyyMMdd-HHmmss)
        Rename-Item -LiteralPath $folder.FullName -NewName $archive
        Write-Host "Saved .local\$archive. Next startup creates a fresh profile."
    }
    exit 0
}
if ($Choice -notin '1','2','4') { throw 'Invalid choice.' }
if (-not (Test-Path frontend/dist/index.html)) { throw 'Run option 8 before offline use.' }
$env:PACT_DEMO_PROFILE = @{'1'='independent'; '2'='shared'; '4'='replay'}[$Choice]
$env:PACT_EXTRA_ORIGINS = ''
$env:PACT_OWNER_TEMP_C = ''
$arguments = @('scripts/demo.py')
if ($NoBrowser) { $arguments += '--no-browser' }
if ($Choice -eq '1' -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) {
    $gpu = @(& nvidia-smi --query-gpu=name --format=csv,noheader)
    Write-Host "Local GPU: $gpu"
    if ($LASTEXITCODE -eq 0 -and $gpu.Count -eq 1 -and $gpu[0] -match 'RTX (4050|3060)') {
        $limit = Read-Host 'Enter owner-approved stop temperature in C for exclusive local inference, or Enter for simulation only'
        if ($limit -match '^[1-9][0-9]$') { $env:PACT_OWNER_TEMP_C = $limit }
    }
}
if (-not $env:PACT_OWNER_TEMP_C) { $arguments += '--no-gpu' }
& $python @arguments
exit $LASTEXITCODE
