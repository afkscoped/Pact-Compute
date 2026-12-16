# HANDOFF — Teammate B (goes SECOND): your GPU, deployment as code, cluster builder, browser tests, scale simulation

> **Update 16 December 2026: you now go FIRST.** Teammate A is unavailable for now. Start with [`TEAMMATE_B_START.md`](TEAMMATE_B_START.md): the new order, what still waits for A (only the two-node L6 check, moved to the end), the files to read and a ready prompt for your coding agent. A's batch 2 is already in `main`, so you can start coding now. This file is still your full task spec.

Written 12 December 2026 by the repo owner. Your name: `<fill in>`. Your GitHub user: `<fill in>`.

**Do not start coding until Teammate A's pull request ("Batch 2: real GPUs, G1–G3, R2, R3") is merged into `main`.** Their batch changes the agent, verification and workload templates; starting before that means painful merge conflicts. While you wait you *can* do section 1 (setup) and section 2.1–2.3 (link your GPU on a local server) — those don't change code.

How you know you can start: Teammate A or the owner tells you "batch 2 merged at commit `<sha>`", and `git log origin/main --oneline -5` shows it.

Your batch, in this order:

| # | Task | What it gives the project |
|---|---|---|
| 1 | **R1 (your node)** Link your real GPU + the **two-node R3 check** with Teammate A's node | A real second node; L6 re-execution proven across two real GPUs |
| 2 | **H3** `docker compose up` deployment (API + PostgreSQL + optional MinIO) | One-command start on any machine; the base for the team hub |
| 3 | **H6 (live)** Run Prometheus + Grafana against the platform | The existing monitoring config proven on a live stack |
| 4 | **U4** Cluster builder page | Admins build pools / slicing / quotas visually, preview YAML, apply |
| 5 | **U6** Playwright flow per role + axe accessibility + help rewrite | The redesigned console is tested end to end and accessible |
| 6 | **H7** Helm chart for the platform | The platform itself deployable on Kubernetes |
| 7 | **S1** Replay the openb trace into KWOK at 100–500 fake nodes through KAI | Scale evidence on the real KAI Scheduler |
| 8 | **S2** Embedded twin vs real KAI on the same trace | A results table for the report |

If you use a coding agent, **section 12 is the master prompt**: paste it as the first message. Read this file yourself first; you approve downloads and run your GPU.

---

## START HERE: read these files, in this order (≈2 hours)

All paths from the repository root, **on the updated `main` after batch 2 is merged**. Read 1–5 fully; 6–11 only the parts named.

| # | File | Read | Why |
|---|---|---|---|
| 1 | `HANDOFF_TEAMMATE_B.md` (this file) | all | Your tasks, designs, tests, hand-over and master prompt |
| 2 | `CLAUDE.md` | all | Project rules (branches, secrets, database, Docker, installs) and the Windows commands that work |
| 3 | `TEAM_HANDOFF.md` | all | How the three of us and three GPUs fit together, every credential (section 3 is the list your compose/Helm files must take as variables), task order |
| 4 | Teammate A's merged PR description and their lines in `HANDOFF.md` §6 progress log | all | What batch 2 changed (agent, verification L6, health checks), their measured numbers, what they left for you (the two-node L6 check) |
| 5 | `HANDOFF_TEAMMATE_A.md` | §5 (R3 design) and the "Questions you might have" section | So you know how L6 should behave when you test it across two GPUs |
| 6 | `HANDOFF.md` | the section **"PACT-Compute 2.0 GPU platform: teammate handoff"** §1, §2, §3 (all, especially §3.3 local run and §3.4 Kubernetes on Docker Desktop), §4 rows H3, H6, H7, U4, U6, S1, S2, §5 pitfalls. **Skip** everything from "PACT-Campus — 5 December 2026" down (history) | Current state, how to run, the task board you tick |
| 7 | `DEPLOYMENT.md`, `BACKUP_RESTORE.md`, root `Dockerfile`, `deploy/entrypoint.sh` | all (short) | What deployment exists today; compose and Helm build on the same image and entrypoint |
| 8 | `pact-compute/deploy/k8s/README.md`, `pact-compute/deploy/k8s/dev-cluster.ps1`, `pact-compute/deploy/monitoring/README.md` | all | The dev cluster (KAI, KWOK, fake GPUs, `-Monitoring`) and the monitoring assets you run live |
| 9 | `PACT-Compute_Redesign_Plan.md` | §2.1 Run:ai and KAI, §2.2 Nagios, §4 architecture, §5.2 inventory, slicing and virtual clusters, §5.4 quotas and scheduler, §8 digital twin, §9 hybrid federation, §12 console redesign | The designs behind U4, H7, S1, S2 |
| 10 | `PACT-Compute_Plan_v3.md` | §3 audit against the brief, §4 UI redesign (the agreed look), §5 work plan | What the mentors asked for; the console direction your U4/U6 must follow |
| 11 | Code, in this order (paths under `pact-compute/`) | `frontend/src/workspaces.ts`, `main.tsx` (routes, lazy pages), `control.tsx`, `ui/kit.tsx`, `v2.ts`, `help/content.ts`, `frontend/playwright.config.ts`, `frontend/e2e/roles.spec.ts`; backend `platform/api.py` (k8s, nodes, settings, queue routes), `platform/k8s/manifests.py`, `platform/catalog.py` (MIG profiles), `platform/twin/traces.py`, `scripts/platform_demo.py`; tests `tests/test_monitoring_assets.py`, `tests/test_platform_k8s.py`, `frontend/test/workspaces.test.ts` | Everything you change or copy patterns from |

