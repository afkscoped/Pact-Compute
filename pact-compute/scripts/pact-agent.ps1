# PACT node agent (Windows, native). Same as `python -m pact.platform.agent ...` with the backend on PYTHONPATH.
#   .\scripts\pact-agent.ps1 doctor | enroll --server URL --token enroll_... | run | benchmark | reclaim on|off | status
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $projectRoot '.venv-agent\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = Join-Path $projectRoot '.venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
$env:PYTHONPATH = Join-Path $projectRoot 'backend'
& $python -m pact.platform.agent @args
exit $LASTEXITCODE
