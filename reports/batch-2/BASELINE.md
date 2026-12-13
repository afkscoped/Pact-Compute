# Batch 2 baseline — 12 December 2026

Revision: `2d22e55dbee1751bf241279280e428979c8e3c7e`.
Branch: `nit-hesh-b-s/batch-2-real-gpu`, created from fetched `origin/main` with a clean working tree.

## Results

| Check | Result | Evidence |
|---|---|---|
| Backend, supplied Python 3.12 lock | PASS: 646 passed, 10 skipped, 0 failed, 160.60 s, exit 0 | `baseline-pytest.xml` |
| Frontend build | PASS: TypeScript, Tailwind and esbuild completed, exit 0 | Command output in task session |
| Frontend unit tests | PASS: 57 passed, 0 failed, exit 0 | Command output in task session |
| GPU inventory | PASS: GTX 1650, 4096 MiB, compute 7.5, driver 592.00; NVML; catalogue `gtx-1650` | `nvidia-smi` and agent doctor output |
| CUDA execution | BLOCKED at baseline: CUDA PyTorch installation running | No compute claim made |

Environment: native Windows, project-local CPython 3.12.16, Node v24.11.1, npm 11.6.2. Backend dependencies installed unchanged from `requirements-win-py312.lock.txt`; agent uses a separate environment following `deploy/agent/requirements-agent.txt`.

## Reproduce the backend baseline

From `pact-compute/`, with local loopback access (API tests need it):

```powershell
$env:PACT_DATABASE_URL='sqlite:///C:/Users/nithe/Pact-Compute/.local/batch-2/baseline3.db'
$env:PACT_STATE_DIR='C:/Users/nithe/Pact-Compute/.local/batch-2/baseline3-state'
$env:PYTHONPATH='backend'
$env:PYTHONUTF8='1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PACT_TEST_POSTGRES_URL=''
$env:PACT_CONTENTION_POSTGRES_URL=''
$env:PACT_LIVE_CARBON='0'
$env:PACT_ARTIFACT_BACKEND='local'
$env:PACT_DB_TLS='0'
$env:PYTHON_DOTENV_DISABLED='1'
$env:TEMP='C:/Users/nithe/Pact-Compute/.local/batch-2/temp3'
$env:TMP=$env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
.\.venv\Scripts\python.exe -u -m pytest -q -o faulthandler_timeout=60 --basetemp=C:/Users/nithe/Pact-Compute/.local/batch-2/pytest-baseline3 --junitxml=../reports/batch-2/baseline-pytest.xml
```

Use a new state/temp/report suffix for subsequent runs to preserve this evidence. Some tests replace the database URL with their own temporary **SQLite** fixtures. `config.py` and `db.py` were inspected before testing; dotenv was disabled and PostgreSQL opt-ins cleared. No Neon access or migrations were performed.

Two earlier sandbox runs stalled and were stopped; neither is counted. The completed run reports a FastAPI/Starlette TestClient deprecation warning and a Windows temporary SQLite cleanup PermissionError **after** the passing summary, with exit code 0. No product code was changed to obtain the baseline.

Frontend commands, from `pact-compute/frontend/`:

```powershell
npm.cmd ci --ignore-scripts --cache ../../.local/npm-cache
npm.cmd run build
npm.cmd test
```

## Initial local infrastructure

- Local API started on `127.0.0.1:8765`, backed by `.local/batch-2/server/pact.db`.
- API health returned 200. Authenticated admin created an isolated project in pool `campus` and enrolled the physical GPU with an Ed25519 identity. No simulated v2 nodes were seeded.
- Credentials and node keys remain in ignored local directories. No credential values were printed or included in this report.
- Tailscale was installed and signed in by the user during setup. Sanitized status: `BackendState=Running`, `SelfOnline=true`, one peer. Peer presence is **not** proof of authorized remote PACT access.
- Shared HTTPS service, invitations/MFA, cross-network access, real workload verification and two-GPU execution remain unverified.
