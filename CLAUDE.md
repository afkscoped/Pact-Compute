# CLAUDE.md — PACT-Compute

**Status 12 December 2026 (read first):** the GPU allocation platform 2.0 (`pact-compute/backend/pact/platform/`, `/api/v2`, migration 0009, live-verified Kubernetes backend) is merged into `main` (PR #7). The current handoff, run instructions (incl. Docker/Kubernetes) and task board are in the top section of HANDOFF.md; a prompt for teammates' coding agents is in TEAMMATE_MASTER_PROMPT.md. Current test baseline (fresh clone, Python 3.12, 12 December 2026): 596 backend passed / 10 skipped (5 of the skips are the opt-in PostgreSQL tests, 1 needs torch), 41 frontend tests.

History: the November release-candidate reports are in reports/release-candidate and reports/final-validation; their totals are historical. The old `sasha-work` branch no longer exists. Use fresh isolated databases and preserve private env files. Do not regenerate old evidence against changed source.

Private GPU exchange: React+TS frontend, FastAPI backend, SQLAlchemy/Alembic (PostgreSQL or SQLite), research worker, native GPU runner, research experiments.

## Layout
- Project lives in `pact-compute/` (run ALL project commands from there). Plan/handoff copies `PACT-Compute_*.md`, `HANDOFF.md`, `DEPLOYMENT.md`, `BACKUP_RESTORE.md`, `Dockerfile` and `deploy/entrypoint.sh` are at the repo root and committed. Sasha's machine also has a git-excluded `docs/` folder; a fresh clone does not.
- `pact-compute/backend/pact/` API (`api.py`, `market_api.py`), DB (`db.py`), live ops (`live.py`, `runner.py`), research (`research.py`, ...), `config.py`.
- `pact-compute/backend/pact/platform/` the v2 GPU platform (`/api/v2`, `p_*` tables). Every `/api/v2` route must be listed in `tests/v2_policy.py`.
- `pact-compute/backend/migrations/` Alembic (0001-0009; `alembic upgrade head`). On SQLite the API also runs `create_all` at startup; PostgreSQL relies on the migrations only, so a model change always needs a migration (`alembic check` must stay clean). `pact-compute/frontend/` React console (esbuild). `pact-compute/tests/` pytest. `pact-compute/scripts/start.ps1|stop.ps1`.
- `PACT-Compute-data-preflight/` (repo root) = hashed source datasets; `.gitattributes` marks it `-text` (CRLF conversion breaks manifest SHA-256).
- Secrets: `pact-compute/.env` (gitignored; Neon PostgreSQL + Groq). `.local/` holds runtime state (ignored).

## Commands that worked (Windows, Python 3.12 as in CI, Node 25, from `pact-compute/`)
Clone to a SHORT path outside OneDrive (e.g. `C:/Users/<you>/pf`): under a deep path pip silently drops files (`moto/utilities`), and OneDrive syncing `.venv`/`node_modules` locks files.
```powershell
uv python install 3.12; uv venv --python 3.12 .venv   # per-user Python, no system install; plain `py -3.12 -m venv .venv` also works
uv pip install --python .venv\Scripts\python.exe -r requirements-win-py312.lock.txt   # CI's lock; includes pytest/moto
# Tests (SQLite; always override DB url in the command, never in .env)
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact_test.db'  # any writable path outside the repo; C:/Temp may not exist
& .\.venv\Scripts\python.exe -m pytest -q   # if the sandbox blocks %TEMP%\pytest-of-*, add --basetemp=<writable dir>
# Frontend
cd frontend; npm.cmd ci; npm.cmd run build   # tsc --noEmit + esbuild -> frontend/dist
# Run API on loopback
$env:PYTHONPATH='backend'; & .\.venv\Scripts\python.exe -m uvicorn pact.api:app --host 127.0.0.1 --port 8765   # GET /api/health
```
A `PermissionError` traceback printed after the pytest summary is Windows temp-file cleanup and harmless; read the `N passed` line.

**Local PostgreSQL without Docker or a system install** (for migrations and the opt-in `tests/postgres`): put `pgserver` in a separate venv outside the repo, start a server with `pgserver.get_server('<data dir>', cleanup_mode=None)` (it prints a `postgresql://postgres:@127.0.0.1:<port>/postgres` URI and keeps running), create a database named `pact_validation_<x>`, then with `PACT_DATABASE_URL` and `PACT_TEST_POSTGRES_URL` set to `postgresql+pg8000://postgres@127.0.0.1:<port>/pact_validation_<x>` and `PACT_DB_TLS=0`: `alembic upgrade head`, `alembic check`, `pytest tests/postgres`. Verified 12 Dec 2026 on PostgreSQL 16.2: migrations clean, downgrade/upgrade of 0009 clean, 5 PostgreSQL tests pass. `tests/postgres` rewrites the committed `reports/final-validation/contention-postgres.json`; `git restore` it, don't commit it.

Sign-in: `/api/v1/session` (console) and `/api/v2/auth/login` (CLI, platform) both go through `platform/identity.login` (lock after 5 failures, suspension, MFA) and issue the same cookie. Keep them on that one function. Known difference: v2 always uses the member's home workspace; a v1 workspace switch (`/api/v1/session/workspace`) is not seen by `/api/v2` (see HANDOFF.md known issues).
Full launcher: `.\scripts\start.ps1 [-NoGpu] [-SkipImport]`, stop with `.\scripts\stop.ps1`.

## Conventions
- Smallest correct change following existing patterns; add/update tests; commit often; update HANDOFF.md.
- Work on a feature branch per task (HANDOFF.md section 2; the old `sasha-work` branch no longer exists). Never push to main/force-push/rewrite history.

## Working rules
(Additions to Conventions above and Safety rules below, which still apply.)
- Work only on `sasha/` branches, never on `main`. Never push unless told to.
- Read the code, its callers and its tests before changing anything. Match existing patterns.
- Get a test baseline first. Every behaviour change gets a test; a bug fix gets a failing test first.
- Keep changes in scope. No unrelated refactors.
- Before each commit: full backend suite, frontend build and `npm.cmd test`, and `git diff --stat` to check only intended files changed. Restore any evidence file changed by accident (e.g. `reports/final-validation/contention-postgres.json`).
- For each task, tick HANDOFF.md section 4 and add a dated progress-log line.
- After each task, report what changed, the test counts before and after, and anything risky.

## Safety rules
- Never print/log/commit `.env` values or dump env vars. Don't read `.local/`, `*.db`, `local-credentials.json`, `market-credentials.json` beyond need. Use placeholders in docs.
- The PostgreSQL in `.env` is a teammate's real DB: no drop/truncate/reset/downgrade/destructive tests. `alembic upgrade head` only if needed. Tell the user before any deliberate real-DB smoke check.
- No paid resources, no huge datasets (Alibaba v2026, Borg), no system-wide installs. No `rm -rf`, `git reset --hard`, `git clean`, or deleting outside task scope without asking.
- Research numbers must be reproduced before being quoted as verified.

## Ownership / instructions
- Sasha: no assigned module; does highest-value work from plan backlog + handoff "Work remaining", makes app run end-to-end on the configured PostgreSQL, then works out and does deployment. Hands over to Nithesh.
- Previous member: .env exists locally (not pushed) and must be shared privately; it was never tested by him; app may need extra services/apps to deploy.
