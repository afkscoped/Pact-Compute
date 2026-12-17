# HANDOFF.md (live status — keep current)

**18 December 2026 · Local evaluation** — [Start here](EVALUATION.md). Use present.cmd for simulated roles and [the brief](reports/sohan/2026-12-18/brief.html) for offline results. No shared deployment.

## Mandatory three-laptop demo gate

Every subsequent handoff must carry this gate forward. Sashank, Nithesh and Sohan each run pact-demo.cmd independently. Follow [DEMO_MASTER_GUIDE.md](DEMO_MASTER_GUIDE.md). Record the revision, UTC interval, hardware, failures and redacted evidence separately per presenter. Shared access is web-only with individual accounts. Keep Nithesh's T07, T10 and T25 validation separate.

- [x] Added isolated local and replay profiles, a shared server profile, private browser join, diagnostics, profile stop and archive reset. Local API smoke on this development machine verified five sign-ins per profile, seven seeded workloads, one proposal and four archive series after restart.
- [ ] Each presenter verifies admin, producer, consumer and reviewer paths, GPU slicing and clustering, billing, verification, research replay and disconnected use.
- [ ] Rehearse host transfer with a single writer and original device identities. Validate eligible local file inference under owner limits. GTX 1650 remains monitor-only.


**18 Dec, current state:** `sasha/el-integration-1217` is merged into `main` at Sohan's request. Merging does not deploy: the shared server still needs the steps in [SOHAN_HOST_HANDOFF.md](SOHAN_HOST_HANDOFF.md). Nithesh follows the light [NITHESH_HANDOFF.md](NITHESH_HANDOFF.md).

**17 Dec EL update** — Read [the implementation audit](EL_IMPLEMENTATION_AUDIT.md) before the earlier instructions below. The GPU implementation at f2b4ba7 adds targeted placement, replay tooling, agent measurements and a paced single-card OpenB proxy. Physical replay agreement, simultaneous five-device load and L4 recalibration remain unproven. The local demo guide and copy-demo-password.cmd use the current local demo files. The account picker appears only at http://127.0.0.1:8767. Keep credentials local.

Use the [release checks at the top of the upgrade plan](EL_UPGRADE_PLAN.md) for current priorities, hardware limits and evidence requirements. Earlier schedules and slide numbers are historical.

**12 Dec 2026, branch `claude/pact-compute-review-redesign-073fb8`:** includes all of `sasha/batch-1` plus the console redesign (role workspaces Compute/Machines/Control/Lab, Request wizard with live quote, Control room, Allocation timeline, live ticker) and `POST /api/v2/workloads/estimate`. Team-of-three setup, the full credentials list and answers to the teammate's questions are in **TEAM_HANDOFF.md**. Next batches, one at a time: **HANDOFF_TEAMMATE_A.md** (first: real GPUs, the team Tailscale network + interim shared server, G1–G3, R2, R3) then **HANDOFF_TEAMMATE_B.md** (after A's PR is merged: compose, monitoring, cluster builder, e2e + axe, Helm, S1/S2); each ends with a master prompt for the teammate's coding agent. Tests: backend 647 passed / 9 skipped, frontend 57 node tests, build clean. Database decision (owner): the team hub uses PostgreSQL in Docker Compose on the hub (H3), not Neon; the old Neon database stays untouched at 0008 and needs 0009 only if it is ever used again.

## ⚠️ Before deploying (read first)

**18 Dec integration branch requires migration 0014.** Migrations 0013 (work contracts) and 0014 (private image files) were added after the text below and passed upgrade, `alembic check`, downgrade to 0012 and upgrade again on a disposable PostgreSQL 16. Confirm the actual server revision with `alembic current` on the host. Migration 0009 adds the platform tables used for sign-in, 0010 adds offers and agreements, 0011 adds the separate work journal and 0012 adds bounded synthetic shard storage. A disposable PostgreSQL 16 instance passed upgrade, empty rollback to 0010 and re-upgrade. The central server has not been migrated by this work. Deploy matching guarded worker code before enabling physical group opt-in. Preserve all three independent demo modes on every presenter laptop.

1. Back up the database first (`BACKUP_RESTORE.md`). It is the team's database: upgrade only, never downgrade, drop or reset.
2. From `pact-compute/`, with `PACT_DATABASE_URL` pointing at it: `alembic upgrade head`.
3. Check: `GET /api/health` reports `"migrations"`. `current` means ready. `behind` means run step 2. `ahead` means the database is newer than this code, so deploy the newer code. `unknown` means it was never migrated or the version cannot be read. The API also logs a warning at startup when the database is not current. SQLite reports `not_applicable`, because it creates its tables at startup.

### 17 Dec 2026 - Probe duration and owner guard

The quote and submit paths validate version 1 duration_s (1-60 seconds, default 12). The agent checks the allocation again. Set PACT_OWNER_TEMP_C only from the device owner's limit before starting the updated agent. Without it the optional temperature watchdog is off. With it, missing or stale readings during work, thermal slowdown or reaching the limit latch a stop until manual inspection and restart. Test with pytest tests/test_el_guard.py tests/test_platform_estimate.py. No physical acceptance yet. Keep new runs disabled until worker versions, stop latency and owner clearance are confirmed.

### 17 Dec 2026 - Matched-demand diagnostics

Run python scripts/compare_s2.py from pact-compute. See reports/s2/2026-12-17.md for strict outcome counts and pending ages. The twin-validation study separately groups some failures with waits. No extra seed or binding data is inferred. Remote research uses the web console only. Test with pytest tests/test_el_replay.py tests/test_results_registry.py. T17, T18 and T20 remain partial.

### 17 Dec 2026 - Integrated calibration and carbon scenarios

Merged the calibration-carbon branch into the local integration branch alongside the 3D timeline. Run pytest tests/test_calibration_carbon.py tests/test_results_registry.py. See reports/calibration/validation.md and reports/carbon/carbon-eval.md. The 20-seed GB scenario is distinct from the five-seed paper study. Device generalization, local emissions and T11 live validation remain open.

### 17 Dec 2026 - Bill trace and replay compatibility

The authenticated job verification view now includes the submission quote, ledger entries, release, non-verified charges and dispute states. Embedding workers bind input order, model, precision, seed and batch size to signed results. Unmatched manifests or counts cannot clear a new physical embedding replay. Numeric comparison still samples the summary. Test with pytest tests/test_el_guard.py tests/test_platform_reexecution.py tests/test_platform_estimate.py. T06 physical validation and T01-T04 unit settlement remain open.

### 17 Dec 2026 - Transactional synthetic batch admission

In Request a GPU preview row ranges and combined holds. The API rolls back all holds on partial failure and refuses repeated group IDs. Physical workers require local opt-in and a thermal guard. See DEMO_MASTER_GUIDE.md. Run pytest tests/test_platform_estimate.py. T23 remains open for signed aggregate outputs and measured overlap. No physical placement was attempted.

### 17 Dec 2026 - Non-posting accepted-row tariff

Work tariff replay uses integer millicents and a versioned quote, deduplicates ranges and linked refund rows, and reports unbalanced inputs as errors. The results page shows the 120-row fixture and verification shows eligibility. Test with pytest tests/test_work_tariff.py. T01-T04 and T26 remain open for persistent signed contracts, fault injection and concurrent posting. Live wallet settlement remains time-based.

### 17 Dec 2026 - T21 OpenB placement comparison

Results shows digest-checked admission snapshots and a disjoint chronological simulation with modelled memory. Run tests/test_slice_study.py. Physical slicing and throughput validation remain pending. Retest all three demo modes on each laptop.

### 17 Dec 2026 - Batch coverage and cost rollup

Open a shard for ordered ranges, original-job charges and disputed amounts. Complete physical manifests require signed result references. These do not transfer files or prove independent verification. Test with tests/test_platform_estimate.py. Validate all three modes per presenter.

### 17 Dec 2026 - Local rehearsal checks

Option 9 checks each running independent or replay demo. Both passed on one laptop. Each presenter must still run all three modes and record individual results. Added SQLite test teardown to release pooled files on Windows.

### 17 Dec 2026 - Section 12 cluster workspace

My compute now links to Cluster and slicing with batch activity, quotes, shard links, OpenB scenarios and historical replay. Browser coverage submits two simulated half shares. Physical sharing, coordinated starts and same-demand live comparisons remain open. Rehearse all three modes on each laptop.

### 17 Dec 2026 - Agent monitor-only gate

The platform agent skips warm-up, starts and challenge execution on GTX 1650 and defaults 3060 and 4050 to monitoring without an owner limit. Guarded starts require valid temperature and throttle telemetry. Nithesh must independently validate T07, T10 and T25. No hardware signoff. Validate all three modes per presenter.

### 17 Dec 2026 - T22 cooperative time-sharing simulator

Cluster and slicing models two backlogged jobs with 1 to 1 and 3 to 1 weights. View per-quantum overruns, switching costs and normalized service. The browser rehearsal uses two simulated nodes for the separate half-share request. Physical enforcement and isolation tests remain open. Rehearse all three modes per presenter.

### 17 Dec 2026 - Integration regression checkpoint

See [protocol status](EL_INTEGRATION_STATUS.md) for all 27 open acceptance gates. Backend pytest through 0418730 passed 1063 with 12 skipped and one Starlette deprecation warning. Frontend through d187c4a passed 89 unit tests and build. All 23 console browser tests passed before the final sharing control addition and the extended cluster test passed afterward. Launcher option 9 passed on both isolated profiles here. Each presenter still needs to validate all three modes.

### 18 Dec 2026 - Persistent work journal sandbox

Migration 0011 adds append-only close and linked cumulative refund entries. Inspect an embedding job in Workloads. SQLite concurrency, interruption and tamper tests passed. Disposable PostgreSQL 16 upgrade, empty downgrade, upgrade and five integration tests passed. No wallet cutover or signed tariff agreement. Rehearse all three modes per presenter.

### 18 Dec 2026 - T06 physical replay acceptance

Equivalent summaries with different file digests now abstain. Automatic embedding acceptance checks the manifest, summary hash, full artifact digest and unique agent keys, nodes and GPU UUIDs across all votes. Forty-four targeted tests passed. Worker claims still need artifact retrieval and hardware validation. Rehearse all three demos per member.

### 18 Dec 2026 - Browser billing regression

All 24 console tests passed including a 12-row simulated job and a persistent five-row reversal after reload. The isolated backend run on the journal revision passed 1067 with 12 skipped. Repeat independent, shared and replay rehearsals on every laptop.

### 18 Dec 2026 - T23 generated shard transport

Migration 0012 stores bounded synthetic embedding files by job and fence. The server validates digest, layout and numerical summary. The submitter or admin can download the ordered NPY after independent agreement. Four fixture tests include two signed synthetic reports, stale attempts and access denial. User-supplied inputs and live validation remain pending. Rehearse all three modes per member.

### 18 Dec 2026 - Physical group readiness barrier

Original physical shards require admission, distinct pinned devices, fresh polls and rechecked eligibility before release. Unreleased batches time out after 30 seconds. Independent verification has its own scheduling path. Actual application start skew and overlapping service remain unmeasured. Retest all three modes per laptop.

### 18 Dec 2026 - T20 offline overlap and mixed-load checks

Run python scripts/check_t20.py on a redacted evidence JSON as described in DEMO_MASTER_GUIDE.md. Duplicate identities, gaps, missing telemetry and short overlap cannot establish physical coverage. The short admin probe is insufficient for the study. No new physical results. Each presenter still validates independent, shared and replay modes.

### 18 Dec 2026 - Regression and demo isolation

The full backend through 7c89000 passed 1076 tests with 12 skipped and one Starlette warning. The subsequent T20 and guard selection passed 38. PostgreSQL 16 passed five integration tests through migration 0012. The console passed 89 unit tests, build and 24 browser tests. Independent, replay and shared loopback profiles each passed five sign-ins with separate local secrets. Shared publication, actual host transfer and three individual laptop rehearsals remain pending.

## Handoff status (branch `sasha/batch-1`, updated 12 Dec 2026)

Everything below is on `sasha/batch-1`, which is not merged yet. A single pull request to `main` is planned.

**Done (commit):**
* Console sign-in enforces the lock, suspension and MFA (login-bypass fix): `1573385`
* R4 sybil detection: `22d7a37`
* C3 budget forecast and 50/80/100 % alerts with a Discord-ready webhook: `fa3b776`
* C2 live NESO carbon: `9f7481f`
* C1 live event stream (`/api/v2/stream`): `738c6c2`
* Review fixes: test webhook leak `6e97bd5`, live feed after sign-out `c713f54`, HANDOFF docs `c362ef2`
* S3 carbon-aware twin policy: `fc3538b`
* H6 Prometheus scrape job and Grafana dashboard: `fbb40e4` (run live on 16 Dec 2026, see the progress log)
* U5 first item, connect-a-GPU status and copy buttons: `9b29f50`
* U3 per-person page with sign-in timeline: `8d18c67`
* U2 metering lines on the workload page: `ca540f3`
* Metrics escaping, HELP and TYPE: `f17abcd`; carbon notes when fetching is off: `733fd30`; migration check and Before deploying: `2971787`
* CLAUDE.md working rules: `db33ae3`

**Blocked (reason, and what unblocks it):**
* H1 fresh PostgreSQL: needs a new Neon project or branch. The repo owner shares its URL privately.
* H2 hosting: needs a host and a Tailscale tailnet. The repo owner decides the host and creates the tailnet.
* S1, S2: need Docker or a cluster. Install Docker Desktop and use `deploy/k8s/dev-cluster.ps1`.
* H5 OIDC: needs an OAuth app. The repo owner creates a Google or GitHub OAuth app.
* R1, R2, G1, G2 PCIe check, G3: need a real NVIDIA GPU. A teammate with one runs the agent.
* R3 spot re-execution: needs a new agent-protocol command. The team agrees the protocol change.
* U1 to U6: need the visual redesign agreed with the repo owner first.
* W1: needs large downloads (Stable Diffusion weights, dataset).
* R5, G4, H4: not part of Sasha's share. Left for the teammate.

**Open risks:**
* Migration 0009 must be applied before deploying (see Before deploying). `/api/health` `migrations` reports it.
* `/api/v2/stream` limits each person to 3 streams per API process, not across replicas.
* Grants, settings and health-check state changes publish no live notices yet, so those pages still poll.
* The `events` table grows faster: one row per 10 s metering line per running workload, plus workload events and alerts.
* R4 does not cover the Kubernetes backend (KAI schedules those pools).
* The usage report's carbon total still uses the fixed `energy.grid_g_per_kwh`, not the live series.
* The v1/v2 workspace-switch mismatch is still open (Known pitfalls, section 5).
* H6 ran live on 16 Dec 2026 with simulated GPUs only; real GPUs on the dashboard are still unchecked.

**Latest tests:** backend 642 passed / 10 skipped (isolated SQLite, outbound network blocked: 0 attempts), frontend build clean and 53 node tests.

## PACT-Compute 2.0 GPU platform: teammate handoff, 11 December 2026

> **New here? Read this whole section first.** It tells you:
> * what is built and verified;
> * how to run everything, including Docker and Kubernetes;
> * the full task board with checklists.
>
> If you use a coding agent, paste `TEAMMATE_MASTER_PROMPT.md` (repo root) into it.
>
> **Supporting documents:**
> * `PACT-Compute_Plan_v3.md`: the audit against the original brief, the accounts to create, the UI redesign proposal and the phases.
> * `PACT-Compute_Redesign_Plan.md`: the full design, including research references.
> * `pact-compute/deploy/k8s/README.md`: Kubernetes details.
> * `pact-compute/deploy/agent/README.md`: joining a real GPU.

### 0. What the project is now

After the mentor review, PACT-Compute became an **admin-operated GPU allocation platform** modelled on NVIDIA Run:ai.

* **Admins:**
  * see users and their authentication details;
  * give projects GPU grants (amount × time window);
  * set credit limits.
* **Consumers:** submit realistic GPU workloads (whole GPUs, fractions, MIG slices, multi-GPU gangs).
* **Producers** (teammates lending GPUs): run an agent on their machine.
* **Accounting:** every 10 seconds of GPU use is metered, verified and charged in credits.
* **Verification:** anyone can verify with the `pact` CLI that work was really done.
* **Research:** automata rules, collusion detection and energy/carbon are kept as research features.
* **Simulation:** a digital twin replays a real cluster trace (Alibaba openb).

**Compatibility:**
* The old marketplace (`/api/v1`) and campus research still work. The platform is additive:
  * `/api/v2`;
  * tables `p_*` (migration 0009);
  * the **GPU platform** sidebar group.
* Scheduling runs in one of two backends:
  * **embedded**: a pure-Python scheduler with KAI semantics;
  * **Kubernetes**: the real KAI Scheduler, so Run:ai semantics are real.
  * Hybrid mode sends chosen pools to Kubernetes.

### 1. What is implemented and verified

