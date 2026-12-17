param([ValidateSet('independent','replay')][string]$ProfileName='independent', [switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path $PSScriptRoot -Parent)
$env:PACT_DEMO_PROFILE = $ProfileName
$env:PACT_OWNER_TEMP_C = $null
$env:PACT_ALLOW_PRIVATE_FILES = $null
$port = if ($ProfileName -eq 'independent') { 8771 } else { 8773 }
$python = '.\.venv-demo\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = '.\.venv\Scripts\python.exe' }
if (!(Test-Path $python) -or !(Test-Path frontend/dist/index.html)) {
    throw 'Prepare this laptop once while connected using pact-demo.cmd option 8.'
}
& $python scripts/demo.py --no-browser --no-gpu
if ($LASTEXITCODE) { throw 'Demo startup failed. Check the selected profile before retrying.' }
$url = "http://127.0.0.1:$port"
$health = Invoke-RestMethod "$url/api/health" -MaximumRedirection 0 -TimeoutSec 15
if ($health.demo_profile -ne $ProfileName -or $health.status -ne 'ok') { throw 'Unexpected local profile.' }
if ($CheckOnly) {
    & $python scripts/demo.py --validate --no-browser --no-gpu
    exit $LASTEXITCODE
}
$accounts = @(
    @('admin','Operations and research','local','admin_password'),
    @('priya','Consumer','platform','priya'),
    @('demo-producer','Producer','market','demo-producer'),
    @('demo-consumer','Consumer','market','demo-consumer'),
    @('demo-reviewer','Operations and research','market','demo-reviewer')
)
Write-Host "Simulation only. On the console choose Demo walkthrough in the top banner."
Write-Host "Use one profile at a time per browser. Opening sign-in signs out the prior local user."
while ($true) {
    Write-Host '[1] admin  [2] priya  [3] demo-producer  [4] demo-consumer  [5] demo-reviewer'
    $choice = Read-Host 'Choose a role to open sign-in and copy its LOCAL password (Enter to quit)'
    if (!$choice) { break }
    if ($choice -notmatch '^[1-5]$') { continue }
    $name,$workspace,$file,$field = $accounts[([int]$choice - 1)]
    $record = Get-Content -Raw -LiteralPath ".local\$ProfileName\$file-credentials.json" | ConvertFrom-Json
    $value = $record.$field
    if (!$value) { throw 'Missing local demo account.' }
    Write-Host "Workspace = $workspace   Username = $name   Paste in Password only."
    Start-Process -FilePath "$url/?start=sign-in"
    try {
        Set-Clipboard -Value $value
        Read-Host 'After pasting press Enter here to clear the current clipboard' | Out-Null
    } finally {
        if ((Get-Clipboard -Raw) -ceq $value) { Set-Clipboard -Value '' }
        $value = $record = $null
    }
}