You do **not** need: `.env` (your batch never uses the shared database), the `campus` research code, the older marketplace (`/api/v1`) code, `PACT-Compute_Industry_Roadmap.md`.

---

## What the mentors asked for, and where your tasks fit

The project brief (the owner's prompt to the planning session on 11 Dec 2026, summarised) and what your batch must show for it:

| Brief item | Status before you | Your part | What you must be able to demo when done |
|---|---|---|---|
| "Use teammates' GPUs on a hosted server, from remote locations" | Agent works on one real GPU (batch 2) | **Task 1** | Your GPU joined, plus Teammate A's: two real GPUs on one server |
| "Novelty: not a copy of Run:ai" (verified compute) | L6 built in batch 2, maybe only unit-tested across nodes | **Task 1** | A real re-execution across two real GPUs with its measured difference |
| "Option to slice the GPUs or construct clusters" | Slicing and pools exist only as API/CLI/settings | **U4** | An admin builds a pool with a slicing layout and quotas in the console, previews the Kubernetes YAML and applies it; a job runs on it |
| "Look into NVIDIA Run:ai and emulate most of its functionality" | Real KAI verified on a handful of fake nodes | **S1, H7, S2** | KAI scheduling a real-trace replay on 100–500 nodes; the platform itself installed by Helm; a table comparing our embedded scheduler with KAI |
| "Simulation from datasets, preferably real time" | Twin replays openb offline | **S1, S2** | openb replayed in (compressed) real time into the cluster, with reproducible seeds and a results report |
| "Look into Nagios / servers.com bare metal: a proper operator platform" | Monitoring config exists, never run live; deploy only via a single Dockerfile | **H6, H3** | Prometheus scraping, Grafana dashboard live; `docker compose up` brings the whole platform up on a fresh machine |
| "Must be for all types of users: admins, consumers, producers" | Role workspaces built (redesign), not tested end to end | **U6** | One passing browser test per role (admin, researcher, GPU owner, auditor) |
| "Production grade, readily usable by industry" | No browser tests on the new console, no accessibility check | **U6, H3, H7** | Zero serious/critical axe violations in both themes; deploy-as-code with health checks, no secrets in files |
| "Real-time integration to the finest details" | Live stream + ticker exist | **U4, U6** | The builder shows live node status; the e2e test proves the live ticker updates without reload |

If something doesn't serve one of these rows, it isn't your batch.

---

## Questions you might have (already answered)

**Can I start before Teammate A's PR is merged?** Only sections 1 and 2.1–2.3 (setup, link your GPU on a local server). No code. If batch 2 is taking long, ask the owner — don't branch off Teammate A's unmerged branch.

**Do I need to run the database migration or touch the Neon database?** No. Tests use SQLite; compose and Helm use their **own** local PostgreSQL container. **Decision (12 Dec 2026): the team hub's database is the PostgreSQL in your compose file** (Neon is optional and not used), so the compose `db` service is production data: persistent named volume, no published port, password only from `compose.env`, and document backup/restore with `pg_dump` in `BACKUP_RESTORE.md`. Never use the Neon URL from `.env`.

**Do I deploy the team hub?** No, the owner does (H2). Your compose file (H3) is what the owner will use to run it, including its database, so make it production-ready: health checks, loopback ports by default, secrets only from an env file, persistent volumes, documented upgrade.

**Do I need a cloud Kubernetes cluster?** No. Everything Kubernetes runs on the Docker Desktop dev cluster (`deploy/k8s/dev-cluster.ps1`). No paid services.

**Do I need my GPU for anything except task 1?** No. U4, S1, S2, H7 use simulated nodes (KWOK + fake GPUs), labelled simulated.

**What do I need from the owner, and when?**
| Item | When | If it isn't ready |
|---|---|---|
| Batch 2 merged into `main` | before coding | Wait; set up and link your GPU locally meanwhile |
| From **Teammate A** (tailnet admin): Tailscale invite, the interim server address, your account there, a join token | task 1, step 2.4 | Do the two-node check on Teammate A's or your own server over Tailscale (both GPUs must be on one server); if neither works, record it as blocked in the PR and continue with H3 |
| Teammate A's node online at the same time as yours | task 1, step 2.4 | Agree a time with Teammate A |
| Nothing else | — | Docker images, Playwright (installed Edge) and helm (via the dev-cluster container) need no accounts |

**Is the console design decided?** Yes. U1 is agreed and built: four role workspaces, dark-first with one blue accent, shared kit `frontend/src/ui/kit.tsx`. U4 is a new page in the **Control** workspace (`/control/builder`) in the style of `control.tsx`; don't restyle existing pages.

**Which other decisions are already made?** Compose: API + PostgreSQL by default, MinIO under profile `storage`, Prometheus/Grafana under profile `monitoring`, ports on `127.0.0.1`, secrets via `deploy/compose.env` (gitignored). Helm: separate controller Deployment with exactly 1 replica, API replicas with `PACT_CONTROLLER=0`, migration as a pre-install/pre-upgrade Job, secrets only via `existingSecret`. U6: Playwright on installed Edge, axe tags wcag2a/aa/21aa/22aa, fail on serious/critical. S1: start at 100 nodes, go up only while Docker stays responsive.

**Which decisions are mine?** Service and value names, the replay speed-up factor, how many nodes your machine handles, test structure, UI wording. Log each as `DECISION (needs review):` in the HANDOFF.md progress log with the alternative and why. Ask the owner before: new backend behaviour beyond the small routes U4 needs, schema changes, exposing ports beyond loopback, raising Docker Desktop's resource limits.

**Who does the other tasks?** Owner: R5, G4, H4, H1, H2, H5, merging, remaining redesign bits (verification chips, entity drawer, error boundary). Teammate A: done in batch 2. W1 is unassigned. Don't do these in your branch.

**I found a bug in batch 2.** Tell Teammate A and the owner. Fix it in your branch only if it blocks you, as a separate commit with a test, explained in the PR.

**Docker Desktop struggles at 250–500 KWOK nodes.** Stop at the largest size that runs cleanly and report it as a result with `docker stats` numbers. Don't raise resource limits without asking.

**Old e2e specs fail because the UI changed.** Update them to the new console (or remove a spec only if its whole flow no longer exists) and list each change in the PR.

**Tests fail on a clean `main` before I change anything.** Stop, write down the failures and tell the owner and Teammate A.

**Who reviews and merges?** The owner. One PR for the batch; you may push a draft PR early for backup. Never merge yourself, never push to `main`.

**What counts as done?** Every box in section 10 checked, every row in the brief table above demonstrable, and a PR the owner can reproduce from its description.

**Secrets:** none in this file. `<angle brackets>` are placeholders. Never paste a real password, token, `.env` value, join token or kubeconfig into git, a PR, chat, a screenshot or an AI prompt.

---

## 0. What the project is (2 minutes)

PACT-Compute is an admin-operated GPU allocation platform for a small team, modelled on NVIDIA Run:ai:
* **Admins** give projects GPU grants, quotas and credit budgets. **Researchers** request GPUs (whole, fractions, MIG slices, gangs). **GPU owners** (us three) run an **agent** on their PCs that connects out to the server and runs the scheduled work.
* Every 10 s of use is metered and charged in credits only if **verified** (L1 passport, L2 GEMM challenge, L3 physics, L4 fingerprint, L5 signed receipts, L6 spot re-execution — L6 added by Teammate A in batch 2).
* Scheduling runs in one of two backends: the **embedded** Python scheduler with KAI semantics, or **Kubernetes** with the real **KAI Scheduler** (Run:ai's open-source engine). A dev cluster (k3s + KAI + KWOK fake nodes + fake-gpu-operator) runs inside Docker Desktop with one script.
* A **digital twin** replays the Alibaba **openb** GPU trace (data committed in `PACT-Compute-data-preflight/`, hashed — never re-save those files).

Code map (all under `pact-compute/` unless noted):
* `backend/pact/platform/` — `/api/v2`. For you: `api.py` (routes; `/k8s/manifests`, `/k8s/status`, `/k8s/fake-gpu-values`, `/nodes/simulated`, settings, queues/quotas, `/metrics`), `k8s/` (manifests, sync to the cluster), `twin/` (`traces.py: sample_openb`, the event simulator), `scheduler.py`, `inventory.py`, `settings.py`, `monitoring.py`.
* `backend/pact/api.py` (app, `/api/health` incl. `migrations` state), `backend/pact/service.py` (runs API + worker), `backend/migrations/` (Alembic, head 0009 or 0010 after batch 2).
* Repo root: `Dockerfile` (multi-stage: builds the console, then Python 3.12 runtime; `HEALTHCHECK` on `/api/health`), `deploy/entrypoint.sh` (runs `alembic upgrade head` unless `PACT_RUN_MIGRATIONS=0`, `pact.cli init`, dataset import, then `pact.service`).
* `deploy/k8s/` — `dev-cluster.ps1|.sh` (builds the dev cluster; `-Monitoring` adds kube-prometheus-stack; `-GpuValues` refreshes fake GPUs; `-Delete` removes it), `platform-rbac.yaml`, `Dockerfile.workloads`, `README.md`.
* `deploy/monitoring/` — `prometheus.yml` (scrapes `/api/v2/metrics` with a read-only auditor token from a file), `grafana-pact-gpus.json` (10 panels), `README.md`.
* `frontend/` — React console. Workspaces in `src/workspaces.ts` (Compute / Machines / Control / Lab), pages `compute.tsx`, `machines.tsx`, `control.tsx`, `lab.tsx`, older `platform.tsx`; kit `src/ui/kit.tsx`; data layer `src/v2.ts` (`useV2(path, pollMs, topics)`, `act()`); help `src/help/content.ts` (a test requires a help entry for every `<Page>`/`<Panel>` title). Playwright is already configured: `playwright.config.ts` (uses the installed **Microsoft Edge**, `channel: 'msedge'`, so no browser download), specs in `e2e/`, `@axe-core/playwright` installed, script `npm.cmd run test:e2e`.
* `tests/` — pytest; `tests/v2_policy.py` is the authorization matrix (every `/api/v2` route listed with its roles).

Rules (from `CLAUDE.md`, read it): own branch only, never push to `main`, never force-push / rewrite history / `git reset --hard` / `git clean`; tests on SQLite with the URL in the command; never touch the Neon database in `.env`; no paid services, no system-wide installs (Docker Desktop is allowed for this project), no huge datasets (Alibaba v2026, Borg); never quote a number you didn't reproduce; simulated stays labelled `simulated`; don't touch Docker containers/volumes the project didn't create.

---

## 1. Get the code and a green baseline (~20 min)

Prerequisites: Windows 10/11 (or Linux/WSL2), Git, Python 3.12 (`uv python install 3.12` or a per-user install), Node 22+, Docker Desktop 4.x (for tasks 2, 3, 6, 7, 8), Microsoft Edge (for Playwright), an NVIDIA GPU with a recent driver.

Clone to a **short path outside OneDrive**:
```powershell
git clone https://github.com/afkscoped/Pact-Compute.git C:\pf
cd C:\pf
git switch main
git pull
git log --oneline -5      # must show Teammate A's batch-2 merge before you start coding
cd pact-compute
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock.txt
cd frontend; npm.cmd ci; npm.cmd run build; cd ..
```
Baseline:
```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact_test.db'
.\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<you>/pt
cd frontend; npm.cmd test; cd ..
```
Before batch 2 it was about 647 passed / 9–10 skipped and 57 frontend tests; after batch 2 it is higher — **use the numbers Teammate A put in their PR / HANDOFF.md progress log** and check you get the same. Write your exact numbers down as your baseline. A `PermissionError` after the pytest summary is harmless.

Create your branch **from the updated `main`**:
```powershell
git switch -c <yourname>/batch-3-deploy-ui-sim
```

---

## 2. Link your GPU, then the two-node R3 check (task 1)

### 2.1 Driver
`nvidia-smi` must list your GPU and a driver. CUDA 12.8 wheels need driver ≥ 570 (else use `cu126` below). WSL2: Windows driver only.

### 2.2 Agent environment (CUDA PyTorch ≈3 GB — your download, your call)
```powershell
cd C:\pf\pact-compute
py -3.12 -m venv .venv-agent
.\.venv-agent\Scripts\python.exe -m pip install --upgrade pip
.\.venv-agent\Scripts\python.exe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
.\.venv-agent\Scripts\python.exe -m pip install -r deploy\agent\requirements-agent.txt
.\scripts\pact-agent.ps1 doctor
```
`doctor` must show your GPU with a catalogue id, driver, CUDA, `CUDA available: True`. After batch 2 it also shows the new health checks (G2). Laptop: *Best performance* power mode, no sleep when plugged in.

### 2.3 Local loop (server on your PC, SQLite) — works without anyone else
Terminal 1:
```powershell
cd C:\pf\pact-compute
$env:PACT_STATE_DIR='C:/Users/<you>/pact-state'
$env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact-state/pact.db'
$env:PACT_URL='http://127.0.0.1:8765'
$env:PYTHONPATH='backend'
$env:PACT_ADMIN_PASSWORD='<choose a local-only admin password>'
.\.venv\Scripts\python.exe -m uvicorn pact.api:app --host 127.0.0.1 --port 8765
```
Terminal 2:
```powershell
cd C:\pf\pact-compute
.\scripts\pact.ps1 login --server http://127.0.0.1:8765 -u admin --admin
.\scripts\pact.ps1 nodes enroll <yourname>-pc --name "<Your name>'s PC" --pool campus
$env:PACT_ADMIN_PASSWORD='<same>'; .\.venv\Scripts\python.exe scripts\platform_demo.py --server http://127.0.0.1:8765   # demo org, projects, grants (+ simulated GPUs in other pools)
```
Terminal 3:
```powershell
cd C:\pf\pact-compute
.\scripts\pact-agent.ps1 enroll --server http://127.0.0.1:8765 --token <enroll_token>
.\scripts\pact-agent.ps1 benchmark
.\scripts\pact-agent.ps1 run
```
Open `http://127.0.0.1:8765` (exactly that origin, not `localhost`) → *Machines → My GPUs* / *Control room*: your node is *ready*. Make sure a project has a grant on pool `campus` (*Control → Allocations*), then:
```powershell
.\scripts\pact.ps1 projects
.\scripts\pact.ps1 submit gemm-burn --project <project-id> --pool campus
.\scripts\pact.ps1 jobs
.\scripts\pact.ps1 verify <job-id>          # L1–L5 verified
```
Also run `embeddings` (or `resnet50-train` if ≥ 4 GB VRAM) and the reclaim test (`.\scripts\pact-agent.ps1 reclaim on` during a job → job checkpoints and waits; `reclaim off` → resumes). Record GPU model, VRAM, driver, CUDA, PyTorch, OS and each result in the HANDOFF.md progress log. Node key lives in `%USERPROFILE%\.pact-agent\` — never commit or copy it.

### 2.4 The team hub, and the two-node R3 check
Two real GPUs must be enrolled on **the same server** for this. Normally that is **Teammate A's interim shared server** (Teammate A created the team's Tailscale tailnet in batch 2 and sends you, privately: the tailnet invite → install Tailscale, sign in with your own account; the address `https://<teammateA>-pc.<tailnet>.ts.net`; your PACT account with a temporary password → change it + enrol MFA; a single-use join token), or the owner's permanent hub `https://pact-hub.<tailnet>.ts.net` once it exists, or, if the hub isn't up yet, Teammate A's or your local server reached over Tailscale (the server must then listen on the Tailscale address and `PACT_URL` must be that address).

Use a separate agent home for the shared server so your local identity stays:
```powershell
$env:PACT_AGENT_HOME="$HOME\.pact-agent-shared"
.\scripts\pact-agent.ps1 enroll --server https://<shared-server>.<tailnet>.ts.net --token <enroll_token>
.\scripts\pact-agent.ps1 benchmark
.\scripts\pact-agent.ps1 run
```
Never run two agents for the same GPU against one server (R4 sybil detection blocks the duplicate).

**R3 check (with the admin, on the shared server):**
1. Admin: `pact settings set verification reexecution_base_rate=1.0` (every eligible job is re-executed).
2. Submit `gemm-burn` so it lands on Teammate A's node (or yours) — use `--pool` of that node.
3. Watch: a re-execution workload appears and runs on the **other** node; the original's Verification panel shows **L6 equivalent/identical** with the max relative difference. Repeat with `embeddings`.
4. Admin sets the rate back to `0.05`.
5. Record both GPUs, the max relative difference and the L6 result in the progress log. If L6 says *mismatch* on honest work, that's a tolerance problem: report the numbers to Teammate A/owner, don't silently widen the tolerance.

---

## 3. H3 — `docker compose up` (API + PostgreSQL + optional MinIO)

**Goal:** a fresh machine with Docker runs the whole platform with one command, using the existing root `Dockerfile`.

Create at the repo root (next to `Dockerfile`):
* `docker-compose.yml`:
  * `db`: `postgres:16-alpine`, named volume `pact-pg`, `POSTGRES_DB=pact`, user/password from env, healthcheck `pg_isready -U $$POSTGRES_USER -d pact`.
  * `api`: `build: .`, depends on `db` (`condition: service_healthy`), env `PACT_DATABASE_URL=postgresql+pg8000://<user>:<password>@db:5432/pact`, `PACT_DB_TLS=0` (inside the compose network only), `PACT_URL`, `PACT_ADMIN_PASSWORD`, `PACT_SIGNING_SECRET`, `PACT_RUNNER_TOKEN`, `PACT_SECURE_COOKIE` (0 on plain http localhost, 1 behind HTTPS), `PACT_RUN_MIGRATIONS=1` (the entrypoint migrates), volume `pact-data:/data`, port `127.0.0.1:8765:8765` (**loopback only** by default — exposing to the network is a deliberate choice), the Dockerfile's healthcheck.
  * `minio` under a compose **profile** `storage` (`docker compose --profile storage up`): `minio/minio`, console on loopback, a one-shot `mc` container that creates the bucket; then `api` gets `PACT_ARTIFACT_BACKEND=s3`, `PACT_S3_BUCKET`, `PACT_S3_ENDPOINT_URL=http://minio:9000`, `PACT_S3_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`.
  * Optional profile `monitoring` with Prometheus + Grafana (that's task H6, section 4).
* `deploy/compose.env.example` with every variable and `<placeholder>` values + one line on how to generate secrets (`python -c "import secrets; print(secrets.token_urlsafe(32))"`). The real `deploy/compose.env` must be **gitignored** (add it to `.gitignore`); compose reads it with `env_file`.
* `deploy/COMPOSE.md` (or a section in `DEPLOYMENT.md`): first start, sign-in, how to seed the demo against it, backup hint (`docker compose exec db pg_dump ...` → `BACKUP_RESTORE.md`), stop/remove, upgrade (`git pull; docker compose build; docker compose up -d` — migrations run at start).

**Check (real):**
1. `docker compose config` validates.
2. `docker compose up -d --build`, wait for both `healthy` (`docker compose ps`).
3. `GET http://127.0.0.1:8765/api/health` → ok, `"migrations": "current"`.
4. Sign in as admin, run `scripts/platform_demo.py --server http://127.0.0.1:8765` against it, open Control room.
5. `docker compose down` then `up` again → data still there (volume). `docker compose down -v` only when you mean to wipe **this compose stack's** volumes.
6. With `--profile storage`: a workload checkpoint/artifact goes to MinIO (check the bucket in the MinIO console).
7. Add a small pytest (e.g. `tests/test_compose_assets.py`) that parses `docker-compose.yml` (PyYAML is available) and asserts: the api waits for a healthy db, ports bind to `127.0.0.1`, no secret values in the file (only `${VAR}`/env_file), and every variable the API needs is in `compose.env.example`. Follow `tests/test_monitoring_assets.py` for style.

Image pulls (postgres, minio, ~300 MB total) are fine; nothing paid.

---

## 4. H6 live — Prometheus and Grafana against the platform

The config exists (`deploy/monitoring/`) but was never run live. Do it with the compose `monitoring` profile (simplest) or `dev-cluster.ps1 -Monitoring`.
1. In PACT, create an **auditor** account (read-only role) and a `read`-scope API token for it (*Profile → tokens* signed in as that user, or `pact login` as it). Save the token to `deploy/monitoring/secrets/pact-token` (**gitignored**; add the path to `.gitignore`). Never put it in `prometheus.yml`.
2. Compose profile `monitoring`: `prom/prometheus` with `deploy/monitoring/prometheus.yml` mounted (adjust the target to `api:8765` inside compose; keep `credentials_file`), `grafana/grafana` on loopback with the admin password from `compose.env` (never default `admin/admin`), provisioning for the Prometheus datasource and `grafana-pact-gpus.json`.
3. Check: Prometheus *Targets* page shows the PACT job **UP**; every Grafana panel shows data while the demo (or your real GPU) runs; the Node/Provenance filters keep simulated GPUs apart from your real one.
4. Screenshot the dashboard **without** secrets in view for the report; tick H6 fully in HANDOFF.md with what you saw. If a panel query is wrong, fix the JSON and keep `tests/test_monitoring_assets.py` green (it checks every queried metric is one the API emits).

---

## 5. U4 — Cluster builder (console page)

**Goal:** in the **Control** workspace, a step-by-step builder: pick nodes → choose/create a pool → slicing layout per GPU (whole / fractions / MIG layout where the GPU supports MIG) → queue quotas (quota, limit, over-quota weight) → **preview the Kubernetes YAML** (`GET /api/v2/k8s/manifests`) → apply.

**Where:**
* New page in a new file `frontend/src/builder.tsx` (or inside `control.tsx` if small), route `/control/builder`, nav entry in `src/workspaces.ts` under Control (roles: admin/operator only — check how other Control entries are filtered and update `frontend/test/workspaces.test.ts`), lazy import + route in `main.tsx` like the other Control pages.
* Use the shared kit (`ui/kit.tsx`: Stat, Meter, Badge, QuotaBar, SectionTitle), the data layer (`v2.ts`: `useV2`, `act`), existing `Page`/`Panel` components. Match the style of `control.tsx` (Control room, Allocation timeline).
* Data/actions: read nodes/GPUs, pools, queues and the catalogue (MIG capability: `catalog.mig_capable`, profiles in `catalog.py`) through existing `/api/v2` routes. Before writing UI, list which actions already have routes (pool assignment, node sharing/MIG layout, queue quota changes, cluster settings like `kubernetes_pools`). **If an action has no route, add the smallest backend route** following `api.py` patterns, with authorization, an audit-chain entry, a test, and an entry in `tests/v2_policy.py`.
* Preview: show the YAML from `/k8s/manifests` in a read-only code block with a copy button; "Apply" performs the changes through the API (the platform syncs Kubernetes itself in hybrid mode). Show clear errors (e.g. "This GPU has running work; drain it first").
* Help: `PAGE_HELP` / `PANEL_HELP` entries for every new page/panel in `help/content.ts` (the coverage test fails otherwise).

**Tests:** node tests for any pure logic you extract (e.g. validating a MIG layout fits the GPU, quota sums), backend tests for new routes, and a Playwright step in U6 that walks the builder. **Real check:** on the dev cluster (`.\deploy\k8s\dev-cluster.ps1`, then API started in a terminal with `$env:KUBECONFIG="$HOME\.pact\pact-dev.kubeconfig"`), build a pool of simulated nodes with fractions, apply, then `kubectl get queues` / `.\scripts\pact.ps1 k8s` show it, and a fractional job submitted to that pool runs.

---

## 6. U6 — Playwright per role + axe + help rewrite

**Existing:** `frontend/playwright.config.ts` (Edge, base URL `PACT_TEST_URL` or `http://127.0.0.1:8765`), specs in `frontend/e2e/` (older v1 flows; `roles.spec.ts` shows how AxeBuilder is used), `npm.cmd run test:e2e`.

**Do:**
1. New spec `frontend/e2e/platform-roles.spec.ts` (keep the old specs passing or, if they test removed UI, update them — say which in the PR). One test per role, each against a server seeded with `scripts/platform_demo.py`:
   * **admin**: lands on *Control room*; fleet map, queue tree, alerts render; opens *Allocation timeline*; opens *Cluster builder* (U4) and previews YAML.
   * **researcher**: lands on *My compute*; walks *Request a GPU* (template → size → time/project → review), sees the **live quote**, submits a small job, sees it in Active work.
   * **GPU owner (producer)**: lands on *My GPUs*; machine card and per-GPU card visible; *Connect a GPU* guide shows copyable commands.
   * **auditor**: read-only pages load; write buttons absent or refused.
   * Live ticker shows a notice after a job event.
   Use role/label selectors (`getByRole`, `getByLabel`), not CSS classes. Use fresh demo users with passwords created by the test setup (never real passwords; the seed script/admin API can reset demo users' passwords in the **scratch** database only).
2. **axe:** on each workspace home (+ Request wizard, Control room, Cluster builder), run `new AxeBuilder({ page }).withTags(['wcag2a','wcag2aa','wcag21aa','wcag22aa']).analyze()` and fail on any **serious/critical** violation; fix them in the components (contrast in `style.css` tokens, missing labels, focus order, `aria-*` on custom controls like the workspace tabs and the fleet map tiles). Check both dark and light themes.
3. **Help rewrite:** go through `src/help/content.ts` per workspace (Compute, Machines, Control, Lab): plain English, what the page is for, what each number means, what to do next; role guides point at the new routes. Keep `frontend/test` help-coverage tests green.
4. Document how to run: a short section in `frontend/README` or HANDOFF.md: start a scratch server (section 2.3 with a fresh `PACT_STATE_DIR`), seed, then `cd frontend; $env:PACT_TEST_URL='http://127.0.0.1:8765'; npm.cmd run test:e2e`.

---

## 7. H7 — Helm chart for the platform

**Goal:** `deploy/helm/pact/` installs PACT (API + controller) on any cluster, first proven on the dev cluster.
* `Chart.yaml`, `values.yaml` (image repo/tag, replicas, resources, `existingSecret` name, `env` non-secret values, ingress off by default, persistence for `/data`), templates:
  * `deployment-api.yaml` with `PACT_CONTROLLER=0`, `PACT_RUN_MIGRATIONS=0`, readiness/liveness on `/api/health`;
  * `deployment-controller.yaml` with **replicas: 1** and `PACT_CONTROLLER=1` (exactly one controller — the docs say so: with several API processes only one runs the controller);
  * `job-migrate.yaml` as a `pre-install,pre-upgrade` hook running `python -m alembic upgrade head`;
  * `service.yaml`, `configmap.yaml`, optional `ingress.yaml`, ServiceAccount + RBAC reusing what `deploy/k8s/platform-rbac.yaml` grants (the platform talks to KAI/Kubernetes);
  * secrets **only by reference** (`existingSecret`): the chart never contains secret values. Document `kubectl create secret generic pact-secrets --from-literal=PACT_SIGNING_SECRET=<...> ...` with placeholders.
* Image on the dev cluster: `docker build -t pact:dev .` at repo root, then import into the k3s container (`docker save pact:dev | docker exec -i pact-k3s ctr images import -` or the method `dev-cluster.ps1` uses for its images — read it first).
* Database for the chart test: a PostgreSQL in the cluster (a plain `postgres:16-alpine` Deployment in a test values file, or the compose db over host networking) — never the Neon database.
* Check: `helm lint`, `helm template` (add a pytest that renders nothing secret if helm is available, else parse the templates), `helm install pact deploy/helm/pact -f <test-values>` on the dev cluster, pods ready, migrate job succeeded, port-forward → `/api/health` `migrations: current`, sign in. `dev-cluster.ps1` runs helm inside a container (cache volume `pact-helm-cache`); reuse that approach so nothing is installed system-wide.

---

## 8. S1 — openb replay into KWOK at 100–500 fake nodes through KAI

**Goal:** replay the committed Alibaba openb trace in (compressed) real time into the dev cluster so the **real KAI Scheduler** makes the decisions at scale.
* Start the dev cluster (`.\deploy\k8s\dev-cluster.ps1`); API started in a terminal with `$env:KUBECONFIG="$HOME\.pact\pact-dev.kubeconfig"`.
* Script `scripts/replay_openb_k8s.py`:
  * uses `pact.platform.twin.traces.sample_openb(nodes_wanted, hours, seed, load)` for the node sample and job list (fixed seed);
  * creates simulated nodes through the API (`POST /api/v2/nodes/simulated`, or `pact nodes simulate`) in a pool routed to Kubernetes (`pact settings set cluster 'kubernetes_pools=["replay"]' kube_context=pact-dev`), then refreshes fake GPUs (`pact k8s gpu-values > gpu.yaml; .\deploy\k8s\dev-cluster.ps1 -GpuValues gpu.yaml`) — new shapes need this;
  * submits the trace's jobs at their arrival times divided by a speed-up factor (e.g. 60×), with their GPU count/fraction and duration (`--hours` / `max_seconds`);
  * records per job: submit, admitted, started, finished, reclaimed/preempted (from `/api/v2/workloads` and events), and writes `reports/s1/<date>-<nodes>-<seed>.json` + a short markdown summary (utilisation over time, wait-time percentiles, reclaim count, failures).
* Start at **100 nodes**, then 250, then 500 only if Docker Desktop stays responsive (watch `docker stats`; give Docker Desktop enough RAM in its settings; stop if the machine struggles — record the limit you hit, that's a result too).
* Everything here is **simulated** (KWOK nodes, fake GPUs): label it so in the report.

## 9. S2 — Embedded twin vs real KAI on the same trace

* Run the **embedded twin** on the same node sample, job list and seed (`pact twin run` / the twin API — read `twin/` for the parameters; `sample_openb` with the same `nodes_wanted, hours, seed, load`).
* Compare with the S1 run: GPU utilisation, wait time (p50/p95/p99), reclaim/preemption count, jobs finished in the window, fragmentation if available. Seeds 1–3 at least.
* Output `reports/s2/<date>.md` with a results table + the exact commands to reproduce, and a paragraph on **why** they differ (KAI's real bin-packing/reclaim vs the embedded approximation). These are simulation results: say so; don't round away differences.
* A test that the comparison script produces the table from two small fixed result files (no cluster needed in CI).

---

## 10. Before you push: the full checklist

From `pact-compute/` (and the repo root for compose/helm):
1. Full backend suite (SQLite URL in the command): passed ≥ baseline + your new tests, 0 failed.
2. `cd frontend; npm.cmd run build; npm.cmd test` clean; `npm.cmd run test:e2e` against a seeded scratch server passes (say in the PR how many specs/tests).
3. If you changed models: new Alembic migration after the current head; `alembic upgrade head`, downgrade/upgrade, `alembic check` clean on scratch SQLite.
4. Real checks done and written in HANDOFF.md §6 progress log with dates and numbers: your GPU (2.3), two-node L6 (2.4), compose (3), monitoring (4), builder on the dev cluster (5), helm install (7), S1 runs (8), S2 table (9). Tick H3, H6, H7, U4, U6, S1, S2 and your R1 line in HANDOFF.md §4.
5. Docs: `DEPLOYMENT.md` (compose + helm), `deploy/monitoring/README.md`, `deploy/k8s/README.md` (replay), `help/content.ts`.
6. `git status` / `git diff --stat`: only intended files. **Not committed:** `.env`, `deploy/compose.env`, `deploy/monitoring/secrets/`, `*.db`, `.local/`, `~/.pact-agent*`, kubeconfigs, Playwright reports/traces with screenshots of real data, `reports/final-validation/contention-postgres.json` (restore if a test rewrote it).
7. Small commits, one or more per task.

## 11. Push and hand back
```powershell
git push -u origin <yourname>/batch-3-deploy-ui-sim
```
Open a PR into `main` titled `Batch 3: compose, live monitoring, cluster builder, e2e + axe, Helm, S1/S2`. Description: per task what changed, test counts before/after (incl. e2e), real-check results, the S2 table, what is **not** done and why, reproduce steps. Tell the owner (who reviews and merges — don't merge yourself). After merge, don't push more to this branch; new work = new branch from updated `main`.

---

## 12. Master prompt for your coding agent

Paste everything between the lines as the first message, from the repository root `C:\pf`, **after** Teammate A's batch 2 is merged and you have created your branch from the updated `main`. Fill in the `<...>` fields. If the agent's context fills up, start a new session with the same prompt plus "continue from the progress log".

---

You are a senior engineer on PACT-Compute, a student team's admin-operated GPU allocation platform modelled on NVIDIA Run:ai (FastAPI + SQLAlchemy/Alembic backend under `pact-compute/backend/pact/`, v2 platform in `pact-compute/backend/pact/platform/`, React + TypeScript + Tailwind console in `pact-compute/frontend/`, pytest in `pact-compute/tests/`, Docker/Kubernetes assets in `Dockerfile`, `deploy/` and `pact-compute/deploy/`). I am `<your name>`, "Teammate B". I have a real NVIDIA GPU (`<GPU model, VRAM, OS>`) and Docker Desktop. Teammate A's batch 2 (real GPUs, G1–G3, R2, R3 L6 re-execution) is merged at `<sha>`.

My batch, in this order: (1) link my real GPU and do the two-node L6 re-execution check with Teammate A's node, (2) H3 docker compose (API + PostgreSQL + optional MinIO), (3) H6 run Prometheus + Grafana live, (4) U4 cluster builder page, (5) U6 Playwright flow per role + axe + help rewrite, (6) H7 Helm chart, (7) S1 openb replay into KWOK at 100–500 fake nodes through KAI, (8) S2 embedded twin vs real KAI results table.

**Read first, before writing code:** `HANDOFF_TEAMMATE_B.md` (all of it — my task spec; follow its agreed designs, its "Questions you might have" answers and its brief table), then every file in its "START HERE" table in that order, reading only the parts it names. Then tell me in a few lines: what you understood, the files you will create/change per task, and how you will prove each works. Continue without waiting unless a decision is not already made in my handoff.

**Hard rules:**
* Git: work only on branch `<yourname>/batch-3-deploy-ui-sim` (from up-to-date `main`). Small commits, clear messages. Never push to `main`, never force-push, never rewrite history, never `git reset --hard` or `git clean`. Push only when I say so.
* Secrets: never print, log, commit or paste values from `.env`, `deploy/compose.env`, `deploy/monitoring/secrets/`, `*.db`, `.local/`, `local-credentials.json`, `market-credentials.json`, `~/.pact-agent*` or kubeconfigs. Don't dump environment variables. Compose files and Helm charts contain **no secret values** — only `${VAR}`, `env_file` or `existingSecret` references; committed examples use `<placeholder>`.
* Database: tests always on SQLite with the URL in the command (`$env:PACT_DATABASE_URL='sqlite:///C:/Users/<me>/pact_test.db'`), never in `.env`. Never touch the Neon PostgreSQL in `.env`. Compose/Helm tests use their own local PostgreSQL container.
* Docker: Docker Desktop is allowed for this project (compose stack, `deploy/k8s/dev-cluster.ps1`). Don't touch containers, volumes or images the project didn't create. Bind published ports to `127.0.0.1` unless I say otherwise. Ask me before pulls/downloads over ~1 GB in total and before raising Docker Desktop's resource limits.
* No paid services, no system-wide installs (helm/kubectl via the containers/tools the dev-cluster script already uses, Playwright via the installed Edge), no big datasets (use only the committed `PACT-Compute-data-preflight/` files; never re-save them).
* Real GPU and real runs: when a step needs my GPU, browser or Docker and you can't run it, give me exact commands, wait for my output, and use only what I report. Never present simulated numbers as measured; KWOK/fake-GPU and twin results are labelled simulated.
* Windows: edit files with your edit tools or Python, never PowerShell `Get-Content`/`Set-Content` (UTF-8 corruption). Shell scripts committed for containers use LF line endings.

**How to work:**
* Smallest correct change following existing patterns; read neighbouring code first. Console work uses the shared kit (`src/ui/kit.tsx`), data layer (`src/v2.ts`), workspaces (`src/workspaces.ts`) and style of `control.tsx`; every new `<Page>`/`<Panel>` title gets help text in `src/help/content.ts`.
* Every behaviour change gets a test; a bug fix a failing test first. New `/api/v2` routes: authorization, audit entry, test, and an entry in `tests/v2_policy.py`. Model changes: a new Alembic migration after the current head (upgrade/downgrade/upgrade clean, `alembic check` clean).
* Deployment assets get static tests (parse YAML: health checks, loopback ports, no secrets, every required variable documented), like `tests/test_monitoring_assets.py`.
* After each task: full backend suite (`$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<me>/pact_test.db'; .\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<me>/pt` from `pact-compute/`), `cd frontend; npm.cmd run build; npm.cmd test` (and `npm.cmd run test:e2e` once U6 exists); passed counts never go down (baseline: `<my baseline numbers>`). Tick the task in `HANDOFF.md` §4, add a dated progress-log line in §6 (what changed, how verified with numbers, what is left), update docs the change makes wrong, commit.
* If blocked by something only a person can do (Tailscale invite or join token from Teammate A, Teammate A's node or server online, an account, a design choice), stop and tell me exactly what is needed. No fake data presented as real.
* Decisions the handoff leaves to me (names, speed-up factor, node counts, wording): make them from evidence and log each as a `DECISION (needs review):` line in the HANDOFF.md progress log with the alternative and why. Don't reopen the decisions the handoff lists as made; ask me before anything outside them (new backend behaviour beyond U4's small routes, schema changes, non-loopback ports, Docker resource limits, other people's tasks).

**Quality bar:** production grade — clear error messages that say what to do next, authorization everywhere, no silent failures, idempotent controllers and scripts, honest labels, accessible UI (no serious/critical axe violations in dark and light themes), plain-English help.

**When the whole batch is done:** give me (1) per task: what changed and how it was verified, (2) test counts before/after incl. e2e, (3) the real-check results and the S2 table, (4) what is not done and why, (5) the exact `git push` command and a ready-to-paste PR title and description.

---