| Area | Module (under `pact-compute/backend/pact/platform/`) | Status |
|---|---|---|
| Scheduler | `scheduler.py` | ✅ Hierarchical quota / limit / over-quota weight, reclaim, priority preemption, gangs, fractions, MIG; tests |
| Allocation | `allocation.py`, `controller.py` | ✅ Grants (GPU units × start/end), submit, controller cycle, agent protocol |
| Metering & credits | `metering.py` | ✅ 10 s intervals, GPU-seconds, energy, rate card in millicents, budgets, disputes; only *verified* intervals are charged |
| Verification L1–L5 | `verification.py`, `cli.py verify` | ✅ Passport benchmark, Merkle GEMM challenge with Freivalds spot check, per-GPU physics, workload fingerprint, Ed25519 hash-chained receipts |
| Verification L6 | `settings.py` (`reexecution_base_rate`) | ❌ Setting only; re-execution is not implemented (task R3) |
| Identity & auth | `identity.py` | ✅ Users, roles, MFA, scoped API tokens, SSH keys, login events; admins see all of it |
| Monitoring | `monitoring.py` | ✅ Nagios style: SOFT/HARD states, flapping, downtime, acknowledgements, handlers (drain GPU), webhook |
| Integrity (research) | `integrity.py`, `shield.py`, `audit_chain.py` | ✅ Hoarding, self-dealing, credit rings, separation of duties, challenge gaming learned as automata (AALpy RPNI), automata policy rules, tamper-evident audit chain |
| Digital twin | `twin/` | ✅ Discrete-event replay of Alibaba openb (data in `PACT-Compute-data-preflight/`), synthetic load, carbon from a **cached** NESO file |
| Kubernetes backend | `k8s/` | ✅ **Verified on a live cluster** (k3s v1.35.11, KAI v0.19.2, KWOK v0.7.0, fake-gpu-operator 0.2.1): queue tree, whole, fractional (packed) and gang jobs, KAI reclaim, eviction back to waiting |
| Agent (teammates' GPUs) | `agent/` | ✅ Code and tests with simulated GPUs. ⚠️ **Never run on a real GPU through a hosted server** (task R1) |
| Workloads | `workloads/` | ✅ 8 templates (ResNet-50, BERT, LoRA, distributed train, LLM inference, embeddings, GEMM burn, JupyterLab workspace). ⚠️ Real-GPU throughput not measured |
| CLI | `cli.py` (`scripts/pact.ps1`, `scripts/pact.sh`) | ✅ Commands: `login submit jobs logs verify grants quota credits budgets usage users audit rules nodes twin integrity k8s settings gpu` |
| API | `api.py` → `/api/v2` | ✅ Authorization matrix test (`tests/v2_policy.py`) covers every route |
| Console | `frontend/src/platform.tsx`, `frontend/src/live.ts` | ✅ Works. Fleet, workload, usage pages refresh on live notices (`/api/v2/stream`, task C1) with polling as the fallback; other pages poll. ⚠️ Mixed with old pages. A full redesign is planned (task U*) |
| Migration | `backend/migrations/versions/0009_gpu_platform_v2_tables.py` | ✅ Upgrade, downgrade and upgrade clean on SQLite and on a scratch PostgreSQL 16 (`alembic check` clean); CI applies it on PostgreSQL 18. ❌ Not yet on a hosted database (task H1) |

**Verified on 11 December 2026:**
* Backend: **596 passed, 9 skipped** (isolated SQLite).
* Frontend: type check and build pass; **41 node tests** pass.
* The Kubernetes dev cluster was rebuilt from scratch with `dev-cluster.ps1`, and the demo workloads ran on it.

**Bugs found and fixed in this work:**
* Six cross-tenant authorization holes, found by the authorization matrix.
* The physics check flagged every multi-GPU job as suspect.
* Idle power was taken as the window minimum.
* The agent would run any module name the server sent.
* Live-cluster bugs:
  * duplicate gang PodGroups;
  * fractional pods never bound;
  * wrong GPU count per node shape;
  * jobs completing instantly;
  * every job reported on GPU 0;
  * the status endpoint not showing hybrid mode.

### 2. Rules (read before changing anything)

* **Branches and pushes:**
  * Work on a branch per task: `git switch -c <you>/<task-id>-short-name`.
  * Open a pull request.
  * **Never push to `main`, never force-push, never rewrite history.**
* **Secrets:** never commit `.env`, `*.db`, `.local/`, `local-credentials.json`, `market-credentials.json` or kubeconfigs. Never print secret values in logs or docs; use placeholders.
* **The team database:** the PostgreSQL in the shared `.env` is a teammate's real database.
  * No drop, truncate, reset, downgrade or destructive tests against it.
  * Tests always use SQLite, with the URL set **in the command**, never in `.env`.
  * Migration 0009 goes to a **fresh** database first (task H1).
* **Costs and installs:** no paid resources, no huge datasets (Alibaba v2026, Borg), no system-wide installs.
* **Research numbers:** reproduce them before quoting them as results. Twin output is simulation.
* **Quality:**
  * Make the smallest correct change that follows existing patterns.
  * Add or update tests.
  * Tick the box in this file and add a dated line in "Progress log" (end of this section).

### 3. How to run it

All commands are Windows PowerShell from `pact-compute/` unless marked otherwise. Tested with Python 3.11, 3.12 (CI's version; `uv python install 3.12` needs no system install) and 3.14, Node 22+ and Docker Desktop 4.x. Keep the clone outside OneDrive. A fresh clone of this branch passed the steps below on 12 December 2026.

**3.1 Get the code** (clone to a SHORT path: under a deep path pip silently drops files):
```powershell
git clone https://github.com/afkscoped/Pact-Compute.git C:\pf
cd C:\pf
cd pact-compute
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
cd frontend; npm.cmd ci; npm.cmd run build; cd ..
```

**3.2 Tests** (about 2 minutes):
```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact_test.db'
.\.venv\Scripts\python.exe -m pytest -q          # expect about 596 passed, 9-10 skipped (some skips depend on the machine)
cd frontend; npm.cmd test; cd ..                  # expect 41 passed
```
* Browser tests (about 3 minutes, installed Microsoft Edge, nothing to set up): `.\.venv\Scripts\python.exe scripts\e2e.py` from `pact-compute/` after `npm run build`. It starts a throwaway server on 127.0.0.1 with its own SQLite database, ignores `.env` and every `PACT_*` variable, and deletes its folder afterwards. Extra arguments go to Playwright, for example `accessibility.spec.ts`. `exchange.spec.ts` and `workspace.spec.ts` (Playwright project `gpu`) need a real NVIDIA GPU runner: `scripts/browser_validation.py`.
* Run the backend suite without Docker's `kubectl` on PATH, or without a cluster configured it can time out.
* If pytest cannot write to `%TEMP%`, add `--basetemp=C:/Users/<you>/pt`.
* A `PermissionError` printed *after* the summary is Windows temp-file cleanup and is harmless.

**3.3 Run the platform locally** (SQLite, no GPU, no Docker):
```powershell
$env:PACT_STATE_DIR='C:/Users/<you>/pact-state'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact-state/pact.db'
$env:PACT_URL='http://127.0.0.1:8765'; $env:PYTHONPATH='backend'
$env:PACT_ADMIN_PASSWORD='<choose a local admin password>'   # read on FIRST start only; stored in PACT_STATE_DIR
.\.venv\Scripts\python.exe -m uvicorn pact.api:app --host 127.0.0.1 --port 8765
# second terminal: seed a demo organisation (12 simulated GPUs, projects, grants, jobs)
$env:PACT_ADMIN_PASSWORD='<same password>'; .\.venv\Scripts\python.exe scripts\platform_demo.py --server http://127.0.0.1:8765
```
* If you start without `PACT_ADMIN_PASSWORD`, a random admin password is generated into
  `PACT_STATE_DIR/local-credentials.json`. Read it from there; don't paste it anywhere.
* The controller (scheduling, metering, Kubernetes sync, every 2 s) runs inside the API by default.
  * With several API processes, set `PACT_CONTROLLER=0` on all but one.
* Open `http://127.0.0.1:8765/#/platform/fleet`. Use exactly the address in `PACT_URL`: `localhost` and `127.0.0.1` are different origins, and writes are refused.
* CLI:
  * `.\scripts\pact.ps1 login --server http://127.0.0.1:8765 -u admin --admin`
  * then `fleet`, `jobs --all`, `verify <job-id>`, `twin run --wait`, `integrity`, `settings show cluster`, `k8s`.
* The full launcher (old stack + worker) is `.\scripts\start.ps1 [-NoGpu] [-SkipImport]`; stop it with `.\scripts\stop.ps1`.

**3.4 Kubernetes on Docker Desktop** (real KAI Scheduler, fake GPU nodes; nothing to install or create):
```powershell
.\deploy\k8s\dev-cluster.ps1            # about 2 min first time (about 1 GB of images); re-run to repair or update
$env:KUBECONFIG = "$HOME\.pact\pact-dev.kubeconfig"
kubectl get nodes; kubectl get queues   # kubectl ships with Docker Desktop
```
* What it creates:
  * a container `pact-k3s` with the API on 127.0.0.1:6550;
  * KAI Scheduler, KWOK and fake-gpu-operator;
  * the platform RBAC.
* Docker Desktop's own Kubernetes does **not** need to be enabled. Other containers are left alone.
* Connect the platform to the cluster:
  1. Start uvicorn (3.3) **in a terminal where `$env:KUBECONFIG` is set as above**.
  2. Create simulated nodes and route their pool to the cluster:
     ```powershell
     .\scripts\pact.ps1 nodes simulate dgx-a --pool twin --gpu-model a100-80-pcie --count 8
     .\scripts\pact.ps1 settings set cluster 'kubernetes_pools=["twin"]' kube_context=pact-dev
     ```
     The demo seed (3.3) already creates pool `twin` nodes.
  3. Submit jobs to pool `twin`, from the console or with `pact submit`, then watch:
     ```powershell
     .\scripts\pact.ps1 k8s                       # mode hybrid, cluster version, pods, last error
     kubectl get pods -A -l pact.io/workload -o wide
     kubectl get podgroups -A
     kubectl describe pod -n pact-<project> <pod> # KAI events: reclaim, gang waiting, binding
     ```
* After adding a simulated node with a **new shape** (another GPU model or count), refresh the fake GPUs:
  `.\scripts\pact.ps1 k8s gpu-values > gpu.yaml; .\deploy\k8s\dev-cluster.ps1 -GpuValues gpu.yaml`
* Other options:
  * `-Monitoring` adds Prometheus and Grafana.
  * `-Delete` removes the cluster, its volume and the kubeconfig.
  * `docker volume rm pact-helm-cache` clears the helm cache.
* WSL or Linux: `bash deploy/k8s/dev-cluster.sh`. It uses k3d and helm and prints install hints.

**3.5 Join a real GPU** (NVIDIA driver required). Follow `deploy/agent/README.md`:
1. Run `nvidia-smi`.
2. Create `.venv-agent` with `deploy/agent/requirements-agent.txt`.
3. Install CUDA PyTorch: about 3 GB, `pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128`.
4. Run `.\scripts\pact-agent.ps1 doctor`.
5. Register with a join token from an admin.
6. Run the agent.

Until the server is hosted (task H2), this only works on the same machine or LAN as the server.

**3.6 Data:** the twin reads `PACT-Compute-data-preflight/` at the repo root (committed, hashed). Do not re-save those files: CRLF conversion breaks their SHA-256 manifest.

### 4. Task board

- [x] 18 December 2026 · Sohan progress log — added CPU inference with sixteen occlusion comparisons, model setup and local five-role browser preflight. See [inference evidence](reports/sohan/2026-12-18/cpu-demo.html). No deployment, device jobs or account privilege changes.

- [x] 18 December 2026 · Sohan progress log — independent and replay smoke on one laptop, demo walkthrough, sandbox calculator, operations, producer links, CLI search and offline study. See [checks](reports/sohan/2026-12-18/README.md). Physical execution, T07/T10/T25 and multi-host acceptance remain open.

- [x] Specify the Cluster and slicing lab and record the offline OpenB admission comparison in EL_VALIDATION_ROADMAP.md §12.
- [ ] Implement and verify T21–T27 before offering physical sharing or hybrid execution.

- [x] Add the [teacher validation roadmap](EL_VALIDATION_ROADMAP.md), meter explanation, admin command examples and embedding search.
- [ ] Execute remaining roadmap gates, starting with offline idle attribution, settlement and replay controls before changing production billing.

- [x] Publish the anonymized 17 Dec physical study from the Results page.

Legend:
* Priority: **P1** first, **P2** next, **P3** if time allows.
* Owner: **T** = teammate (you), **R** = repo owner (accounts and decisions only), **T+R** = together.
* Each task lists what to do and when it is done.
* Plan references (§) point to `PACT-Compute_Plan_v3.md`.

#### H: Hosting and production (plan §5 phase E)
- [ ] **H1 (P1, R then T)** Fresh PostgreSQL for v2.
  - [ ] R: create a new free Neon project or branch and share its URL privately. **Not** the existing team database.
  - [ ] T: `alembic upgrade head` on it.
  - [ ] T: run the API against it and seed the demo.
  - [ ] T: write down any SQLite/PostgreSQL difference found.
  - Done when the demo runs on PostgreSQL and `alembic check` is clean.
- [ ] **H2 (P1, T+R)** Hosted server reachable by teammates.
  - [ ] R: decide the host (always-on PC first; or an Oracle Always Free ARM VM).
  - [ ] R: create the Tailscale tailnet and invite teammates.
  - [ ] T: run the API there as a service, using the root `Dockerfile` or a venv.
  - [ ] T: HTTPS via `tailscale serve`.
  - [ ] T: set `PACT_URL` to the HTTPS name.
  - [ ] T: set `PACT_ADMIN_PASSWORD`, `PACT_RUNNER_TOKEN`, `PACT_SIGNING_SECRET` and `PACT_K8S_WEBHOOK_KEY` in the server's `.env` (random values, never committed).
  - [ ] T: set `PACT_SECURE_COOKIE=1` behind HTTPS.
  - Done when a teammate's browser on another network logs in.
- [x] **H3 (P2, T)** Deployment as code. (16 Dec 2026, `sasha/batch-3-deploy-ui-sim`; `deploy/COMPOSE.md`)
  - [x] `docker-compose.yml` with API + PostgreSQL. **MinIO skipped:** its official images are no longer available; artifacts stay in the `pact-data` volume. No replacement was added.
  - [x] Health checks.
  - [x] A one-command start (after creating `deploy/compose.env` once with `deploy/new-compose-env.ps1`).
  - Done when a fresh machine runs it with `docker compose up`.
- [ ] **H4 (P2, T)** Backups.
  - [ ] Nightly `pg_dump` with rotation.
  - [ ] A restore drill into a scratch database, documented in `BACKUP_RESTORE.md`.
- [ ] **H5 (P3, T+R)** OIDC sign-in.
  - [ ] R: create a Google or GitHub OAuth app.
  - [ ] T: login via OIDC that maps to existing members.
  - [ ] T: keep the password + MFA path.
  - [ ] T: tests.
- [x] **H6 (P3, T)** Observability. (12 Dec 2026, `sasha/batch-1`; run live on 16 Dec 2026 through the Compose `monitoring` profile with simulated GPUs. Open: the Provenance filter with a real GPU next to simulated ones)
  - [x] Scrape `/api/v2/metrics` (DCGM-compatible names) with Prometheus (`deploy/monitoring/prometheus.yml`, read-only auditor token from a file).
  - [x] Add a Grafana dashboard JSON to `deploy/` (`deploy/monitoring/grafana-pact-gpus.json`).
- [x] **H7 (P3, T)** Helm chart for the platform itself (API + controller) in `deploy/helm/`. (16 Dec 2026, `sasha/batch-3-round-2`; `deploy/HELM.md`; live on the dev cluster with simulated GPUs)
  - [ ] **OWNER REVIEW:** the chart runs ONE pod, not the separate API and controller Deployments of the plan (section 6, 16 Dec 2026).

#### R: Real GPUs and the novelty evaluation (plan phase D)
- [ ] **R1 (P1, every GPU owner)** Join a real GPU through the hosted server (3.5). *(Partial, 13 Dec 2026, Teammate A, branch `TEAMMATE-A`: GTX 1650 joined a local server; gemm-burn verified. Open: resnet50-train/embeddings acceptance, reclaim/resume, and the same on the shared tailnet server.)*
  - [x] Run `gemm-burn` → `pact verify` shows L1–L5 verified. (GTX 1650, local server, 13 Dec 2026)
  - [ ] Run `resnet50-train` → progress, metering lines and credits appear.
  - [x] Note the GPU model, driver, CUDA version and any error in the progress log.
- [ ] **R2 (P1, T)** Measure every template on real GPUs. *(Partial: `scripts/measure_templates.py` exists; `reports/real-gpu/gtx-1650-2026-12-13.json` has 3 gemm-burn runs only. Catalogue and centroids not updated yet.)*
  - [ ] Measure throughput, energy per unit of work and VRAM.
  - [ ] Update `perf_estimate` and the catalogue.
  - [ ] Fit fingerprint centroids with `verification.fit_centroids` on the real telemetry.
- [ ] **R3 (P1, T)** Implement L6 spot re-execution. *(Code and tests done, 13–15 Dec 2026, branch `TEAMMATE-A` + review fixes. Open: the real two-GPU check, HANDOFF_TEAMMATE_A.md §5.4.)*
  - [x] Sample a finished batch at `reexecution_base_rate`, scaled down by reputation.
  - [x] Re-run it on another node and compare the outputs/hashes.
  - [x] A mismatch disputes the intervals and cuts reputation (after a third-node majority; with no third node nobody is blamed).
  - [x] Tests.
- [x] **R4 (P2, T)** Sybil detection. (12 Dec 2026, branch `sasha/R4-sybil-detection`)
  - [x] The same GPU UUID claimed by two nodes or accounts is flagged as an integrity finding and blocked from grants. Board serials are not collected by the agent yet, so only the UUID is compared.
  - [x] Tests (`tests/test_platform_sybil.py`).
- [x] **R5 (P2, T)** Verifier evaluation for the report. Run each case with fixed seeds and report detection and false-alarm rates per layer: *(15 Dec 2026, branch `sasha/R5-verifier-eval`: `scripts/verifier_eval.py`, results and findings in `reports/verifier-eval/`. CPU numbers measured; GPU telemetry and GPU challenge times modelled. Open: re-run on real telemetry from R2.)*
  - [x] honest agent;
  - [x] replayed telemetry;
  - [x] CPU-only "GPU";
  - [x] wrong GPU model;
  - [x] throttled GPU.

#### C: Real-time (plan phase C; the mentor's "the dashboard alone isn't saying much")
- [x] **C1 (P1, T)** Server push. (12 Dec 2026, branch `sasha/batch-1`)
  - [x] Add `GET /api/v2/stream` (Server-Sent Events): job events, telemetry ticks, alerts, ledger lines (metering lines; `platform/feed.py`).
  - [x] Authorize it per role, like the REST routes, and add it to `tests/v2_policy.py`.
  - [x] The console uses it, with polling as the fallback (`frontend/src/live.ts`, `useV2(path, pollMs, topics)`).
- [x] **C2 (P2, T)** Live carbon. (12 Dec 2026, branch `sasha/C2-live-carbon`)
  - [x] Fetch GB carbon intensity from the free NESO API (no key), cached, with the existing file as fallback (`carbon.gb_feed`, `GET /api/v2/carbon`).
  - [x] Show it on the energy page (there is no separate energy page: *Usage and budgets* → Grid carbon now).
  - [x] The twin can use the live series (`carbon: live` in the run settings; the result records `carbon_source`).
- [x] **C3 (P2, T)** Budget forecasting. (12 Dec 2026, branch `sasha/C3-budget-forecast`)
  - [x] Projected empty date per project (*Usage and budgets* → Project credits) and per budget (when its limit is reached).
  - [x] Alerts at 50/80/100 % (100 % always alerts, also for budgets saved with the old 95 % default).
  - [x] Discord notification channel: the monitoring webhook (`pact settings set monitoring webhook_url=<Discord webhook URL>`) now sends a Discord-compatible `content` field, carries budget alerts too, and is sent in the background. Email is not done: it needs a mail account (SMTP) the team does not have.

#### U: UI redesign (plan §4: four workspaces by role; agree the look with the repo owner before building)
- [ ] **U1 (P1, T)** Shell and design kit.
  - [ ] Role-aware workspaces: *My compute*, *My machines*, *Control room*, *Lab*.
  - [ ] `src/ui/` kit (Stat, Meter, StatusDot, LiveChart, EntityDrawer, DataTable).
  - [ ] Ctrl+K command palette (`cmdk`).
  - [ ] Dark and light themes.
  - [ ] Move the old exchange and research pages into Lab.
- [ ] **U2 (P1, T)** *My compute*.
  - [ ] Request-GPU wizard: template → size → duration → live price/wait estimate.
  - [ ] Live job page: progress, streaming utilisation/power chart, verification chips L1–L6, log tail, metering lines. *(Partial, 12 Dec 2026, `sasha/batch-1`: metering lines added to the existing workload page, live via `/api/v2/stream`. Progress, chart and log tail already existed. Verification chips L1–L6 not done: the Verification panel lists L1–L5 and L6 does not exist yet, see R3.)*
  - [ ] Budget burn-down.
- [ ] **U3 (P1, T)** *Control room*.
  - [ ] Fleet map: node → GPU → slice tiles coloured by occupant.
  - [ ] Allocation Gantt per GPU.
  - [ ] KAI queue tree with quota/used/borrowed bars.
  - [x] Per-person page with an auth timeline. (12 Dec 2026, `sasha/batch-1`: `#/platform/people/<id>`, linked from People and access)
  - [ ] Alerts board.
- [x] **U4 (P2, T)** Cluster builder. (16 Dec 2026, `sasha/batch-3-deploy-ui-sim`; `#/control/builder`; its Playwright step comes with U6)
  - [x] Pick nodes → pool → slicing layout (MIG/fractions) → quotas.
  - [x] Preview the YAML, then apply (through `POST /api/v2/cluster/build`, which shows the state *after* the change; `/k8s/manifests` only knows the current one).
- [ ] **U5 (P2, T)** *My machines*.
  - [x] Connect-a-GPU flow with a copyable agent command and a live "waiting for your machine" status. (12 Dec 2026, `sasha/batch-1`, inside the existing *Enroll a real GPU* panel)
  - [ ] Per-GPU live cards, earnings, reputation, downtime.
- [x] **U6 (P2, T)** Tests and help. (16 Dec 2026, `sasha/batch-3-deploy-ui-sim`)
  - [x] One Playwright flow per role (`frontend/e2e/platform-roles.spec.ts`; how to run: section 3.2).
  - [x] Axe accessibility checks (`frontend/e2e/accessibility.spec.ts`).
  - [x] Rewrite `help/content.ts` per workspace.

#### S: Simulation at scale (plan phase F)
- [x] **S1 (P2, T)** Replay the openb trace in real time into the KWOK cluster with 100–500 fake nodes, through KAI. (17 Dec 2026, `sasha/batch-3-round-2`: 20 nodes twice, 100 nodes once; larger sizes do not fit on a 16 GB laptop. SIMULATED nodes and GPUs, REAL KAI. Results: `reports/s1/README.md`)
- [x] **S2 (P2, T)** Compare the embedded twin's decisions with the real KAI's on the same trace. (17 Dec 2026, `sasha/twin-validation-3d`: twin replayed on the exact S1 slices and compared with the recorded KAI runs, not a new live run. Results: `reports/twin-validation/README.md` section 5)
  - [x] Utilisation.
  - [x] Wait time.
  - [x] Reclaim count.
  - [x] Fixed seeds.
  - [x] A results table.
- [x] **S3 (P3, T)** Carbon-aware policy on the live NESO series vs. the baseline. (12 Dec 2026, `sasha/batch-1`; in the embedded twin: `carbon_aware`, `carbon_defer_hours`)

#### G: GPU driver and CUDA depth (plan phase G)
- [ ] **G1 (P2, T)** NVML per-process accounting in the agent (which PID used which GPU, and how much); use it in verification. *(Code and tests done; process check `ok` on the GTX 1650 GEMM. Open: the manual `shared` check with a second GPU program.)*
- [ ] **G2 (P2, T)** Nagios checks for XID errors, ECC errors, thermal throttling and PCIe link width. *(Code and tests done, plus drain on a CRITICAL agent XID/ECC result. Real node: thermal and idle PCIe OK, ECC and XID UNKNOWN on Windows. Open: PCIe under load recorded.)*
- [ ] **G3 (P3, T)** Real fractions on consumer GPUs. *(Partial: honest `fraction_mode` label, `try_alloc_gb` check; no native Linux host for MPS.)*
  - [ ] Set CUDA MPS active-thread percentage and a memory limit per fractional job. (native Linux only; not done)
  - [x] Show that the limit holds. (GTX 1650: a 50 % share refused 3 GiB with 3.22 GiB free, 13 Dec 2026; the end-to-end scheduled fraction job is still open)
- [ ] **G4 (P3, T)** Admission check: driver ↔ CUDA ↔ compute capability compatibility, with a clear refusal reason.

#### P: Phase-1 governance loop on the platform
- [x] **P1 (P1, S)** Contract-grounded agreements between producers and consumers. (17 Dec 2026, `sasha/contract-agreements`)
  - [x] Offers from GPU owners (pool, share, count, price per GPU-hour, window, price history); a producer may offer only a pool whose machines are all theirs.
  - [x] Plain-English agreement compiled by the Phase-1 contract compiler (`pact.policy`) and the shield grammar; every clause keeps its source span; unmatched or organisation-wide sentences are rejected with a reason, never guessed.
  - [x] Agreement protocol automaton (drafted, compiled, accepted, active, completed/breached, declined, cancelled) with an independent trace checker and a SHA-256 terms digest.
  - [x] Enforcement: acceptance creates the grant; shield clauses apply only to work on that grant (admission and placement); the total-charge clause caps admission; metering charges the pinned price.
  - [x] Clause-level compliance audit with an explanation that quotes each clause; Completed or Breached at the end of the window.
  - [x] CLI: `pact offers [list|publish|price|withdraw|audit]` and `pact agreements [list|check|propose|show|audit|accept|decline|cancel]` (`tests/test_platform_cli_agreements.py`).
  - [x] Producers' pricing automata (`pact.audit.analyze_offers`) as `/offers/pricing-audit` and the `price_signalling` integrity detector.
  - [ ] Carbon clauses (`prefer lower-carbon execution`, carbon limit, grid zone) are recorded but not enforced yet; wire them to the carbon-aware deferral of S3.
  - [ ] Temperature and reputation clauses are enforced at placement but cannot be audited afterwards (placement-time readings are not stored).

#### Workloads
- [ ] **W1 (P3, T)** Add Stable Diffusion inference and a small real dataset (CIFAR-10 or Imagenette) download with a checksum.

### 5. Known pitfalls
* Windows PowerShell 5.1 can corrupt UTF-8 files with `Get-Content` / `Set-Content`. Edit with an editor or Python.
* The console's cross-site guard compares the browser origin with `PACT_URL` exactly.
* Kubernetes needs these settings, all set by `dev-cluster.ps1` (see `deploy/k8s/README.md`); without them, fractions or gangs break:
  * KAI with an empty `gpuFractionRuntimeClassName`;
  * fake-gpu reservation namespace `kai-resource-reservation`;
  * KWOK's `pod-complete` stage removed;
  * gangs use `kai.scheduler/batch-min-member`.
* The API calls `kubectl` with the `KUBECONFIG` of the terminal it was started from.
* Simulated telemetry is labelled `simulated`, and the console says so. Do not present it as real measurements.
* `/api/v2` ignores the console's workspace switch: a member who switched to another workspace with `/api/v1/session/workspace` still gets their home workspace and role on `/api/v2` (and in the GPU platform pages). Not a privilege escalation, but confusing; deciding whether v2 should follow the switch is open.
* Both sign-in endpoints must stay on `platform/identity.login`; a separate password check would bypass the lock, suspension and MFA again.
* Since that change the old console's sign-in and every `/api/v1` request read the v2 tables `p_user_profiles` and `p_session_meta`. A PostgreSQL database still at migration 0008 (for example the `pact-campus` Neon project) must get `alembic upgrade head` (0009) before this code is deployed, or console sign-in fails. SQLite creates the tables at startup.
* `/api/v2/stream` limits each person to 3 open streams **per API process**; with several API replicas the limit is per replica.

### 6. Progress log
- 2026-12-18 (Sashank's agent, branch `sasha/el-integration-1217`): signed work contracts with a sandbox ledger, private image files, rule traces and an independent runtime monitor, six separate verification cards, studies for the five research questions, sharing tests T22 and T24 to T27 in simulation, a redacted CSV export, and the pages `#/lab/checks` and `#/compute/images`. Training now resumes exactly after a kill (T16, processor only, `reports/checkpoint-recovery/`). No physical GPU run. Settlement on the real wallet is unchanged.
- 2026-12-17 (side session, branch `sasha/live-collusion-watch`): **live collusion watch** at `#/lab/collusion` (Lab > Automata research). `campus/live.py` runs the seeded campus market one hour at a time (`LiveMarket`, with two producers it reproduces `market.run_episode` exactly; tested) for three producers, with an online detector: each producer's L* automaton (AALpy) and motif score, the current state stepped with every price, a live probe every 24 h on two forks of the market (rival undercuts once vs untouched), and the passive price-signalling test (`audit.analyze_offers`) on the stream. A pair that both punish raises an alert; it appends one hash-chained audit entry `integrity.collusion_alert` and the Integrity scan shows it as a `collusion_watch` finding (new detector). Routes: `POST /api/v2/collusion/watch`, `.../{id}/step`, `.../{id}/control` (any signed-in user, owner-only sessions in memory, 404 for others) and `GET /api/v2/collusion/offers` (READ_ALL, the real producers' offer prices with the pricing audit). Baselines side by side with the RQ3-calibrated thresholds (markup 0.2, impulse 0.6, motif 0.5). Rule shield = RQ5 template "price at most 1.2 credits in deadline weeks". **Measured (seed 1, default cast A, B scripted reward-punishment + C competitive):** alert at hour 43; A and B confirmed (motif 1.0, every applicable probe 0.6 x6 vs 1.6 x6 untouched), C never probed (never holds a high price) and never flagged; switching B to competitive clears the alert; C as scarcity pricer: markup threshold 189 false-alarm producer-hours by hour 260, impulse 0, motif 0; C as follower: markup 96, impulse 0, motif 0. Shield on over 3 weeks: deadline prices 1.6 -> 0.60, welfare 3481 -> 4346, alert still raised (it limits harm, not the strategy). **DECISION (agreed with the owner's session): the default cast is scripted reward-punishment bots, not Q-learners**, because the Q-learners do not learn punishment in this market: L* motif scores 0.17/0.25 for the seed-113 tables used in the labs, max 0.38 over 10 more seeds at 300 episodes, 0.0-0.33 over 5 seeds at 1000 episodes (rule 0.5); they do raise prices (deadline price index 0.66-1.26), matching RQ3. They are the one-click "Q-learning pair + competitive" preset that shows the threshold's false alarm. Do not claim that our Q-learners learn collusion. Tests: `tests/test_collusion_watch.py` (11), `frontend/test/collusion.test.ts` (4); `conformance.enforcer` now exposes its cooldown memory (`last_change`) so a fork can copy it.

- 2026-12-17 night (owner's agent, branch `sasha/calibration-carbon`): **EL plan §1 and §8.** (A) `platform/calibration.py` fits the simulated GPUs to real telemetry: an anonymised fixture `reports/calibration/real-telemetry.csv` (1,535 10 s NVML aggregates exported read-only from the faculty-demo `p_telemetry`: RTX 4050 idle + light desktop load, GTX 1650 idle + one gemm-burn) gives a zero-inflated AR(1) utilisation per workload, power and clock lines, a first-order thermal model (GTX 1650: tau 111 s; RTX 4050 unidentifiable) and roofline scaling to A100/H100/V100 from the passports. `calibration.json` (deterministic, `scripts/fit_calibration.py`); `simulated.py` and the twin use it; samples carry `source: calibrated:<fit id>`. Leave-one-GPU-out (`reports/calibration/validation.md`): power MAPE 196 % GTX->RTX (MAE 4.3 W) and 51 % RTX->GTX (MAE 2.4 W) vs 411 % / 189 % for the old hand-set model; idle-util KS 0.018 / 0.014; temperature MAPE 21.8 % (2.0 % with the site's own ambient; old model 4.7 %). GTX gemm-burn power on the held-out 13 Dec runs: MAPE 15.7 % (old model 223 %). L4 burn and idle centroids refitted on real windows: 0 false flags before and after on 195 real windows and 3 held-out runs; **the RTX ResNet 2/21 case cannot be re-scored: its telemetry was never kept.** No ResNet/BERT traces exist, so those profiles are tagged summary/modelled. (B) `platform/carbon_aware.py`: energy (metered) x PUE 1.58 (Uptime 2023, modelled) x NESO intensity (India 716 g/kWh offered, marked unverified until checked against CEA) = gCO2 per interval and per job with a run-immediately counterfactual; v2 scheduler defers batch/training jobs submitted with `finish_within_hours` to the cleanest slot before their deadline (interactive/inference never wait; decision + event recorded). Routes `/api/v2/carbon/footprint`, `/carbon/receipts/{id}`, `POST /carbon/plan`, `/calibration` (in `v2_policy.py`); pages `#/lab/carbon` (rebuilt) and `#/lab/calibration`; registry entries. `scripts/carbon_eval.py` (openb + NESO, 8 nodes, 36 h, load 0.5, 20 paired seeds): job CO2 saved 4.65 % (95 % CI 3.57-5.78), p95 delay 2.75 h -> 6.80 h, deadline misses 5.8 % -> 12.3 % (herding into the cleanest slot: a capacity-aware plan is the open next step). Tests: `test_calibration_carbon.py` (10) + registry test; touched files and authz/twin suites pass; frontend build clean, 71 tests pass.
- 2026-12-17 · Sohan · Added real, simulated and hybrid cluster planning and the slicing test matrix. Embedded scheduler only, 800 OpenB requests, 300 whole versus 382 trace-precision placements. No physical sharing changes.

- 2026-12-17 · Sohan · Added billing rounding and review indicators without changing settlement, admin CLI panels, image similarity and the release roadmap. Local MobileNet CUDA fixture passed. Multi-owner v2 input transfer, unit tariffs, live S2 and the full mixed run remain open.

- 2026-12-17 · Sohan · Physical report in frontend/physical-study.html. Keep the 21 host jobs separate from archived S1, campus, verifier and twin runs. Raw process and device records stay local.
- 2026-12-17 (Teammate B, branch `sasha/batch-3-round-2`): stopped after Task 8. `TEAMMATE_A_FINISH.md` rewritten as a short record of the state (done, not done, open bugs, team decisions, demo notes). Documentation only, no tests run for this change. Not started: Task 9 (S2). Blocked without an NVIDIA GPU: Tasks 2 and 10.
- 2026-12-17 (Teammate B, branch `sasha/batch-3-round-2`): **S1 done** with `scripts/replay_openb_k8s.py` and `scripts/replay_report.py`; report, data and charts in `reports/s1/`. SIMULATED nodes and GPUs, REAL KAI v0.19.2. 20 nodes (105 GPUs, 607 jobs, 4× speed, 8 projects): GPU allocation 86.4 % and 86.6 % in two runs. 100 nodes (501 GPUs, 2,681 jobs, 1× speed, 16 projects): 78.9 %. Sizes ran with different settings, so do not read a scaling trend from them. No schema or billing change.
- 2026-12-17 (Teammate B): two Kubernetes bugs fixed, each with a failing test first. (1) A job without a pool is no longer placed on a Kubernetes pool's GPU behind KAI's back; if it cannot be placed it says why and which pool to choose (`POOL_REQUIRED`). (2) Draining, maintenance and retiring now cordon a simulated node on the cluster; checked live with KAI. A manual `kubectl cordon` of such a node is undone by PACT, because PACT's own state counts.
- **WARNING FOR DEMOS: do not cancel a job that is waiting in KAI.** PACT shows it as cancelled, but its Job stays on the cluster, and KAI can still start it later without PACT knowing. Not fixed (Sashank's decision, 16 Dec 2026).
- FOUND, not fixed (S1): (1) a simulated job evicted by KAI starts again from zero, although the message says that it resumes from its checkpoint; (2) if KAI evicts a pod before it has a node, PACT can mark the whole job failed; (3) a job that PACT marks failed, or that ends in the moment of an eviction, stays on the cluster and can keep getting GPUs; (4) PACT notices only about half of KAI's evictions; (5) at 100 nodes one controller cycle takes up to half a minute, because `kubectl` calls run one at a time inside the database transaction, and the API then answers some requests with 500.
- DECISION (needs review): retired nodes are only cordoned on the cluster, not deleted, because deleting would need a new permission (`delete` on nodes). Replay speeds and project counts: 4× with 8 projects at 20 nodes, 1× with 16 projects at 100 nodes, because PACT cannot send jobs faster and a project may hold 200 Jobs at most.
- 2026-12-16 (Teammate B, branch `sasha/batch-3-round-2`): H7 done: chart `deploy/helm/pact`, guide `deploy/HELM.md`, image target `cluster` (the app plus kubectl v1.35.11; the Compose image is unchanged), tests `tests/test_helm_chart.py`. No backend, billing or schema change. Verified live on the dev cluster (k3s v1.35.11, KAI v0.19.2) with a throwaway PostgreSQL 16 and **SIMULATED** GPUs: install from an empty namespace, migrations at 0009, sign-in, one simulated job on the built-in scheduler and one placed by KAI through the pod's own kubectl. Also: a missing Secret or key stops the install with a message; a failed first or later migration changes nothing, the old pod keeps serving, and the same command works once the cause is fixed; a migration stopped halfway left no table behind; 3 minutes without the database gave 0 restarts; jobs, metering and `/data` survived pod loss, upgrade, rollback, uninstall and reinstall. After the test the cluster's objects and the `pact-*` priority classes were exactly as before. Backend 767 -> 770 passed, 11 -> 21 skipped (10 new tests need helm or Docker; they pass there); frontend 65; browser 22.
- **DECISION (OWNER REVIEW NEEDED): the chart uses one pod instead of two.** Why: live GPU telemetry is kept in the memory of one process (`inventory.HUB`), and the controller judges each 10 seconds of GPU time once and charges only `verified` time. In a separate controller pod it would depend on summaries the API may not have written yet, so real GPU time could stay unverified; simulated charts, controller status and twin runs would be missing or wrong. From the code; a split was not tried. Cost: a short outage at each upgrade, no extra API replicas. **Before it can be split:** (1) telemetry where every process can read it, and an interval judged only when its telemetry has arrived or a deadline has passed (touches metering); (2) controller, Kubernetes and twin status in the database; (3) artifacts, logs and twin results in shared storage. Details: `deploy/HELM.md`.
- FOUND, not fixed (H7): (1) PACT's cluster rights let it create Jobs in any namespace, so its administrators are in effect cluster administrators; the chart leaves cluster access off by default; (2) projects' namespaces, KAI queues and simulated nodes stay on the cluster after an uninstall.
- 2026-12-16 (Teammate B, branch `sasha/batch-3-deploy-ui-sim`): handed the branch over to Teammate A (Nithesh). Start file: `TEAMMATE_A_FINISH.md` (setup, what is done, what is left in order, open bugs). Documentation only, no tests run for this change. Not started: H7, S1, S2. Blocked without an NVIDIA GPU: linking Teammate B's GPU and the two-node L6 check.
- 2026-12-16 (Teammate B, branch `sasha/batch-3-deploy-ui-sim`): U6 done. `scripts/e2e.py` runs 22 browser tests on a throwaway server: journeys for administrator, operator, researcher, GPU owner and auditor with what the server must refuse, role guides against the real screens, and axe. Two full runs on new databases: 22 passed each; journeys also pass twice on one database. Axe (WCAG 2.2 A and AA): 23 screens and steps, dark and light, 78 scans, no violation of any level; no sideways scrolling at 320 px. Fixed on the way: pale blue text in the light theme, unreadable labels on fleet tiles and timeline bars, small job links, tables only a mouse could scroll, cards wider than a small phone, and the phone menu losing keyboard focus. Backend 755 -> 767 passed, 10 skipped; frontend 64 -> 65.
- 2026-12-16 (same), old browser specs: `roles.spec.ts` and `session.spec.ts` updated to the new console (sign-in heading, home pages, account menu; the what-if test now registers the runner inventory it needs instead of relying on a GPU machine). No test was removed and no assertion weakened. **NOT RUN: `exchange.spec.ts` and `workspace.spec.ts`**, which need a real NVIDIA GPU; their sign-in steps are updated and `workspace.spec.ts` was checked up to the point where it waits for the GPU. `frontend/rc-e2e/` (release-candidate suite) was not touched and still expects the old console.
- 2026-12-16 (same): auditors can sign in to the console (the form's workspace list left them out), and are read-only: membership in a project, even as lead, no longer lets them submit, cancel or resume jobs, request GPUs or change members. `GET /metrics` with the monitoring token still works.
- FOUND, not fixed (outside U6): (1) **the console and the CLI have no way to change your own password or turn on MFA**; only the API does (`POST /api/v2/me/password`, `/me/mfa/begin`, `/me/mfa/confirm`), although section 3c of `TEAM_HANDOFF.md` expects everybody to do it; (2) every GPU tile in the Control room has the amber "degraded" border, because the page expects health `healthy` and the server says `ok`; (3) the Resume button appears for failed and cancelled jobs, but the server only resumes suspended ones; (4) projects and departments can only be created through the API; (5) `tests/test_authorization_matrix.py` only works when it is the first test file to import the app.
- 2026-12-16 (Teammate B, branch `sasha/batch-3-deploy-ui-sim`): U4 done: page `frontend/src/builder.tsx` + `builder-plan.ts`, route `POST /api/v2/cluster/build` (`platform/builder.py`), help text, tests (`tests/test_platform_builder.py`, `frontend/test/builder-plan.test.ts`). All changes are saved together or not at all; the preview is rolled back; Apply checks everything again and is refused if nodes, GPUs, quotas or Kubernetes settings changed since. Operators cannot change quotas or the Kubernetes switch (403 from the server). Verified in Edge on the dev cluster (k3s v1.35.11, KAI v0.19.2): built pool `shared-a100` (8 simulated A100, fractions, quota 4) by keyboard only; `kubectl` and `pact k8s` show the node and queues; two 0.5-GPU jobs ran on one GPU. No serious or critical axe findings on any step in both themes; no sideways scrolling at 360 px. Backend 713 -> 755 passed, 10 skipped; frontend 57 -> 64.
- 2026-12-16 (same): fixed the Kubernetes sync. A simulated node was marked synced before `kubectl apply`, so a failed apply was never retried and a recreated cluster stayed empty. The controller now compares with the cluster itself (details: `deploy/k8s/README.md`). Live: after stopping the cluster, the node appeared 14 s after it started again; after recreating it (new cluster id), nodes and queues came back by themselves. The check takes about 0.2 s per cycle, outside the write lock; with the cluster stopped there were 37 cycles in 75 s (normal is one per 2 s), one log line, no audit entries. Timeouts of `kubectl` no longer abort the whole cycle.
- **TEAM DECISION NEEDED:** jobs on a recreated cluster are not requeued (decided for now: it would change scheduling and charging). Seen live: such jobs stay "running" in PACT with nothing on the cluster and **keep being charged** until they finish; a job that had not started would wait until someone cancels it. Options: requeue them, stop and refund them, or only alert.
- FOUND, not fixed (outside U4): (1) a job without a pool, in a project without a default pool, can be placed by the built-in scheduler on a GPU of a Kubernetes pool, which KAI does not know about (from the code; not reproduced); (2) draining or retiring a simulated node is not passed on to Kubernetes, so KAI can still place work there (from the code); (3) auditors cannot sign in through the console form (known).
- DECISION (needs review): one all-or-nothing route instead of several small ones. Alternative: a "move node" route plus the existing sharing, quota and settings routes. Why: a failure halfway would leave a half-built pool, and a preview of the result would not be possible.
- DECISION (needs review): a pool changes its scheduler only when it has no unfinished jobs, and agent (real) nodes are refused in Kubernetes pools, because KAI cannot see them. GPU layouts are not enforced by KAI; the page says so.
- 2026-12-16 (Teammate B, branch `sasha/batch-3-deploy-ui-sim`): H6 run live. Compose profile `monitoring` (Prometheus 3.17.0, Grafana 13.3.3, both on loopback, data source and dashboard provisioned, Grafana password from `compose.env`, scraper token of a read-only auditor in the gitignored `pact-compute/deploy/monitoring/secrets/pact-token`; the token gets 403 on a write). Target `pact-gpus` UP (no failed scrape in an 8-minute window). 8 of 10 panels show data for 11 **simulated** GPUs and match `/api/v2/metrics`; values of busy GPUs changed on nearly every 15 s scrape. Two panels are empty: *XID errors* (no code path puts XID into the metric samples, for real GPUs either) and *Memory copy utilisation* (real GPUs only). Node filter: dgx-a 8 series, dgx-b 3; Provenance: simulated 11, real 0. History survives `down`/`up`. Fixed: *Memory used* showed MiB as decimal MB (test added). Screenshot: `reports/monitoring/grafana-simulated-2026-12-16.png`. Backend 708 -> 713 passed, 10 skipped; frontend 57. Open: a real GPU on the dashboard (no NVIDIA GPU here).
- FOUND, not fixed (outside H3/H6): (1) after a workload ends, `/api/v2/metrics` and the fleet map keep showing that GPU's last busy sample, so *Mean utilisation* and *Total GPU power* count idle GPUs as busy; (2) XID never reaches the metrics (agent, Teammate A); (3) with `kubectl` on PATH but no cluster configured, `kubectl` hangs, its `TimeoutExpired` is not caught (`GET /api/v2/k8s/status` fails) and 5 tests time out; run the suite without Docker's `kubectl` on PATH; (4) changing `PACT_SIGNING_SECRET` in the environment after the first start has no effect, because `local-credentials.json` in the state directory wins, unlike what `TEAM_HANDOFF.md` §3b says.
- DECISION (needs review): Compose uses its own `prometheus.compose.yml`; `prometheus.yml` stays as it was for a Prometheus outside Compose. Alternative: one file with the target changed. Why: changing it would break the documented use without Compose. A test keeps the two in step.
- 2026-12-16 (Teammate B, branch `sasha/batch-3-deploy-ui-sim`): H3 done. `docker-compose.yml` (API + PostgreSQL 16), `deploy/compose.env.example`, `deploy/new-compose-env.ps1` (creates the gitignored `deploy/compose.env` with generated secrets), `deploy/COMPOSE.md`, `tests/test_compose_assets.py` (8 tests). Verified on Docker Desktop from empty volumes: both services healthy about 15 s after the containers start, migrations 0001-0009 applied on PostgreSQL 16 (`migrations: current`), console and CLI sign-in, demo seeded (12 simulated GPUs), Control room opened in Edge, data identical after `down`/`up` and after a database restart, dump/restore into a scratch database, full recovery into an emptied copy (`artifacts-verify`: 1 checked, 0 missing), and the same start from a fresh clone. Without `deploy/compose.env`, startup fails with "env file ... not found". Backend 700 -> 708 passed, 10 skipped; frontend 57. Not done: MinIO and the artifact-to-bucket check (skipped, images gone).
- DECISION (needs review): the compose file uses `env_file` only and no `${VAR}` substitution. Alternative: `${VAR}` with `--env-file`. Why: plain `docker compose up` works, and neither a root `.env` nor a shell `PACT_DATABASE_URL` can point the stack at another database. Cost: the database password appears twice in `compose.env` (the script fills both), and secrets a container does not need are blanked explicitly (tested).
- DECISION (needs review): the database health check uses TCP (`-h 127.0.0.1`), unlike the handoff's command. Why: while PostgreSQL initialises an empty volume, a temporary socket-only server already answers the socket check and the API could start too early.

- 2026-12-17 (owner's agent, branch `sasha/contract-agreements` from `main` 8cce586): P1 done. The Phase-1 ideas (contract compiler, producer/consumer market, protocol automaton, behaviour auditor) were only in the legacy v1 modules, which the platform never imported. New `pact/platform/agreements.py`, models `Offer`/`Agreement`, migration 0010 (additive), 12 `/api/v2` routes (all in `tests/v2_policy.py`), hooks in `allocation.submit` / scheduler veto / `tick`, `metering` (pinned price) and `integrity` (`price_signalling`); console page `#/platform/agreements` (offers, clause composer with source highlighting, protocol trace, clause compliance, pricing automata). Tests: baseline 701 passed / 9 skipped (Python 3.14 with torch); after **741 passed / 9 skipped** (8 new in `tests/test_platform_agreements.py`, the rest are the authz matrix over the new routes); 3 head tests moved from 0009 to 0010; `alembic upgrade head`, `alembic check` (clean) and downgrade 0009 / upgrade on SQLite; frontend build clean and 57 tests pass. Checked over HTTP on a loopback server: two of eight sentences rejected with reasons, acceptance created an active grant, a 3-hour job was refused by the agreement's 2-hour clause, metering on the simulated A100 was 100 % verified and the audit showed the clauses kept. Not run: PostgreSQL for 0010.
- 2026-12-17 (owner's agent, same branch): full-stack check on a scratch SQLite server: all 32 parameterless `/api/v2` GET routes 200; all 34 console pages load with no console errors; the `pact` CLI (login, fleet, jobs, verify, monitor, integrity, rules, twin on Alibaba openb, audit --verify) works. Added the missing `pact offers` / `pact agreements` CLI commands (2 tests). **Real GPU mixed with simulated ones:** the owner's RTX 4050 Laptop (driver 610.91, torch 2.11+cu128) enrolled as a bridge node next to 12 simulated A100/H100 GPUs in one fleet (13 GPUs, 1 real); passport 7.06 TFLOPS FP32, 167.8 GB/s. ResNet-50 training (batch 64, 160 px, synthetic labelled images: no dataset downloaded) ran on it at about 96 images/s, 99 % utilisation; L2 challenge passed, receipts intact, physics ok, GPU process ok, but **L4 fingerprint marked 2 of 21 intervals suspect ("looks like inference; declared train")**: the centroids are fitted on modelled telemetry (R2 open). Only verified intervals were charged. A second real job queued with an explained NO_CAPACITY reason. Not changed: `verification.py`, `catalog.py`, the workloads (Teammate A's areas).
- 2026-12-17 (owner's agent, same branch): faculty demo check before the evaluation. **Fixed:** `gpu_task.py` crashed on import (`module 'platform' has no attribute 'machine'`) because, started by file path, `backend/pact` came first on `sys.path` and `pact/platform` hid the standard library's `platform`; this broke the demo's GPU prepare step and the native runner. It now searches its own folder last (`tests/test_gpu_task_imports.py`). `scripts/demo.py` no longer stops the real-GPU join when the optional `agent benchmark` exits non-zero. Checked on the demo (port 8767, copied demo state): all 9 accounts sign in to their workspaces (admin, demo-producer, demo-consumer, demo-consumer-2, demo-reviewer, demo-reviewer-2, asha, ravi, meera); all console pages load for producer, consumer and reviewer with no console errors; the RTX 4050 joins as `lab-rtx` (pool `campus`) next to 12 simulated GPUs and demo-producer's offer is open; a real gemm-burn job on it was VERIFIED (10 signed receipts, physics/fingerprint/GPU-process ok, 7 of 7 intervals verified). Research Lab run (45 jobs, 1 seed) completed; Policy studio compiled a 3-sentence notice (2 clauses, 1 sentence sent to a reviewer); Simulation lab (competitive 0.0, punisher 1.0, Q-learning 0.077 / deadline 0.98, enforced 102 blocked actions, Alibaba-trace demand) and Audit lab (punisher motif 1.0; competitive 0.0) give the expected results. `run_study --offline --only market` and `--only robustness` (real Alibaba demand) reproduced every RQ2-RQ5 value in `campus-study.json` and `campus-robustness.json`; the one exception is the per-row baseline column `random_testing_words_needed`, which is seeded from Python's salted `hash()` and so changes between runs (its summary, 70 of 70 found, does not). The agent log prints `telemetry error: Unknown Error` about once a second on this laptop although sampling, metering and verification work; not reproduced outside the running agent (open, Teammate A's `platform/agent/`).
- 2026-12-17 (owner's agent, branch `sasha/demo-students-in-project`): demo fixes before the evaluation. `demo-consumer` signed in but the GPU platform showed "You are not in a project yet": the exchange puts it in its own buyer organisation (`demo-vision`) and `/api/v2` is scoped to one organisation, so it can never join `vision-lab`. The launcher now creates a platform student `priya` (consumer, member of `vision-lab`, password in `platform-credentials.json`, shown by `demo-accounts.cmd`). The exchange had 0 bookable offers (all seeded offers had expired); the launcher now has demo-producer publish three on `native-gpu` whenever none is open for another hour. Both were applied to the running demo and checked (priya: 797 credits, sees the campus offer, compile dry run OK; demo-consumer: quote on a fresh offer OK). New `DEMO_CHEATSHEET.md`: logins, values per tab, expected numbers, Teammate A over `tailscale serve` (not tried end to end). No automated tests cover `scripts/demo.py`.
- 2026-12-17 night (owner's agent): **teachers' changes, P0 started** (plan `EL_UPGRADE_PLAN.md`, team handoff `TEAM_EL_HANDOFF.md`). CLI for administrators only (write tokens admin-only, `pact login` refuses other roles); `PACT_EXTRA_ORIGINS` so browsers on the demo's ts.net address can make changes; results registry `platform/evidence.py` + `GET /api/v2/results/registry` (31 numbers, each from a committed file with SHA-256, command, provenance, bootstrap 95 % CI); page `#/lab/evidence` "Four objectives and results"; shared XAI kit `help/xai.tsx`. Finding: the paper's "reclaim cut inference p95 wait by 71 %" is the pooled ratio of seed means; the per-seed mean is -57 % (95 % CI -77 % to -36 %, 5 seeds). Four parallel sessions are building §5/§6/§7/§17, §1/§8 and §23 on their own PRs.
- 2026-12-17 (owner's agent): **two real GPUs in two places on one server.** Teammate A's GTX 1650 joined the faculty demo over the team tailnet (demo on the owner's laptop, published tailnet-only with `tailscale serve --bg 8767`; Funnel off) as `nithesh-gtx1650` in pool `campus`, next to the owner's RTX 4050 and 12 simulated GPUs (14 GPUs, 2 real). His side: passport 1.55 TFLOPS, 173.1 GB/s, CUDA challenge 115 ms of a 589 ms deadline. With the RTX 4050 set to `reclaim on`, a `gemm-burn` placed on the GTX 1650 was VERIFIED: 9 signed receipts intact (re-checked with the node key), physics ok, fingerprint ok, 7 of 7 intervals verified; GPU-process check `unknown` (insufficient process coverage on that card). The two-GPU L6 re-execution check is still not run. New `TEAMMATE_B_DEMO.md`: running the demo simulation-only on another PC (`run-demo.cmd -NoGpu`), with the agreement step on the simulated pool.
- 2026-12-17 night (side session, branch `sasha/governance-visuals`): **explainable governance pages (plan §6, §7, §17).** `#/platform/scheduler`: `scheduler.schedule` now records each cycle action (allocate, backfill, consolidate, reclaim, preempt, wait) with its numbers; the embedded controller keeps the last 80 cycles in memory (`platform/cyclelog.py`, not an audit record); queue tree with fair share worked out round by round (`platform/fairshare.py`, KAI proportion method, shown to explain: the embedded scheduler reclaims to quota, not to fair share); preloaded borrow-then-reclaim demo on 4 simulated GPUs (`platform/kai_demo.py`). Policy studio: each compiled sentence shows its Dwyer pattern, LTLf formula, a drawn DFA and a trace stepper (`campus/dfa.py`); every DFA is checked against the LTLf semantics on all traces up to length 5-6 and against hand-written references; the compiler now rejects sentences that lift a rule ("not limited", "no cap") instead of compiling them as the rule; platform shield rules via `POST /api/v2/rules/explain` (the per-user cap has no finite DFA and says so). `#/platform/reputation`: α/β, rep and p with the formula filled in, each check with its dice roll, seeded honest vs cheating simulated GPU (`platform/reputation_explain.py`); finding: in its first 10 jobs a new GPU cheating on 30 % of jobs is caught 80 % of the time with adaptive p versus 58 % with fixed p at the same check budget (1000 seeded trials); weakness: after 120 clean jobs p is 0.20. New routes in `tests/v2_policy.py`; tests: `test_policy_automata.py`, `test_platform_kai_explain.py`, `test_platform_reputation_explain.py`, `frontend/test/explain-calc.test.ts`. Live α/β history is reconstructed backwards from dated challenges only (passport and re-execution updates are not undone).
- DECISION (needs review): agreement clauses from the shield grammar are limited to the five patterns that can be scoped to one grant (runtime, GPUs per workload, quiet hours, temperature, reputation); per-role caps, pool pinning and borrowing stay organisation-wide rules for administrators. Alternative: let agreements add org-wide `p_rules`. Why not: one project's agreement would then constrain everyone.
- DECISION (needs review): work on an agreement's grant is charged the agreement's pinned price per GPU unit-hour, without the rate card's performance factor or class multiplier. Alternative: rate card times a negotiated multiplier. Why: the consumer agreed to a number; the audit checks the metered price against that number.
- 2026-12-16 (owner): Teammate A is unavailable for now, so Teammate B goes first. New file `TEAMMATE_B_START.md` (new order, files to read, agent prompt). B starts from `main` (A's batch 2 + review fixes + R5 already merged). Notes added to `HANDOFF_TEAMMATE_B.md`, `TEAMMATE_A_FINISH.md` and `TEAM_HANDOFF.md` §5.
- 2026-12-16 DECISION: B's two-node L6 check (task 1, §2.4) moves to the end of B's batch and does not block B's PR; B doesn't change A's open areas (agent, verification, re-execution, metering, catalogue templates, measure/eval scripts and reports) to avoid conflicts when A returns. Alternative: B waits for A (rejected: A's return date is unknown and B's tasks don't depend on A's remaining work).
- 2026-12-15 (owner): everything (TEAMMATE-A, batch-2 review fixes, A finish instructions, R5) pushed to `main` at the owner's request. CI on `sasha/batch-2-review` showed a flaky G1 test (`test_agent_sync_process_evidence_controls_interval_status`, ~30 % of runs): it started at an arbitrary second, but the server persists telemetry in whole 10 s buckets, so a late start left < 3 samples after the simulated restart. The test now starts on a 10 s boundary (reproduced by forcing a late start; 3 clean runs after the fix).
- 2026-12-15 (owner's agent, branch `sasha/R5-verifier-eval` from `sasha/batch-2-review`): R5 done. `pact.platform.verifier_eval` + `scripts/verifier_eval.py` run the platform's own L1-L6 code on 5 cases x naive/adaptive attackers (seed 42, 200 workloads per row, 12 s). CPU-only challenge times and CPU passport measured on the owner's laptop; GPU telemetry and challenge times modelled (calibrated on A's GTX 1650 run). Results: honest 0 % false alarms; throttled 57 % L1 false alarms (G2 flags 100 %); adaptive attackers pass L1/L3/L4/L5; L2 catches every CPU-only attack but no wrong-model attack (80-93 % of each deadline is copy/hash allowance; laptop CPU only 1.39x over the GTX 1650 deadline); only L6 catches adaptive replay (52 % at the new-GPU rate). Write-up: `reports/verifier-eval/FINDINGS.md`. Bug fixed on the way: the server accepted another job's signed receipt chain as evidence (L5 replay); receipts are now bound to their workload (`verify_receipts(workload_id=)`, used by `store_receipts`, `/verify` and `pact verify`; `tests/test_receipt_binding.py`). Full suite 701 passed / 9 skipped (was 696). Frontend unchanged.
- DECISION (needs review): two verification changes suggested by R5 are NOT made, because they need real timings first: make the L2 challenge compute-bound (chain several GEMMs or hash on the GPU, and shrink the n^2 overhead allowance), and do not treat an L1 passport mismatch as fraud while G2 reports thermal throttling. Alternative: change now on modelled numbers. Why not: thresholds change only with evidence.
- 2026-12-15 (owner's agent, branch `sasha/batch-2-review` on top of `TEAMMATE-A` `de2202e`): reviewed Teammate A's batch-2 commit. Fixes: (1) an L6 mismatch dispute covers credits already charged, but it merged into the unverified-time dispute and *waive* refunded nothing: it is now its own dispute (reason starts `L6:`), *waive* refunds the project, reverses producer and platform payouts (`reconcile` stays balanced) and marks the intervals `refunded`; *charge* keeps the payment; (2) when a third node sides with the original, the L6 dispute closes as charged and the integrity finding moves to the outvoted re-executor; (3) the tie-break search found no node when the workload had no pool; (4) the agent's `gpu<i>_xid` / `gpu<i>_ecc` CRITICAL results now drain the GPU at once like the server's own XID/ECC checks (the brief's "drain on hard failure"); (5) `agent/health.py` reformatted, `place_hold` docstring order, agent README sections moved out of the troubleshooting table and extended (CUDA needed for `run`, G2, fractions per OS, L6). Tests: baseline on this branch 686 passed / 9 skipped (Python 3.14 with torch); after: **696 passed / 9 skipped**, 0 failed (10 new tests); frontend unchanged, build clean and 57 tests pass. Still needs Teammate A's hardware or people: TS (Serve activation, invites, MFA from another network), R1 resnet/reclaim, R2 remaining templates and centroids, R3 two-GPU check, G3 scheduled fraction job.
- DECISION (needs review): waiving an L6 dispute refunds the whole charge of the original workload and reverses its payouts. Alternative: refund only intervals after the last agreeing checkpoint. Why: a result mismatch says the final output is wrong, and the re-run compares only the final output.
- 2026-12-13 (Teammate A). Native Windows GTX 1650, driver 592.00, PyTorch 2.11.0+cu128. The local one-minute GEMM finished verified with seven valid signed receipts, six metering intervals, and passing physics, fingerprint and process checks. Passport measured 1.55 FP32 TFLOPS and 172.7 GB/s. A direct PyTorch child with a 50% share rejected a 3 GiB allocation while 3.22 GiB was physically free (2 GiB permitted). Automated regression: 685 backend passed, 10 skipped, frontend build and 57 tests passed. Two test agents exchanged signed L6 results over HTTP. The physical two-node check, reclaim/resume, training acceptance and complete benchmark report remain open. The separate shared API started on loopback 8766. Private HTTPS awaits Serve activation. See `reports/batch-2/PROGRESS.md`.
- DECISION (needs review): use the proposed relative tolerance 1e-3 and absolute tolerance 1e-4 provisionally. Cross-model measurements are outstanding. Prime CUDA before enrollment heartbeats because the measured cold solve exceeded four seconds while warm solves took about 104 ms. Challenge deadlines remain unchanged.
- 2026-12-12 (Teammate A, `nit-hesh-b-s/batch-2-real-gpu`): fetched main at `2d22e55`, clean branch; read Batch 2 handoff and required sources. Baseline on isolated SQLite: **646 passed / 10 skipped**, frontend build clean and **57 passed**. Project-local Python 3.12.16; physical GTX 1650, 4096 MiB, driver 592.00, compute 7.5; NVML/catalogue discovery verified. Local loopback SQLite API healthy and physical agent enrolled. CUDA installation user-approved and in progress. Tailscale user-installed/sign-in confirmed locally; HTTPS, invitations, remote access and two-GPU acceptance not yet verified. No task completion boxes ticked. Evidence and exact commands: `reports/batch-2/BASELINE.md`; task matrix: `reports/batch-2/TASK_MATRIX.md`. Neon untouched.
- 2026-12-12 (branch `sasha/batch-1`): U2 metering lines done. The workload page has a *Metering lines* panel: the newest 12 ten-second lines (time, GPU busy, verification status, charged or not, credits, Wh) and totals (verified share, charged and uncharged credits, energy); it refreshes on `meter` notices from the live stream (`frontend/src/metering.ts`, 2 node tests). No backend change: `GET /workloads/{id}/metrics` already returned the intervals. Checked: a simulated gemm-burn workload metered by real controller cycles returned 6 lines with exactly these fields. Full suite 642 passed / 10 skipped, frontend 53.
- DECISION (needs teammate review): metering lines read the intervals the existing metrics route already returns, instead of a new `/intervals` route. Alternative: a dedicated paged route. Why: no API change; the metrics route caps at 2000 lines, which covers about 5.5 h of a running job; a long job would need the paged route.
- 2026-12-12 (branch `sasha/batch-1`): U3 per-person page done. `#/platform/people/<id>` (admins and auditors, the roles `GET /users/{id}` allows; names in the Directory link to it for them) shows the account, MFA and failed sign-ins, projects and SSH keys, a plain-English sign-in timeline (`frontend/src/people.ts`, 2 node tests), sessions and API tokens (prefix only). Frontend only, from the existing route. Checked against the API: an auditor gets the timeline (account created, wrong password, signed in, suspended) and sessions; an operator gets 403; an unknown id 404. Full suite 642 passed / 10 skipped, frontend 51.
- DECISION (needs teammate review): the per-person view is a separate route like the workload detail page, not the "entity drawer" of the redesign plan (U1 not agreed). Alternative: build the drawer component first. Why: reuses an existing pattern; the content can move into a drawer later unchanged.
- 2026-12-12 (branch `sasha/batch-1`): U5 first item done. The *Enroll a real GPU* panel now has copy buttons for the token and the agent command and a live status line that follows the new node (waiting for the machine, connected and running burn-in checks with the GPUs found, ready, or stopped reporting) by polling the existing `GET /nodes/{id}` every 3 s until it is ready (`frontend/src/enrollment.ts`, 2 node tests). Checked against the API: requested, then burn-in with the RTX 4050 found, then ready. Full suite 642 passed / 10 skipped, frontend 49.
- DECISION (needs teammate review): U5 "connect a GPU" built inside the existing Fleet page panel with existing components and polling, instead of a new *My machines* workspace (U1 redesign not agreed). Alternative: wait for U1. Why: small, additive, and easy to move into the workspace later.
- 2026-12-12 (branch `sasha/batch-1`): "Before deploying" sections at the top of this file and the README (migration 0009; the Neon database is at 0008). New `pact/schema.py`: `/api/health` reports `migrations` (current, behind, ahead, unknown, or not_applicable on SQLite) and startup logs a warning when a migrated database is not current; it never stops the API. Checked on PostgreSQL 16 (scratch pgserver): no version unknown, 0008 behind, head current. Tests `tests/test_schema_check.py` (5). Full suite 642 passed / 10 skipped, frontend 47.
- 2026-12-12 (branch `sasha/batch-1`): carbon notes now say "Live fetching is switched off (PACT_LIVE_CARBON=0)" when it is, instead of claiming the source could not be reached (`tests/test_live_carbon.py`). Full suite 637 passed / 10 skipped, frontend 47.
- 2026-12-12 (branch `sasha/batch-1`): `/api/v2/metrics` now escapes backslashes, quotes and newlines in label values and writes one `# HELP` and `# TYPE` line per metric family (energy is a counter, the rest gauges), with each family's samples together. Metric names are unchanged, so the H6 dashboard and scrape job still match (`tests/test_monitoring_assets.py`). Full suite 636 passed / 10 skipped, frontend 47.
- 2026-12-12 (branch `sasha/batch-1`): H6 done as configuration. Design calls: a dedicated auditor account with a `read`-only API token scrapes `/api/v2/metrics` (auditor is the least role the route allows); the token lives in a `credentials_file`, never in the YAML; the dashboard uses a datasource variable (no guessed Grafana UIDs) and Node/Provenance filters so simulated GPUs are never mixed up with measured ones. `deploy/monitoring/` holds `prometheus.yml`, `grafana-pact-gpus.json` (10 panels) and a README. Verified: `tests/test_monitoring_assets.py` (5): every queried metric is one the API emits, the scrape path is the real route (a wrong path fails the test), no token in the file, a read-only auditor token scrapes valid Prometheus sample lines, a consumer token gets 403; full suite 635 passed / 10 skipped, frontend build + 47 tests. Left: a live Prometheus + Grafana run (Docker, `dev-cluster.ps1 -Monitoring`); `/api/v2/metrics` has no `# HELP`/`# TYPE` lines and does not escape quotes in label values (real GPU names contain none).
- 2026-12-12 (branch `sasha/batch-1`): S3 done in the embedded digital twin. Design calls: batch and train jobs (not inference, interactive or distributed) are held while the current half hour is dirtier than the median of the next 24 h of the carbon series (a forecast NESO publishes, so no hindsight), for at most `carbon_defer_hours` (default 6, range 0-48) after arrival; held jobs are re-checked at each half-hour boundary or when the first reaches its cap. New twin settings `carbon_aware`, `carbon_defer_hours`; new summary fields `mean_carbon_g_kwh`, `carbon_deferred_jobs`, `longest_deferral_h` (additive; with the policy off, results are identical to before). Console: what-if variant *Carbon-aware batch and training* and two result rows. Verified: 3 new tests on a controlled day/night grid, full suite 630 passed / 10 skipped (0 outbound network attempts), frontend build + 47 tests. Simulation on the live NESO forecast of 12 Dec 2026 (109-246 g/kWh; synthetic load 0.6, 16 nodes, 24 h, seeds 1-3): mean intensity 207 -> 193-197 g/kWh (5-7 %); batch p95 wait ~23 s -> ~6 h (the cap); 4-5 fewer of ~580 jobs finished inside the 24 h window. Total kg CO2 fell ~12 %, but partly because work moved past the window, so quote g/kWh. Simulated, not measured.
- 2026-12-12 (branch `sasha/batch-1`): C1 done. v2 writers now also publish notices to the transactional outbox (`events`, types `p_workload`, `p_alert`, `p_meter`) in the same transaction as the change (`platform/feed.py`). `GET /api/v2/stream` follows the market notice stream: async, a short read-only session per poll, `outbox.horizon`, resume by sequence with Last-Event-ID, 24 s per connection, keepalives, a telemetry tick every 5 s, at most 3 streams per person (slots expire on their own). Notices carry only topic, kind and id; pages refetch their scoped REST route, so the stream carries no tenant data. The session or API token is re-checked read-only on every poll (`token_principal(touch=False)`); suspension or sign-out ends the stream with `event: end`. A full page is drained without pausing. Console: `useV2(path, pollMs, topics)` refreshes on notices and keeps polling (4x slower while live, unchanged when the stream is down); Health, Allocations, People, Integrity and Twin pages keep plain polling. Verified: 9 stream tests (bounded) + 6 node tests, full suite 626 passed / 10 skipped, frontend build + 47 tests, five repeat runs without a flake, and a real uvicorn server: a curl stream received 21 workload, 7 metering and telemetry notices while the demo was seeded, a consumer's stream named only the 4 workloads she may see (of 7), and signing out ended her open stream. Left: the per-person cap is per API process; grants, settings and check-state changes publish no notices yet (those pages poll).
- 2026-12-12 (branch `sasha/C2-live-carbon`): C2 done. `pact.carbon.gb_feed` serves the NESO 24 h forecast, refetched after 30 min, with at most one attempt per 5 min after a failure; it falls back to the last fetch ("cached", with its age) and then to the recorded October 2025 file by time of day ("recorded, not today's grid"). `PACT_LIVE_CARBON=0` turns the fetch off; under pytest it is off unless a test turns it on. New route `GET /api/v2/carbon` (any signed-in role; in `tests/v2_policy.py`). Console: *Grid carbon now* panel with the 24 h chart and the cleanest half hour; twin form option *Grid carbon: live*. Verified: 4 new tests (fail before), full suite 602 passed / 10 skipped, frontend build + 41 tests, and a real call to the NESO API (1.7 s first call, cached after). Left: the usage report's carbon figure still uses the configured `energy.grid_g_per_kwh`, not the live series (a per-interval carbon join is a bigger change).
- 2026-12-12 (branch `sasha/C3-budget-forecast`): C3 done. `metering.forecast`/`budget_status`/`period_end` give each budget's limit date at the current 15-minute burn rate and whether that is before the period ends; `/api/v2/budgets` returns them. Budget alerts always include 100 %, name the project or person, and go to the monitoring webhook. `monitoring._webhook` adds Discord's `content` field and posts from a background thread (it used to block the controller's write transaction for up to 3 s per alert). Console: budget forecast line and a *Project credits* panel. Verified: 5 new tests (all fail before), full suite 601 passed / 10 skipped, frontend build + 41 tests, and a run over the API with a real local HTTP webhook receiving the 50/80/100 % alerts. Left: email channel (needs SMTP).
- 2026-12-12 (branch `sasha/R4-sybil-detection`): R4 done. `inventory.gpu_claims` finds NVIDIA UUIDs claimed by more than one non-retired node, in any organisation. The earliest-enrolled claim keeps working; later claims are left out of scheduling (`build_state`) and of grant pool capacity (`pool_capacity_units`), and show a "duplicate GPU" reason in the fleet view. New `sybil` integrity detector: critical for a blocked copy, warning for the original; claims in other organisations are counted, never named. Verified: 3 new tests (2 fail before the change), full suite 599 passed / 10 skipped, frontend build + 41 tests, and two agents enrolling the same UUID through the HTTP routes. Left: board serials (agent change), and a blocked copy that was enrolled first by mistake has to be retired by an admin (no "swap which one is real" button).
- 2026-12-12 (branch `sasha/fix-v1-login-bypass`): the console sign-in `/api/v1/session` skipped the account lock, suspension and MFA that `/api/v2/auth/login` enforces, and `/api/v2` accepted its cookie (an MFA account reached `/api/v2` with only a password; a suspended account could sign back in to the console). It now uses `identity.login`; v1 requests also refuse sessions v2 refuses; the sign-in form asks for the code when MFA is enrolled. Tests: `tests/test_login_parity.py` (3 of 5 fail before the fix). Also verified this day on a fresh clone: Python 3.12 lock install, migrations and `tests/postgres` on a local PostgreSQL 16 (via `pgserver`).
- 2026-12-12: Merged into `main` (PR #7). CI found a flaky reclaim tie-break (in-quota job reclaimed before borrowed work when start times tied) and a stale migration-head test; both fixed. CI applied migration 0009 cleanly on PostgreSQL 18.
- 2026-12-11: Platform implemented; live Kubernetes verified on Docker Desktop; audit and plan written (`PACT-Compute_Plan_v3.md`); this handoff written. Next: H1, H2, R1, C1, U1.
- 2026-12-17 (agent, branch `sasha/twin-validation-3d`): **digital twin validated, 3D twin view added.** Report `reports/twin-validation/README.md` + JSON (`scripts/twin_validation.py --seeds 10`, 14.5 min). Two twin bugs fixed with failing tests first: the summary lost requeued, truncated and oversize jobs (new `jobs_in_trace` … `jobs_requeued_at_end` add up), and running work never reached the scheduler marked borrowed (`over_quota`), unlike the live platform. Conservation (17,242 events replayed independently), determinism and known answers pass. **Reclaim claim:** −71 % reproduces only on seeds 1-5; over 10 seeds −31 % (CI −65 % to +13 %), −47 % (CI −66 % to −29 %) when unstarted jobs are counted: quote about −45 %. Trace mix within 2.4 points; arrivals compressed 45-71×; durations fail a strict KS test (median +10 %). **Twin vs real KAI (S2/RQ5):** allocation within 1 point at 20 and 100 nodes, p95 wait −20 % to +10 %, median wait 2× (30 s cycle), less than half of KAI's evictions at 20 nodes (no consolidation), 83-87 % same per-job outcome. New page `#/platform/twin3d` (three.js via @react-three/fiber, lazy chunk 932 KB / 247 KB gzip; main bundle has no three.js): live fleet or replay of a twin run via new `GET /api/v2/twin/runs/{id}/timeline`; twin reads now include researchers. Registry entries `twinval-*`. Tests: touched files + authz 540 passed / 4 skipped; frontend 79 pass; build clean. Not run: full suite, a browser check of the 3D page.
- 2026-12-17 late night (owner's agent): **PRs #16-#20 merged into `main`** (ef413a0), each with CI green. Merge conflicts in `lab.tsx`, `platform.tsx`, `main.tsx`, `evidence.py`, `twin/engine.py` and `test_results_registry.py` resolved by keeping both sides. Found while merging #20: the Credits page's workspace treasury showed a v2 project wallet (`org:project:<id>` sorts before `org:treasury`); fixed in `credits.workspace` with a failing test first (`test_workspace_treasury_is_not_a_v2_project_wallet`). `test_platform_k8s` pool-hint test made independent of other tests' pools. After pulling: `npm.cmd ci` (three.js), rebuild, restart the demo. Findings summary in `TEAM_EL_HANDOFF.md` section 1.

## PACT-Campus — 5 December 2026 (branch `campus-automata`, local commits only, nothing pushed)

The project was adapted into PACT-Campus: a campus GPU credit market (numbers only, no money) whose contribution is formal governance. Plan: the Claude doc "PACT-Compute: College GPU Marketplace Plan". Code: `pact-compute/backend/pact/campus/` and `campus_api.py`; console pages under *Campus research*.
- Rules: plain-English clause → pattern slots with evidence spans → LTLf formula → monitor automaton (`spec.py`, `compiler.py`); corpus with held-out phrasing families plus an LLM-paraphrased test set (`corpus.py`).
- Agents: credit market with competitive, premium, follower, lagged follower, scarcity, scripted reward-punishment, tabular Q-learning and Groq LLM owners (`market.py`); benchmarks calibrated by best-response search (`market.calibrate`).
- Audit: AALpy L* (active, via simulator replay), RPNI and IOAlergia (passive); counterfactual punishment probes; product-based conformance with counterexample replay; runtime enforcement and rule-repair search, including re-trained Q-learners (`automata.py`, `conformance.py`, `study.py`).
- Inventory: sourced GPU catalogue and IIT facility data with provenance levels; Monte Carlo estimate of labs, research workstations and student laptops (`inventory.py`, `data/`).
- Run: `python -m pact.campus.run_study` (Groq free tier: 1000 requests/day, 8000 tokens/min; replies cached in `.local/campus-llm-cache`, use `--offline` to replay), then `python -m pact.campus.report` to write `reports/campus/PACT_CAMPUS_RESULTS.md`.
- Tests: `tests/test_campus.py` (11) plus campus routes in the authorization matrix; full suite 297 passed, 6 skipped at c8632de; frontend 33 passed, build clean.
- Not done: Docker sandbox for real student code, college sign-in (user deferred).

### Follow-up on the worktree branch `claude/verify-plan-setup-instructions-301172` (based on `campus-automata` c8632de)
- **Credit wallet and ledger** (`credits.py`, `credits_api.py`, migration `0008_credit_ledger`): every member has a wallet per workspace plus a workspace treasury; amounts are centi-credits (100 = 1 credit). Students (admin/consumer/submitter roles) get a weekly grant (`PACT_WEEKLY_GRANT_CREDITS`, default 50) applied on first read each ISO week. `market.confirm` holds the quote's maximum charge (HTTP 402 when short); when the job is final (`live.py` runner update, reconcile, lease expiry, dispatch recheck; `api.cancel`) `credits.settle` releases the hold, charges actual usage and pays the producer treasury. Ledger keys are unique, so grants, holds and settlements are idempotent. Routes: `GET /api/v1/credits/wallet`, `GET /api/v1/credits/workspace`, `POST /api/v1/credits/grants` (admin/operator top-up). Tests: `tests/test_credits.py`.
- **Database**: a new Neon project `pact-campus` (the teammate's database is untouched) is at schema head 0008. The URL is in the gitignored `pact-compute/.env` with `PACT_DB_TLS=1`; share it privately. A live end-to-end booking on it with the local RTX 4050 runner succeeded (hold, GPU job, charge, treasury payout, protocol verdict pass).
- **Console redesign**: Tailwind v4 (`src/app.css` compiled to `src/generated/tailwind.css` by `npm run css`, part of `npm run build`), Radix dialog/dropdown/tooltip, cmdk command palette (Ctrl+K), sonner toasts, Inter and JetBrains Mono fonts, dagre graph layout, new login page, grouped sidebar, user menu, credit chip and a Credits page. Recharts evidence is lazy-loaded; the first page is about 525 KB minified.
- **Groq**: `GROQ_MODEL` is used for RQ1 compilation and paraphrasing; `GROQ_AGENT_MODEL` (if set) for the LLM pricing owners. The reported RQ1 is the larger run on `openai/gpt-oss-20b` (40 documents per test set, 201 and 184 clauses); a smaller rerun on `openai/gpt-oss-120b` (20 documents, 100 calls, 0 failures) is kept as `.local/evaluations/campus-rq1.20docs-gpt-oss-120b.json`. The LLM agent study used `qwen/qwen3.8-27b` (decision every 3 h) because the free 200k tokens/day of `gpt-oss-20b` was exhausted: 383 calls, 1 failure (that hour kept the previous price). Result files are not in git; the report in `reports/campus/` is generated from them.
- **Verified 5 Dec 2026**: backend 312 passed, 6 skipped (isolated SQLite); frontend build clean and 33 tests pass.
- **Fixes**: `aalpy`, `pydot`, `pyparsing` added to the three lock files (the Docker image crashed importing `pact.api`); `scripts/demo.ps1` rebuilds a `.venv-demo` whose base Python vanished and falls back to `py -3.12`; campus study seed ranges no longer overlap.
- **Results to read with care** (`reports/campus/PACT_CAMPUS_RESULTS.md`): the passive-log motif detector finds no collusion (F1 0); active L* misses `punisher_l1` (one-step punishment); no RQ5 rule template meets the repair goal; the LLM agent study is small (2 prompts × 4 episodes × 72 h).

## Explanations, Learn tab and real-demand robustness — 6 December 2026 (branch `explainable-learn`)

- **Plain-English layer** for every login: `frontend/src/help/content.ts` holds a guide for every page (purpose, role-specific steps, how to read it, where the data comes from), an "In plain words" entry for every panel, an 85-term glossary, role guides and the data-source registry. `help/kit.tsx` renders them through `Page`/`Panel` in `shared.tsx` (looked up by title; dynamic titles pass `help="..."`). Header switch *Plain English on/off* (stored in localStorage, on by default). `test/help-coverage.test.ts` fails if any `<Page>`/`<Panel>` has no explanation, so new pages must add one.
- **Learn tab** (`/learn`, all roles, first in the sidebar, in Ctrl+K, new accounts land there): role guides with *Go there* links, how to read RQ1–RQ5, LLM, robustness, Research Lab and publication results, data provenance with the live Alibaba demand profile, chart conventions, searchable dictionary.
- **Study results**: *What this shows* boxes computed from the saved numbers (`help/takeaways.ts`, tested), column explanations, readable bot/method names, RQ4 subtitle fixed (30 market runs per pair, not ten).
- **Real Alibaba demand** (`backend/pact/campus/demand.py`): hourly arrivals of 7,039 GPU pods over the 34-day collection window and real job lengths (rounded up to hours, max 24), load-matched (×0.803) to the modelled market. `market.run_episode(..., demand_mode='trace')`; Simulation lab has a demand switch (`SimulationInput.demand`); `GET /api/v1/campus/data` returns the profile; `python -m pact.campus.run_study --only robustness` writes `.local/evaluations/campus-robustness.json` (~4.5 min), and the report gains a robustness section. Result: RQ3/RQ4 unchanged; RQ5 changes (two rules survive re-learning under real demand), so present RQ5 as preliminary. Synthetic results are byte-identical to before.

## Status check — 5 December 2026

The RC patch described below has since been committed (`046dfdb`, `05906fc`); this checkout is on `main`, clean, with no local `sasha-work` branch. Re-run on this PC: backend **265 passed, 6 skipped** (isolated SQLite; pass `--basetemp` if the system temp folder is not writable), frontend type check + build pass, **33** frontend tests pass. No code changes were needed. Known small items: httpx test-client deprecation warning from Starlette, single 951 KB frontend bundle, hosted Render copy still free-tier (sleeps, ephemeral disk). Next-step plan for a college GPU marketplace is drafted separately and awaiting approval; nothing from it is implemented.

## Current validation — 13 November 2026

Start with the [RC release assessment](reports/release-candidate/RELEASE_ASSESSMENT.md), [RC progress](reports/release-candidate/PROGRESS.md) and [hosted staging procedure](reports/release-candidate/HOSTED_STAGING_VERIFICATION.md). The completed milestone remains in [FINAL_RELEASE_ASSESSMENT.md](reports/final-validation/FINAL_RELEASE_ASSESSMENT.md). These supersede historical totals and unfinished-work claims below. Work remains local on `sasha-work`: **do not push, merge or modify production** under this assignment. Existing private environment files were preserved.

RC preparation adds Docker context isolation/deterministic packaging, keyboard focus handling for mobile navigation, API/worker process supervision and reliable Windows build-output capture. Current regression: 265 backend passes (6 skips), 33 frontend passes, clean build, two expanded accessibility browser tests, and packaged Linux/API/storage/supervisor smoke. Actual container image build, manual accessibility and hosted verification remain gated. No commit was made; see the explicit local commit plan in the RC reports.

The validation patch fixes bounded SSE replay, long evidence exports, PostgreSQL commit ordering, corrupt artifact retries and repeat-test isolation. It adds real local browser/role/accessibility checks, physical GPU verification, disposable PostgreSQL and matched restore tooling, dependency locks/audits, research manifests/figures and CI source. Exact results and remaining external/manual gates are linked above. Team invitations and self-service runner enrollment are implemented; reviewer CLI provisioning is an alternative, not the sole onboarding path.

PostgreSQL writers now serialize before acquiring other application locks. Drain all older writers before rollout. No hosted rollout was performed. Use the current README's Python 3.12 and separate GPU lock; older Python/Node/GPU instructions below describe earlier runs.

## Historical handoff follows

## START HERE (for Nithesh)

**(a) What this is.** PACT-Compute is a private GPU exchange: producers publish GPU capacity, consumers reserve it under reviewer-approved service agreements, and a native runner executes an image-embedding job and records a shared usage receipt.
Stack: React + TypeScript console, FastAPI backend, SQLAlchemy/Alembic (PostgreSQL or SQLite), a research worker and research experiments, all in `pact-compute/`.
Work only on branch `sasha-work`; push only to the `fork` remote, never to `origin`/main. Read `CLAUDE.md` first (safety rules).

**(b) First 5 commands** (PowerShell, Windows, Python 3.11+ and Node 25; clone to a SHORT path such as `C:\Users\<you>\pf`, because very deep paths make pip drop files and one S3 test then fails):
```powershell
git clone --branch sasha-work <fork-url> C:\Users\<you>\pf; cd C:\Users\<you>\pf\pact-compute
python -m venv .venv; & .\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact_test.db'; & .\.venv\Scripts\python.exe -m pytest -q   # expect 235 passed, 1 skipped
cd frontend; npm.cmd ci; npm.cmd run build; npm.cmd test   # build clean, 33 node tests pass
cd ..; $env:PYTHONPATH='backend'; & .\.venv\Scripts\python.exe -m uvicorn pact.api:app --host 127.0.0.1 --port 8765   # then GET http://127.0.0.1:8765/api/health
```
Without a `.env` this runs on SQLite under `.local/`; no secrets are needed for any of the above. These were checked on a fresh clone with no `.env`.

**(c) Secrets Sasha must give you privately (never in git, chat or docs).**
| File | Place at | What it is |
| --- | --- | --- |
| `.env` | `pact-compute/.env` | The previous member's Neon PostgreSQL URL (a teammate's real database) and the Groq key. Do NOT run tests, migrations or the app against it without that teammate's consent; tests always override `PACT_DATABASE_URL` with SQLite. |
| `deploy.env` | `pact-compute/deploy.env` | Connection string for the `pact-deploy` Neon project (the live app's database). Needed only for `pact.cli member NAME reviewer --org WORKSPACE_ID` against the live DB: load its variables into the shell first, never print them. |
Render dashboard variables (signing secret, admin password, database URL) live only in the Render account; ask Sasha to add you to it or to make the changes with you.

**(d) Live deployment.** https://pact-compute-sasha.onrender.com (Render free Docker service `pact-compute-sasha`, built from the fork's `sasha-work` branch; every push redeploys and the entrypoint runs Alembic migrations; the free instance sleeps when idle and its disk is ephemeral). Database: Neon project `pact-deploy` (aws-us-east-2). `GET /api/health` returned 200 with `postgresql`; signup was confirmed by Sasha. See `DEPLOYMENT.md` and `BACKUP_RESTORE.md`.

**(e) Needs human, ranked (with steps).**
1. Confirm migrations 0005-0007 applied on the live DB: Render service, Logs tab, find the Alembic lines from the last deploy (or from a shell with `deploy.env` loaded: `$env:PYTHONPATH='backend'; python -m alembic current` should say `0007`).
2. Reviewer account on the live DB: sign up a user on the live site, copy the workspace id, then with `deploy.env` loaded run `python -m pact.cli member NAME reviewer --org WORKSPACE_ID`. Without it no agreement can be approved, so no quote can be confirmed.
3. Browser click-through (nothing below has been browser-tested): reviewer inbox (Agreements, approve and reject with a reason), invitation flow (Team: create invite, redeem in a private window), What-if panel on a job, Incident queue (admin/operator nav), Home and Exchange sorting and Load more.
4. GPU runner on the live URL: sign in as a producer, Compute capacity, "Enroll a GPU host", copy the token (shown once). On the GPU machine put `PACT_URL`, `PACT_RUNNER_ID`, `PACT_RUNNER_TOKEN` in that machine's `.env`, follow README "Fresh setup" for PyTorch and `gpu_task.py prepare`, then `python -m pact.runner`. Then run one quote, confirm, job end to end.
5. Pin the model weights: from the first real runner output copy `weights_sha256` and set `PACT_MODEL_WEIGHTS_SHA256` in Render; outputs with other weights are then rejected.
6. Durable artifacts: create a free S3-compatible bucket, then in Render add `PACT_ARTIFACT_BACKEND=s3`, `PACT_S3_BUCKET`, `PACT_S3_ENDPOINT_URL` (if not AWS), `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`; redeploy. Check any free-tier terms first.
7. Restore drill: follow `BACKUP_RESTORE.md` once and record the result here.
8. `GROQ_API_KEY` on Render (the app falls back to local guidance without it).
9. Operator review of the 50 support-benchmark expected answers (`backend/pact/support_bench.py`).
10. Manual keyboard and screen-reader pass of the console.
11. Decisions needing Sasha's approval (each changes behaviour): the five design observations under "Run 4 item 1 status".

**(f) NOT verified.**
- No browser check of the reviewer inbox, invitations, what-if panel, incident queue or other new screens (no browser on this machine; only API tests and node tests ran).
- The runner stage-timing code has never run on a real GPU; no GPU runner has been connected to the live URL.
- The support benchmark's 50 expected answers were written by a developer and not reviewed by an operator.
- Scheduler baselines were run at light load (utilization about 0.15), where all arms tie on service metrics and `easy_backfill` equals `fcfs`, `edf_aging` equals `edf`; they say nothing about heavy load.
- PostgreSQL-specific paths (rate limits, indexes, retry classification) ran only on a smoke test against `pact-deploy`, not in the automated suite; the Docker image build was never run locally; S3 storage was tested against `moto`, not a real bucket.
- Research numbers other than the ones reproduced in this file's status sections should not be quoted as verified.

---

## Goal
Get PACT-Compute running end-to-end on the configured PostgreSQL (Neon), do the highest-value backlog work, then deploy it with free services.

## State (2026-11-12, branch `sasha-work`)
| Check | Result |
| --- | --- |
| Backend deps in `.venv` (Python 3.11.9; README says 3.14) | OK |
| Backend tests on SQLite (`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`) | 239 passed, 1 skipped (235 + 4 CLI tests; the fresh-clone run had 235) |
| Frontend `npm ci`, `npm run build`, `npm test` | OK; 33 node tests pass |
| API on SQLite from a fresh clone, `GET /api/health` and `/` | 200 and 200 (live site returned 200 `postgresql` earlier) |
| Playwright e2e, GPU runner, live job | NOT run (need demo accounts, GPU; this machine has no verified GPU runner) |

## Done
- Orientation, env setup, `.gitattributes` (`PACT-Compute-data-preflight/** -text`), CLAUDE.md, this file.

- Task 3a: `POST /api/v1/runners` (producer/operator/admin) enrolls a runner in the caller's org and returns its token once; "Enroll a GPU host" form on Compute capacity page; test added (9/9 pass, build OK). Consumer self-approval NOT added (reviewer separation kept on purpose); reviewer provisioning still needs `pact.cli member`.

## Prioritized tasks (cost: S/M/L)
1. [DONE] Fix data checksum failure: data files restored to committed bytes, 8/8 tests pass.
2. [DONE] API smoke test on PostgreSQL, run against the NEW `pact-deploy` Neon project only (9/9). User instructed: never touch the teammate's DB again.
3. [PARTLY DONE] Close the onboarding gap: after signup a producer/consumer needs an operator CLI to enroll runner / provision reviewer (plan backlog #2/#4). Candidate: self-service runner enrollment for producers + consumer self-review option (config-gated).
4. [DONE] Deployed on Render free (Docker, branch sasha-work of the fork) at https://pact-compute-sasha.onrender.com; /api/health 200 postgresql; signup works (user confirmed). See DEPLOYMENT.md. Deployment artifacts: Dockerfile (API+worker, serves built frontend), health checks, start scripts, env var docs (Step 2).
5. [M] Shared/persistent rate limits & artifact storage risk (artifacts live in `.local`; needs persistent disk or object storage).
6. [L] Outbox events, object storage, pagination (plan backlog #6/#7).

## Decisions
- Tests never touch the real DB: the test file sets its own SQLite; we also override `PACT_DATABASE_URL` in the command.
- Pristine data for tests: `git -c core.autocrlf=false archive HEAD PACT-Compute-data-preflight` into a scratch dir, then `PACT_SOURCE_DIR=<that dir>`.

## Known issues
1. `core.autocrlf=true` rewrote the dataset CSVs to CRLF on checkout, so SHA-256 manifest checks fail (`Source checksum changed for openb_pod_list_gpuspec33.csv`; sizes 595620 vs 587467). Git blobs are correct. `.gitattributes` prevents recurrence; files were restored by copying the committed bytes over them (`git checkout` alone skipped them as unchanged). `git status` may still list them as M with an empty diff; harmless. On a fresh clone elsewhere, `.gitattributes` keeps them byte-exact.
2. Handoff says Python 3.14 / Node 24; verified on Python 3.11.9 / Node 25 (works). Clone to a short path on Windows: under a very deep path pip drops files (`moto/utilities`) and `test_artifact_stores_local_s3_and_integrity` fails.
3. Artifacts/experiments under `.local` are not in the database: backups of DB alone are incomplete.
4. Rate limits and Groq budget are process-local (single replica only).

## Next steps
Continue the task list above; Step 2 deployment plan goes to DEPLOYMENT.md.

## Secrets
`pact-compute/.env` is not in the repo. Share it with Nithesh privately. Never paste values into docs/chat.

## Accounts/tools set up (2026-11-12)
- gh CLI installed (user scope, winget) and logged in as the user; neonctl via `npx neonctl` (logged in). Fork + `fork` remote created. Secrets only in gitignored `pact-compute/deploy.env`.

## Live deployment status
- Render service `pact-compute-sasha` (free, ephemeral disk, sleeps when idle) + Neon `pact-deploy`. Env vars were entered by the user in the Render dashboard.
- Not yet done: GPU runner connected to the live URL (needs GPU machine), reviewer account on the deployed DB (`pact.cli member NAME reviewer --org WORKSPACE_ID` with deploy.env vars loaded), GROQ_API_KEY on Render, full quote->confirm->job flow live.
- `/api/v1/config` returned non-200 unauthenticated (likely needs session; unchecked).

## Item 1 design: memberships, invitations, workspace switcher (written before coding)
**Chosen:** invitations + additional memberships + session-scoped workspace switch. **Not chosen:** owner-approves-own-policy (it removes the reviewer's separation of duties; would need explicit user approval).
- `members` keeps each person's *home* org/role (no backfill, no data migration). New table `memberships(id, member_id, org_id, role, created_at, unique(member_id, org_id))` holds *extra* workspaces. New table `invitations(id, org_id, role, token_digest unique, created_by, created_at, expires_at, accepted_by, accepted_at, revoked_at)`. New nullable columns `sessions.org_id`, `sessions.role` = active-workspace override. Migration 0003 only adds tables/nullable columns, so it is backward compatible with existing rows and with the previous app version.
- Who can invite: an org's `producer`/`consumer`/`admin` members, into their own org only, roles limited to `reviewer` or the inviter's own participant role (never admin/operator/researcher/submitter: privileged roles stay CLI/platform-admin). Token = 32 random bytes, stored only as SHA-256, shown once, 7-day expiry, single use, revocable. Listing/revoking is org-scoped.
- Accepting: (a) new person supplies username+password and the code, gets a new member whose home is the inviting org (public, rate-limited like signup, and only possible with a valid code); (b) existing signed-in user adds a membership. Role comes from the invitation, never from the request.
- Switching: `POST /api/v1/session/workspace {org_id}` is allowed only if the member has a home or extra membership there; it sets the session override. `current_user` re-validates the override against `memberships` on every request and returns a `Principal(id, username, org_id, role)`; all endpoints already scope on `member.org_id`, so tenant isolation is unchanged. Sign-in itself is unchanged for existing accounts.
- Security implications: new unauthenticated surface = invite acceptance (token-gated, rate limited, constant-time lookup by digest); a reviewer invited by an org owner can approve that org's policies only (existing behaviour of the role); removal of members/sessions revocation is NOT included yet (known gap, tracked below).

## Run scope (amended by user): do items 1-3 only, then stop and wait. Commit+push (fork only) after every slice.
Items: 1 membership/onboarding, 2 reliability, 3 artifact storage. Items 4-5 and backlog are NOT started (user said do not continue on own).

## Item 1 status: DONE (slice 1a backend+UI)
- Backend: memberships/invitations/session workspace override (migration 0003, additive; verified up/down/up on throwaway SQLite), routes in backend/pact/membership.py, Principal-based current_user in access.py, guide text fixed in explain.py.
- Frontend: Team screen (invite/revoke/join), workspace switcher in sidebar, "I have an invitation code" on sign-in (frontend/src/team.tsx, main.tsx).
- Tests: 11/11 backend pass on SQLite (new: invitation lifecycle, cross-tenant denial, owner cannot self-approve, one-time/revoked/expired codes, workspace switch, accept rate limit). Frontend typecheck+build OK.
- Known gaps: no member removal / session revocation UI; invitation role limited to reviewer or inviter's own participant role; reviewer nav is the existing full operations nav; no browser (Playwright) test run.
- Needs human: after the Render redeploy, sign up a consumer on the live site, create a reviewer invite in Team, redeem it in a private window to confirm end to end (I only tested via API/TestClient).

## Item 2 status (reliability) - in progress
- 2a DONE: audit showed idempotency already exists (jobs: mandatory Idempotency-Key + unique(org_id,request_key); booking: keyed by quote id, retry returns same booking, changed input -> 409). Added fault-injection test (key reuse with different body 409, retry same job, missing key 422, quote expiry 409, stale/foreign fence 404). Existing tests already cover last-slot double booking, concurrent job retry, duplicate runner events and lost-lease reconcile.
- 2b DONE: backend/pact/ratelimit.py + migration 0004 (table rate_hits, additive; up/down/up verified on SQLite). Sign-in/signup/invite-accept limits and the Groq budget (4/min, single in-flight, 429 cooldown) now live in the DB, serialized per bucket (BEGIN IMMEDIATE on SQLite, pg_advisory_xact_lock on PostgreSQL). Safe for multiple API replicas. NOTE: PostgreSQL path of ratelimit is untested locally (no local PG); the first deploy exercises it. Response cache for Groq stays per-process (only an optimization).
- 2c DONE: backend/pact/resilience.py `retry_db` (3 attempts, jittered backoff; retriable = SQLite locked, PG 40001/40P01/55P03/57P01/08xxx, invalidated connection). Applied to submit_job, cancel, heartbeat, claim, attempt_events, offer publish, quote, confirm (each is one rolled-back-on-error transaction with a stable operation identity). Tests: classification, bounded attempts, non-retriable single attempt, endpoint retry yields one job.
- 2d DONE: backend/pact/outbox.py. Audit: events are already written in the same transaction as the business change (record() in the caller session), i.e. the events table IS the transactional outbox. Fixed the real defect: seq is allocated before commit, so a late commit could be skipped forever. `horizon()` only delivers up to the highest seq with no unexpired gap (3 s grace; rolled-back txs leave permanent gaps that are skipped after grace). Job/run SSE (`entity_stream`) and the market stream both use it; reconnect resumes from Last-Event-ID (replay of that entity's events), tenant-scoped by org. Tests: gap/late-commit/rollback, replay from Last-Event-ID, tenant isolation. Limitations: at connect time the guard starts at the newest seq (client loads a snapshot on connect); consumers dedupe by seq (SSE id); no per-consumer durable delivery table (the client cursor is the Last-Event-ID).
- ITEM 2 COMPLETE. Next: item 3 (artifact storage).

## Item 3 status (persistence): DONE (code complete, pushed)
- backend/pact/storage.py: ArtifactStore interface; LocalStore (default; staged write + fsync + atomic rename) and S3Store (boto3; works with R2/B2/MinIO via PACT_S3_ENDPOINT_URL). Content-hash verified on every read and write; digest validated (no path traversal). Selected by PACT_ARTIFACT_BACKEND=local|s3. db.save_artifact, artifact downloads, runner input download and live output validation all go through it. Corrupt bytes -> HTTP 502, missing -> 410.
- CLI: \`python -m pact.cli artifacts-verify\` (counts only, non-zero exit on missing/corrupt). requirements-s3.txt (Docker image installs it); boto3 + moto[s3] added to requirements-dev.txt. S3 path tested against moto, not a real provider.
- BACKUP_RESTORE.md written (what to back up, matched DB+artifact restore, drill). DEPLOYMENT.md updated. No automatic migration of existing local artifacts to S3 (documented sync command).
- Tests: 17/17 pass on SQLite (new: local/S3/integrity/env selection, download corruption/missing, verify command).
- Needs human: (1) To keep live artifacts across Render restarts, create a free S3-compatible bucket (provider choice and any card requirement are yours; verify current free-tier terms), then in the Render dashboard add PACT_ARTIFACT_BACKEND=s3, PACT_S3_BUCKET, PACT_S3_ENDPOINT_URL (if not AWS), AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY and redeploy. (2) Run one restore drill (BACKUP_RESTORE.md) and record the result. (3) Confirm invitation flow in a browser on the live site (item 1 note). (4) GPU runner, reviewer account on live DB and GROQ_API_KEY on Render remain open from before.
- ITEMS 1-3 COMPLETE. Per the user's amendment, stopped here; items 4-5 and the backlog are NOT started.

## Run scope 2 (user): items 4 and 5, then stop and wait.
## Item 4 status (frontend polish) - in progress
- 4a DONE: skip-to-content button, focus moves to main on route change, Loading is an aria-live status with labels, RetryNotice ("Try again") on Exchange/Bookings/BookingDetail load errors, Escape closes the quote panel, offer buttons have descriptive aria-labels. Typecheck+build OK, backend 17/17. No automated browser/a11y test run (Playwright e2e needs demo accounts + GPU runner) - manual keyboard pass is a Needs-human item.
- 4b DONE: consumer Home at `#/` (frontend/src/home.tsx): one clear next action + 4-step progress + recent bookings; pure logic in src/journey.ts tested with `npm test` (node --test, 7 tests; Node 25 runs .ts natively, no new deps). Nav entry is called Home for consumers; producers still land on the exchange.
- 4c DONE: offers get a Sort control (soonest / lowest rate / most memory; bookable first), text badges for best rate, soonest start and most memory (src/offers.ts; 11 node tests in total), a screen-reader result count; booking detail gets a role-aware plain-language "What this means" panel and a back link. ITEM 4 COMPLETE (empty/loading/error states and accessibility are in 4a). Needs human: a manual keyboard + screen-reader pass and a visual check of Home, Exchange and Booking detail on the live site (no automated browser test was run).
## Item 5 status (pagination and query tuning) - in progress
- 5a DONE (backend): backend/pact/pagination.py keyset pagination on a stable (sort key, id) order. Endpoints /jobs, /runs, /market/offers, /market/bookings accept `?limit=` (1-100, default 100 = old behaviour) and `?cursor=`; they still return a JSON ARRAY, the next cursor is in the `X-Next-Cursor` response header (absent on the last page). Decision: header instead of an envelope so existing clients and tests keep working. Invalid limit/cursor -> 422; cursors carry no tenant data and every query is org-scoped.
- N+1 fixes: offers list is now 5 queries regardless of row count (was 1 + ~2 per offer); bookings list batches job/quote/offer/attempt lookups. Gotcha found by the query-count test: SQLAlchemy's identity map is weak, so primed rows must be kept referenced until rendered (see `keep` in market.py).
- Migration 0005 adds composite indexes (jobs, research_runs, market_bookings x2, capacity_offers x2, events) matching the paginated queries; additive, verified up/down/up on SQLite; `EXPLAIN QUERY PLAN` test confirms the jobs list uses ix_jobs_org_created. PostgreSQL index behaviour is untested locally (no local PG); it applies on the next deploy.
- Tests: 19/19 (new: page walk with size 3 and 1 equals the full list, stability when a new row arrives mid-walk, bad cursors/limits, cross-tenant cursor, offers query-count budget, bookings paging).
- 5b DONE (frontend): "Load more" on Job queue, Bookings, GPU exchange offers and Research run history (page size 50). Pure helpers in src/paging.ts (`pagePath`, `walkPages`, 5 node tests; `npm test` = 16 tests in total). Design: every refresh/poll RE-WALKS the pages already loaded, so there are no gaps when rows arrive, no stale rows, and expired offers disappear; cost is k requests per refresh where k is the number of pages the user opened. `apiPage`, `usePagedList`, `LoadMore` live in shared.tsx; `useExchange(path, paged)` in exchange.tsx drives offers/bookings (still SSE-refreshed). Offer search/sort/"available only" filter only the loaded offers (the UI says so). The Queue and the run history now fetch their own pages instead of using the shell's polled arrays (Overview still uses the shell's first 100). Typecheck + build OK, 19/19 backend tests.
- Not done / caveats: no automated browser test of the new Load more buttons (needs a running stack; manual check below); the agreements and datasets lists are not paginated (small, bounded); event streams unchanged.
- ITEM 5 COMPLETE. ITEMS 4 AND 5 COMPLETE. Per the user's instruction the run stops here and waits for the next message.
- Needs human (new): after the next Render deploy (migration 0005 runs automatically in the entrypoint), open the live site as a consumer and a producer: check Home, offers sort/badges, Load more on Bookings/Jobs (needs more than 50 rows to appear; otherwise only the "Showing all N" text), keyboard navigation (skip link, Escape in the quote panel) and that lists still load.

## Run scope 3 (user): four items (reviewer inbox, job spec + stage timing, support benchmark, runtime baselines), then stop.
## Run 3 item 1 status: DONE (reviewer inbox)
- Backend: migration 0006 (policies.rejected_at/rejected_by/decision_note, additive; verified up/down/up on SQLite). `GET /policies/inbox` (admin/reviewer, own org drafts, oldest first, with clause text, parsed values, issues, affected reserved jobs booked under an earlier version, `can_approve`). `POST /policies/{id}/reject` (reason 12-500 chars, drafts only; approved -> 409). `approve` takes an optional note and refuses rejected policies. Events `PolicyRejected`/`PolicyApproved` carry the reason/note.
- Frontend: Review queue panel on Agreements for admin/reviewer (`inbox.ts` helpers + node tests). Approve is disabled while findings are open.
- Not browser-tested here (no browser on this machine); needs a human click-through on a reviewer account.

## Run 3 item 2 status: DONE (workload spec + stage timing)
- Every job stores `Job.spec['workload']` (no migration; JSON): version, template ID, runtime digest (sha256 of `gpu_task.py` + `mobilenet.ptx`, since the runner is native not containerised), model name + weights digest, input manifest digest/rows, hardware, region, timeout, output schema, retry policy, and a `spec_sha256` over the body. Shown on job detail; older jobs simply have no workload (UI hides the panel).
- Stage timing in `Attempt.result.stage_seconds`: staging, startup, compute reported by the runner (`runner.py`); validation and upload measured by the control plane. Validated as finite 0-86400 s; the runner cannot report the server-side stages. "Upload" is the control-plane store write, not the runner's network transfer.
- Model weights digest is NOT pinned by default (the full IMAGENET1K_V2 sha256 could not be verified here: torchvision is not installed). Needs human: read `weights_sha256` from the first real runner output and set `PACT_MODEL_WEIGHTS_SHA256` on Render; after that, outputs with other weights are rejected.
- The runner changes (timing) are compiled but not run against a real GPU here.

## Run 3 item 3 status: DONE (support-scenario benchmark)
- `support.py`: deterministic diagnosis from a job's recorded events (situation, ONE cited evidence event, role-permitted next actions, withheld actions). Reads only structured fields; runner/user free text is never copied into answers (prompt-injection safe by construction). Wired into `/explain/answer` for `job` and `booking` topics as step 1 "Diagnosis" (`diagnosis` key in the response).
- `support_bench.py`: 37 cases over 17 scenarios from plan section 3 plus prompt injection (3 cases). Each must pass six checks: situation, evidence event, first action, no forbidden action, role permitted, no canary text. Scenarios the platform records no event for (final slot lost, old-runner rejection, producer pause, Groq throttling, org switch) expect an honest "insufficient evidence" with no cited event, never an invented one. Cross-tenant disclosure is tested at API level (`test_explain_answer_cites_recorded_event_and_blocks_cross_tenant`: other tenant gets 404 with no job title or event kind).
- Run: `python -m pact.cli support-benchmark` (writes `.local/evaluations/support-benchmark.json`, exits non-zero on any failure). Tests: `tests/test_support_benchmark.py`.
- Limits: cases are written by me from the scenario table and have NOT been reviewed by an operator (the plan asks for operator review); the plan's target is 50 cases; the console's optional Groq re-ranking is outside this benchmark.

## Run 3 item 4 status: DONE (runtime-prediction baselines; research only)
- `runtime_baselines.py`, CLI `python -m pact.cli runtime-baselines` -> `.local/evaluations/runtime-baselines{.json,-slices.csv,-manifest.json}` (manifest has sha256 of each file + snapshot id). Deterministic: run twice -> identical hashes (also asserted in `tests/test_runtime_baselines.py`). The live formula (38 + 3 x images s) is untouched and has a regression test.
- Protocol: frozen chronological split of the 185 successful GPU lifecycles by arrival: 102 train / 37 calibration (later window) / 46 test, same boundaries as the existing `runtime_model.evaluate`; outcome-availability cutoffs prevent future outcomes leaking. Models predict log runtime: global median, per-slice median, ridge linear (8 request features). Calibration: two-sided split conformal, 90% target, globally or per model-request slice (slice used only if it has >= 9 calibration rows, else falls back to global). Slices: GPU model request (unconstrained 23 test rows / T4 11 / other-or-multiple 12) and GPU count.
- Reproduced results (test window, n=46): empirical coverage 0.93-0.98 across the six candidates (Wilson 95% lower bounds 0.86-0.92), so the 90% target held in this window. BUT intervals are enormous: median width ~112k s (linear) to ~565k s (median), upper/lower ratio ~2,200x (linear) to ~20,000x (median) because lifecycle runtimes span 18 s to 1.3 M s. The linear model narrows intervals about 4x versus the medians but has higher point error (MAE 6.3k s vs 3.5k s). Conclusion: these features carry little runtime signal; coverage here is mostly achieved by width. Do NOT use these intervals for reservations.
- Caveats: only 185 rows; slices under 20 test rows are flagged `indicative_only`; conformal coverage is marginal and assumes exchangeability (drift can break it per slice); target is a lifecycle proxy, not this platform's workload.
- Next if pursued: more data (not Borg/v2026 without asking), log-scale or heavy-tail-aware features, time-of-arrival drift check, tighter per-slice calibration with more rows.

## Run 4 (user): items 1-5 (authorization matrix, counterfactual preview, incident queue, scheduler baselines, benchmark to 50)
## Run 4 item 1 status: DONE (tenant authorization matrix)
- `tests/test_authorization_matrix.py` (~175 cases). Routes come from the app route table (flattening included routers); `test_every_route_is_classified` fails when a route has no stated policy (or a stale entry exists). Each AUTHED route is called with: no login (401), expired session (401), every wrong role in the same tenant (403, and allowed roles are not 403), a user of another tenant in every role (403/404, no foreign id/title/name in body; admin must get 404), plus focused tests for: cursors (foreign and junk), listings, offers visibility, market notice stream, per-entity event streams (404 before streaming), runner tokens bound to their tenant, removed extra membership (falls back to home role and home org immediately), workspace switching into a foreign org, foreign ids inside request bodies (same answer as a missing id), and error bodies (identical for foreign and missing ids).
- Defect found and fixed (TIGHTENING only): the OpenAPI schema and Swagger UI (`/api/docs`, `/api/openapi.json`, `/redoc`) were public and listed every route including admin ones. They are now off unless `PACT_API_DOCS=1`. README updated. No permission was loosened and sign-in is unchanged.
- Skeptical self-review of the diff, checked: (1) only one production line changed (FastAPI constructor + `import os`); (2) no route, dependency or role check changed; (3) the SPA catch-all still 404s `api/` paths and serves index.html for `/redoc`, which contains no schema; (4) nothing else reads the docs URL (grep: README only); (5) cookies are HttpOnly + SameSite=Strict, writes pass an Origin/Sec-Fetch-Site guard, responses under /api are `no-store`; (6) every by-id lookup in api.py/market.py/explain.py/membership.py/live.py goes through `scoped`/`entity` or an explicit org check (grepped each `db.get(<model>, id)`); (7) sessions are looked up by sha256 digest, role and workspace are re-read on every request.
- Observations NOT changed (design questions for you): (a) any `admin`/`producer`/`consumer` member can list and revoke ANY invitation of their org, not only their own; (b) `/api/health` reveals the database engine to anonymous callers; (c) `/api/v1/config` returns the example contract and database kind to any signed-in user; (d) the market notice stream sends global event sequence numbers and kinds for offer/capacity events across tenants (offers are public to participants by design; no ids or titles); (e) quote creation checks the offer before the policy, so a foreign policy id yields 409 (offer unavailable) when the offer is full; it is indistinguishable from a missing id, so nothing leaks.
- Test hygiene: the module cancels its jobs and pauses its offer at teardown so the shared runner stays free for other tests. It enrols extra runners in the shared test DB.

## Run 4 item 2 status: DONE (counterfactual preview)
- `POST /api/v1/jobs/preview/counterfactual` (any signed-in role, tenant-scoped like `/jobs/preview`). Body = job fields (no uploads) + optional `edits` (typed: `deadline_seconds` 60-86400, `max_charge_cents` 0-100000, `grid_zone` short code) + `suggest`. With no edits it auto-suggests when the job has no eligible placement (or on request): up to two larger deadlines, two larger charge caps and each other enrolled runner region, plus one combined option. Each option re-runs the existing `live.placement` feasibility check against an in-memory COPY of the policy rules (`SimpleNamespace`; the stored policy is never touched). Result per option: feasible, typed `blocking_codes` / `resolved_codes` / `new_codes` of the nearest-to-feasible candidate, and the selected placement summary. Nothing is stored, reserved or created (asserted in tests: job count and policy rules unchanged).
- Applying a change = creating a policy REVISION through the existing reviewer-gated endpoint, then a reviewer approves it. The NewJob screen shows a "What would make this feasible?" panel (auto-runs when the preview has no placement; "Explore changes" on request), a before/after diff, and an explicit "Accept and create a revision for review" button for admin/reviewer; other roles are told to ask a reviewer. No permission loosened.
- Tests: backend counterfactual test (determinism, resolved/remaining codes, validation 422s, no uploads, foreign tenant 404, on-request mode); route added to the authorization matrix; frontend `counterfactual.test.ts`.
- Limits: only deadline/charge cap/region edits (as requested); absolute `deadline_utc` rules are not varied; the suggested grid is a few fixed steps, not an optimiser. Not browser-tested.

## Run 4 item 3 status: DONE (operator incident queue)
- `incidents.py` + migration 0007 (`incident_records`, additive; verified up/down/up on SQLite). Incidents are DERIVED from existing state, nothing duplicated: stale runner (heartbeat older than the 25 s TTL, not paused), uncertain attempt (`execution_unknown`), failed output (attempt failed with the runner's fixed "rejected the output manifest" message, now the shared constant `live.OUTPUT_REJECTED`), plus adjustment requests (the only new stored incident type). Ownership/resolution live in `incident_records`; an incident's id is a hash of (org, kind, subject, episode) so a stale runner that recovers and goes quiet again is a NEW incident, and a resolved one stays hidden only for its own episode.
- Endpoints (admin/operator only): `GET /api/v1/incidents?status=active|resolved|all`, `POST /incidents/{id}/claim`, `POST /incidents/{id}/resolve` (note of at least 12 characters is recorded with the actor and time; events `IncidentClaimed`/`IncidentResolved`), and `POST /market/bookings/{id}/adjustments` (buyers, once the booking is final, one open request per booking). Each incident returns evidence (event kind + sequence, app links), permitted actions and its owner. Reconciliation REUSES the existing logic: extracted to `live.reconcile_attempt`, now shared by `/jobs/{id}/reconcile` and the incident resolve.
- Rules: an uncertain attempt can only be resolved by actually reconciling (after its reserved window; only by the job's own org), so it cannot be dismissed while capacity stays held; adjustment requests need an accept/decline outcome and make NO ledger entry (there is no settlement ledger yet); another operator cannot claim or resolve an owned incident; other tenants get 404 and an empty queue. A producer operator sees incidents for jobs on its runners with only structured facts (public label, event kinds/sequences, no titles, no job or attempt ids).
- Frontend: Incidents screen (admin/operator nav only) with evidence links restricted to app routes (`safeHref`), claim, resolve with a required note. Tests: three backend tests (uncertain flow incl. ownership and tenancy, failed output + stale runner, adjustment lifecycle), four route entries in the authorization matrix, `incidents.test.ts`.
- Limits: requesters cannot yet read their own adjustment's status in the UI (they get the id on filing; resolution is visible to the owning org's operators); no notifications; adjustment queue lives with the booking's producer org. Not browser-tested.

## Run 4 item 4 status: DONE (scheduler baselines in the research replay; research only)
- Two practical baselines added next to the existing arms (`research.BASELINE_ARMS`, not in `ARMS`, so earlier outputs are byte-identical): `easy_backfill` (FCFS order, conservative backfilling, horizon 8) and `edf_aging` (EDF where waiting shortens the effective deadline by one slot per two slots waited).
- `python -m pact.cli scheduler-baselines --seeds 20 --jobs 90` writes `scheduler-baselines.json`, `.csv` and `-manifest.json` (sha256 per file). Two full runs gave identical hashes. Tests: `tests/test_scheduler_baselines.py`.
- Labels: measured = NESO carbon actuals only; trace-derived = arrivals, runtimes, GPU requests; modeled = supply, prices, budgets, predictions, power and every simulated outcome.
- Reproduced result (20 seeds, 90 jobs, no policy rules): all arms tie on admitted/completed/on-time (0.996/0.932/0.932), utilization (0.149) and overruns. `easy_backfill` equals `fcfs` and `edf_aging` equals `edf` on every metric, so aging and backfilling change nothing at this load.
- Versus `carbon_aware`, both baselines are better on wait p95 (0 vs 46.5 min), bounded slowdown (1.0 vs 1.11) and cost per completed (about -0.03 credit), but worse on carbon (about +200 g total, +2.4 g per completed job). Versus `policy_only` they are better on wait and slowdown, worse on cost (+0.008) and carbon (+33 to +41 g). The CP-SAT arms trade extra wait for lower carbon; the simple baselines do not lose on service here.
- Caveats: the replay is lightly loaded, so it does not stress any scheduler. Fragmentation and fairness are not reported. Calibrated-vs-median predictions with backfilling are not covered. No policy rules are configured.

## Run 4 item 5 status: DONE (support benchmark extended from 37 to 50 cases)
- 13 cases added in `support_bench.py` from the plan's scenario table (new roles per scenario: producer, operator, admin; one more injection case with planted canary text). All 50 pass; the six checks and the canary check are unchanged. `test_support_benchmark.py` now requires at least 50 cases.
- **No operator has reviewed the expected answers.** The developer wrote them from the situation table in `support.py`, so a pass means the rules agree with the developer's reading, not with an operator's. The plan target is 50 operator-reviewed cases; the count is met, the review is not (still under Needs human).
- Several cases overlap their neighbours (same situation, different role); they test role permissions more than new situations. Real pilot incidents should replace them.

## Suggested next batch (ranked by value)
1. Needs-human items that block a real pilot: confirm migrations 0005-0007 applied on Render, set S3 settings, add a reviewer account, run a GPU runner against the live URL (also exercises the stage-timing code), then a browser click-through of the reviewer inbox, what-if panel and incident queue.
2. Operator review of the 50 support-benchmark expected answers; replace overlapping cases with real incidents.
3. Restore drill on the deploy database and a written runbook entry.
4. Decide on the five unchanged authorization observations in Run 4 item 1 (each loosens or changes behaviour, so it needs approval): restrict invitation revoke, trim `/api/health` and `/config` for anonymous callers, tighten the market notice stream, check policy before offer in quote creation.
5. Scheduler research: re-run baselines at a heavier, separately disclosed load so backfilling and aging can differ; add fragmentation and fairness metrics; test calibrated vs median predictions with backfilling.
6. Keyboard and screen-reader accessibility pass on the new screens.

## Bug fix: `pact.cli import` crashed on Render (UnboundLocalError)
- Symptom (Render startup log): `UnboundLocalError: cannot access local variable 'import_sources'` at `cli.py` `card = import_sources()`, then "dataset import failed; research snapshots unavailable". The app started anyway, so research snapshots were missing on the live site.
- Cause: my `runtime-baselines` and `scheduler-baselines` branches in `main()` did a function-local `from .datasets import import_sources, read_snapshot`. Python then treats `import_sources` as local to ALL of `main()`, so the `import` branch (which uses the module-level import) read it before assignment. My tests missed it because they called the modules directly, not `pact.cli main()`.
- Fix: the local imports now bring in only `read_snapshot`. `tests/test_cli.py` (new): runs `import` through `main()`, parses `--help` for every subcommand, runs `support-benchmark`, and an AST check that nothing bound inside `main()` shadows a module-level name. Verified that two of these fail on the old code. No other subcommand had the problem.
- `deploy/entrypoint.sh`: a failed import now prints `ERROR: dataset import failed (exit N); research snapshots are UNAVAILABLE ...` to stderr (success prints `dataset import ok`). The API still starts. Check the Render log for that line after the next deploy.

- Draft pull request opened: https://github.com/afkscoped/Pact-Compute/pull/1 (head `sashank-talapaneni:sasha-work`, base `main`). Its description carries the migration warning (0003-0007 run automatically at every deploy), the numbers, the not-verified list, review steps and the CLI import bug fix. Do not merge until the warning is handled.

### 18 December 2026 · Sohan checkpoint
- [x] Added local presenter checks, a simulated three-user regression, billing evidence windows and per-attempt chart bounds. See [host steps](SOHAN_HOST_HANDOFF.md). Full regression still running at checkpoint.
- [x] CI was red on this branch for one reason: `psutil` was missing from `requirements-win-py312.lock.txt`. Pinned to 7.0.0, as in `scripts/demo.ps1`.
- [x] People and access has a **Project membership** form, so an admin can add existing researchers to a project (`frontend/e2e/membership.spec.ts`). The class-list import no longer claims a `projects` column, which the server ignored.
- [x] `scripts/rehearse_upgrade.py` backs up a SQLite demo database and rehearses the upgrade on the copy (`tests/test_rehearse_upgrade.py`). On empty databases, `bb510cf` to this version adds 10 tables and changes none. The live database has not been tested or changed.
- [x] Nithesh's handoff is cut down to agent update, login, T10, T25 and the literature table. **The agent at `bb510cf` still answers challenges after `reclaim on`**, so he must stop it and start the updated one. Host steps moved to `SOHAN_HOST_HANDOFF.md`.
- [x] Shared server on 8767 upgraded from `bb510cf` to `3055545` after a passing rehearsal; details in `SOHAN_HOST_HANDOFF.md`.
- [x] 18 Dec ~3:45 IST: live end-to-end check. Researcher accounts `sashank` and `nithesh` (RTX Lab) created; temporary passwords in `.local/faculty-demo/team-credentials.json`, shown by `demo-accounts.cmd`. All 12 logins work in both sign-ins with the right role; no server error on any page API; 8 wallets match their ledgers; all 62 evidence numbers match their source files. Short demo script: `DEMO_TODAY.md`.
- [x] Private images: photos over 1 MB or 4 megapixels were refused, so most phone photos failed. The page now shrinks them before upload (`frontend/e2e/images.spec.ts`).
