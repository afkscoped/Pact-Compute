# `pact` command-line client for the GPU platform (Windows PowerShell).
#   .\scripts\pact.ps1 login --server http://127.0.0.1:8765 -u admin [--admin]
#   .\scripts\pact.ps1 fleet --watch | top | submit resnet50-train --project vision --hours 2 | jobs | verify ID | twin run --wait
# Uses the project's .venv when present, otherwise `python` on PATH. Arguments are passed through unchanged.
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { $python = 'python' }
$env:PYTHONPATH = Join-Path $projectRoot 'backend'
& $python -m pact.platform.cli @args
exit $LASTEXITCODE
