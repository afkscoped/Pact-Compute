# HANDOFF — Teammate A (goes FIRST): real GPUs, GPU depth and spot re-execution

> **Update 15 December 2026:** batch 2 is reviewed. To finish it, start with [`TEAMMATE_A_FINISH.md`](TEAMMATE_A_FINISH.md) (owner's message, what is left, and a ready prompt for your coding agent). The owner's fixes are on branch `sasha/batch-2-review`.

Written 12 December 2026 by the repo owner. Your name: `<fill in>`. Your GitHub user: `<fill in>`.

**You go first. Teammate B starts only after your pull request is merged into `main`** (section 9 explains the hand-over). So: finish, test, push, open the PR, tell the owner and Teammate B.

Your batch, in this order:

| # | Task | What it gives the project |
|---|---|---|
| 1 | **R1** Link your real GPU and run real work through the platform | First real-hardware proof that agent, metering and verification L1–L5 work |
| 1b | **TS** Create the team's Tailscale network and run an interim shared server on your PC (section 2.4) | The owner's and Teammate B's GPUs can join one server from anywhere; unblocks the two-GPU checks |
| 2 | **G1** NVML per-process accounting | Proof that *our* process (not something else) used the GPU |
| 3 | **G2** Health checks: XID, ECC, thermal throttling, PCIe link width | Nagios-style alerts for real GPU faults |
| 4 | **R3** L6 spot re-execution | The last verification layer: re-run a finished job on another node and compare |
| 5 | **R2** Measure every template on your real GPU | Real throughput / energy / VRAM numbers instead of estimates |
| 6 | **G3** Real fractions on a consumer GPU | A "half GPU" really is limited to half |

If you use a coding agent (Claude Code, Cursor, Copilot…), **section 10 is the master prompt**: paste it as the first message. Read this whole file yourself first anyway; you are the one who runs the GPU and approves downloads.

---

## START HERE: read these files, in this order (≈1.5 hours)

All paths are from the repository root. Read 1–4 fully before you touch anything; 5–8 only the parts named.

| # | File | Read | Why |
|---|---|---|---|
| 1 | `HANDOFF_TEAMMATE_A.md` (this file) | all | Your tasks, designs, tests, hand-over and master prompt |
| 2 | `CLAUDE.md` | all | Project rules (branches, secrets, database, installs) and the Windows commands that work |
| 3 | `TEAM_HANDOFF.md` | all | How the three of us and three GPUs fit together, every credential and who holds it, answers to last week's questions, task order |
| 4 | `pact-compute/deploy/agent/README.md` | all | The official "join your GPU" guide and troubleshooting table |
| 5 | `HANDOFF.md` | the first status paragraph, then the section **"PACT-Compute 2.0 GPU platform: teammate handoff"** §1 (what exists), §2 (rules), §3.3 and §3.5 (run locally, join a GPU), §4 rows R1–R3 and G1–G3, §5 (pitfalls), and the newest lines of §6 (progress log) | Current state and the task board you tick. **Skip** everything from "PACT-Campus — 5 December 2026" down: that is history |
| 6 | `PACT-Compute_Redesign_Plan.md` | §0 summary, §5.7 metering, §5.8 node agent and GPU layer, §6.1 verified compute accounting (the L1–L6 design), §9 hybrid federation (teammates' GPUs), §11 designer questions | The design your tasks implement and the reasons behind it |
| 7 | `PACT-Compute_Plan_v3.md` | §3 audit against the brief, §5 work plan | What the mentors asked for and what is still missing |
| 8 | Code, in this order (paths under `pact-compute/`) | `backend/pact/platform/agent/__main__.py`, `agent/gpu.py`, `agent/executor.py`, `workloads/sdk.py`, `workloads/gemm_burn.py`, `workloads/embeddings.py`, `allocation.py` (`agent_sync`, `apply_report`, `commands_for`, `finish`), `verification.py`, `metering.py`, `monitoring.py` (`passive`), then the tests `tests/test_platform_api.py`, `tests/test_platform_sybil.py`, `tests/test_platform_logic.py` | Everything you change, and how existing tests drive the agent over HTTP |

You do **not** need: `.env` (your batch never uses the shared database), `PACT-Compute_Industry_Roadmap.md`, the `campus` research code, the older marketplace (`/api/v1`) code.

---

## What the mentors asked for, and where your tasks fit

The project brief (the owner's prompt to the planning session on 11 Dec 2026, summarised) and what your batch must show for it:

| Brief item | Status before you | Your part | What you must be able to demo when done |
|---|---|---|---|
| Admin tracks GPU usage: "how much work is being done, at what rate and for how long" | Metering every 10 s exists, but only on simulated GPUs | **R1, R2** | A real job on your GPU with metering lines, throughput, power and energy per unit of work, measured — not estimated |
| "A CLI by which people can verify the work is actually being done" | `pact verify` shows L1–L5, never run on real hardware | **R1, R3, G1** | `pact verify <job>` on a real job: L1–L5 verified, the process check, and L6 re-execution result |
| "Option to slice the GPUs" | Fractions are a memory limit only; MIG only on catalogue data-centre GPUs | **G3** | A half-GPU job that cannot exceed its memory share, and an honest label for what a fraction means on each OS |
| "Look into Nagios and how it runs" | Nagios-style checks exist, but only disk and simulated health | **G2** | Real XID / ECC / thermal / PCIe checks on your node with SOFT/HARD states and drain on hard failure |
| "Backend part: GPUs, their drivers, CUDA programming… to make the platform more robust" | Agent uses NVML for telemetry and CUDA for challenges | **G1, G2, G3** | Per-process NVML accounting used in verification; driver-level health; CUDA MPS where the OS allows it |
| "Workloads must be larger, more realistic" | 8 templates, throughput never measured on a real GPU | **R2** | A committed measurement report per template on your GPU |
| "Use teammates' GPUs on a hosted server, from remote locations" | Agent code tested only with simulated GPUs; no team network | **R1, TS** | The team tailnet running; your interim server reachable over HTTPS from another network; your GPU and the owner's GPU joined to it, ready, running work |
| "Novelty, not a copy of Run:ai" | L1–L5 verification is the novelty pillar; L6 missing | **R3** | Spot re-execution on a second node, tolerance comparison, dispute + reputation on mismatch — the full "pay only for proven work" loop |
| "Real-time integration to the finest details" | Live stream (`/api/v2/stream`) exists | all | Your new results (process check, health checks, L6) appear live in the console without reload, using the existing notice feed |

If you're unsure whether something is in scope, check it against this table: if it doesn't serve one of these rows, it isn't your batch.

---

## Questions you might have (already answered)

**Do I need to run the database migration or touch the Neon database?** No. Your whole batch runs on SQLite (tests) and a local SQLite server (manual checks). The team hub uses its own PostgreSQL in Docker Compose (owner + Teammate B); the old Neon database is not used any more. Never put the Neon URL from `.env` in a command.

**Do I need the hosted server before I can start?** No. Sections 2.3–3 and most of 4–7 work on a server on your own PC. **You set up the team network yourself** (section 2.4): the Tailscale tailnet is yours to create and administer, and your PC is the interim shared server until the owner's permanent hub exists. You need it for the two-node L6 check (5.4).

**What do I need from the owner (and others), and when?**
| Item | When | If it isn't ready |
|---|---|---|
| This redesign branch merged into `main` | before you clone | Wait; ask the owner. Don't start from an older branch |
| The email addresses the owner and Teammate B use for Tailscale | for 2.4.1 (you invite them) | Ask them privately; never put them in git |
| The owner accepting your tailnet invite and joining your interim server with the RTX 4050 | for 2.4.3 / 5.4 | Agree a time window; otherwise Teammate B does the two-node check first thing in batch 3 — say so in your PR |
| Nothing for the tailnet itself | — | You create it with your own account (free plan, up to 3 users) |
| Later: the owner's permanent hub (H2) | after your batch | Not needed for your batch; your interim server covers it |

**Do I need Docker or Kubernetes?** No. That is Teammate B's batch.

**Who reviews and merges?** The owner. You open one PR for the whole batch (you may push your branch earlier as a *draft* PR for backup). Never merge it yourself, never push to `main`.

**Which design decisions are already made (don't reopen them)?**
* R3: reuse the agent heartbeat and the normal `start` command (re-execution = a normal workload of kind `verification` with `reexecution_of`), no new transport; compare with tolerance; only gemm-burn and embeddings are eligible in this batch; the researcher is never charged; the re-run must avoid the original's nodes; deterministic sampling seeded by the workload id; tie-break with a third node when one exists.
* G1: no process names leave the PC (privacy), only pid / memory / util / `ours`.
* G2: unsupported counters report UNKNOWN, never CRITICAL; PCIe judged only under load.
* G3: CUDA MPS only on native Linux; Windows/WSL say "memory limit + time slicing".
* The console look (U1) is agreed: use the shared kit `frontend/src/ui/kit.tsx`; any new panel follows the style of `frontend/src/control.tsx` / `machines.tsx`.

**Which decisions are mine?** Numbers that need measurement (tolerances, thresholds like "foreign process uses > X %"), names of helper functions, small UI wording. Record each one in the HANDOFF.md progress log as a line starting `DECISION (needs review):` with the alternative and why — the owner reviews them in the PR. Anything that changes billing rules beyond "re-execution is free to the researcher", scheduler behaviour beyond "exclude these nodes", or the database schema beyond what a task needs: ask the owner first.

**Who does the other tasks?** Owner: R5, G4, H4, H1, H2, H5, merging, remaining redesign bits. Teammate B (after you): H3, H6, H7, U4, U6, S1, S2. W1 is unassigned. Don't do these in your branch.

**My GPU has under 4 GB / doesn't support something.** Run the templates that fit (gemm-burn, embeddings need ≥ 1 GB) and record "skipped: needs ≥ N GB" for the others — that is a valid result. A non-NVIDIA GPU can't join; tell the owner.

**Tests fail on a clean `main` before I change anything.** Stop, write down the failing test names and numbers, tell the owner. Don't fix unrelated failures in your branch unless they block you (then in a separate commit, explained in the PR).

**How do I report progress or a block?** A dated line in the HANDOFF.md progress log per finished task (what changed, how verified with numbers, what is left), and a message to the owner as soon as you're blocked with exactly what you need.

**What counts as done?** Every box in section 8 checked, every row in the brief table above demonstrable, and a PR whose description lets the owner reproduce your results.

**Secrets:** this file contains none. Anything in `<angle brackets>` is a placeholder. Never paste a real password, token, `.env` value or join token into git, a PR, chat, a screenshot or an AI prompt.

---

## 0. What the project is (2 minutes)

PACT-Compute is an admin-operated GPU allocation platform for a small team, modelled on NVIDIA Run:ai:
* **Admins** give projects GPU grants, quotas and credit budgets.
* **Researchers** request GPUs (whole, fractions, MIG slices, multi-GPU gangs) through the console *Request a GPU* wizard or the `pact` CLI.
* **GPU owners** (us three) run an **agent** on our PCs. The agent connects out to the server, reports telemetry every second, runs the work the scheduler places on it, and answers timed GPU challenges.
* **Every 10 seconds** of GPU use is metered and charged in credits — but only if it is **verified**:
  * L1 passport benchmark (is this really the GPU it claims to be?)
  * L2 Merkle GEMM challenge with Freivalds spot check (can it do the math in time?)
  * L3 physics check (do power, clocks and utilisation fit a real GPU?)
  * L4 workload fingerprint (does the telemetry look like the declared kind of work?)
  * L5 Ed25519 hash-chained progress receipts signed by the node key
  * **L6 spot re-execution — not built yet: that is your task R3.**

Code map (all under `pact-compute/`):
* `backend/pact/platform/` — the v2 platform (`/api/v2`). Key files for you:
  * `agent/__main__.py` (agent CLI: `doctor`, `enroll`, `benchmark`, `run`, `reclaim`, `status`), `agent/gpu.py` (NVML / nvidia-smi probe, telemetry sampling, challenge solving, benchmark), `agent/executor.py` (runs workload subprocesses, reads their `{"pact": ...}` stdout lines, signs receipts).
  * `allocation.py` (`agent_sync` = the heartbeat handler, `apply_report`, `commands_for`, `finish`), `verification.py` (all L1–L5 logic, `sampling_rate`, `fit_centroids`), `metering.py` (10 s intervals, disputes), `monitoring.py` (Nagios-style checks, `passive()`), `integrity.py` (`finding()`), `inventory.py` (nodes/GPUs, telemetry hub), `settings.py` (defaults incl. `verification.reexecution_base_rate = 0.05`), `models.py` (tables `p_*`).
  * `workloads/` — the templates (`__init__.py: TEMPLATES`: gemm-burn, resnet50-train, bert-finetune, llm-inference, lora-finetune, distributed-train, embeddings, workspace) and `sdk.py` (what a workload calls: `progress()`, `checkpoint()`, `emit()`; it also applies `PACT_MEMORY_FRACTION`).
* `backend/pact/campus/data/gpu_catalog.json` — the GPU catalogue (specs, TFLOPS, bandwidth, TDP; includes `rtx-4050-laptop`, `rtx-4060-laptop`, `rtx-3060`, …).
* `tests/` — pytest. `tests/v2_policy.py` = the authorization matrix: **every `/api/v2` route must be listed there** or the matrix test fails.
* `frontend/src/` — React console. New since 12 Dec: role workspaces (`workspaces.ts`), `compute.tsx`, `machines.tsx`, `control.tsx`, `lab.tsx`, shared kit `ui/kit.tsx`, data layer `v2.ts`. Help text for every page/panel in `help/content.ts` (a test enforces it).
* `deploy/agent/README.md` — the official "join your GPU" guide (section 2 below is the same, plus team specifics).

Rules that always apply (from `CLAUDE.md`, read it):
* Work on **your own branch**, never on `main`; never force-push, never rewrite history, no `git reset --hard` / `git clean`.
* Tests always run on **SQLite with the URL set in the command**, never against the Neon database in `.env` (it is a teammate's real database: no drop/truncate/reset/downgrade).
* No paid services, no system-wide installs except the NVIDIA driver, no huge datasets. CUDA PyTorch (~3 GB) is fine on your own machine — it is your decision.
* Never quote a measured number unless you measured it in this batch. Simulated telemetry stays labelled `simulated`.

---

## 1. Get the code and a green baseline (do this first, ~20 min)

Prerequisites: Windows 10/11 (or Linux / WSL2), Git, Python 3.12 (`uv python install 3.12` or the python.org installer for your user only), Node 22+, an NVIDIA GPU with a recent driver.

Clone to a **short path outside OneDrive** (deep paths make pip silently drop files; OneDrive locks `.venv`):
```powershell
git clone https://github.com/afkscoped/Pact-Compute.git C:\pf
cd C:\pf
git switch main
git pull
git log --oneline -3          # must include the owner's redesign merge (ask the owner if unsure)
cd pact-compute
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock.txt
cd frontend; npm.cmd ci; npm.cmd run build; cd ..
```
Baseline tests (≈2–3 min):
```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact_test.db'
.\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<you>/pt
cd frontend; npm.cmd test; cd ..
```
Expected on 12 Dec 2026: **about 647 passed, 9–10 skipped** (skips depend on the machine) and **57 frontend tests passed**. Write your exact numbers down: they are your baseline, and every commit must keep "passed" at least that high. A `PermissionError` printed after the summary is Windows temp cleanup and harmless.

Create your branch:
```powershell
git switch -c <yourname>/batch-2-real-gpu
```

---

## 2. Link your GPU (task R1, part 1)

You will do this twice: first against a **server on your own PC** (for developing and testing, works today), then against the **interim shared server** you set up yourself on the team's Tailscale network (2.4), which the owner's GPU joins too.

### 2.1 Driver check
```powershell
nvidia-smi
```
It must list your GPU and a driver version. CUDA 12.8 PyTorch wheels want driver **570 or newer**; with an older driver update it from nvidia.com, or use `cu126` instead of `cu128` below. On WSL2 install **only the Windows driver**, never a Linux driver inside WSL.

### 2.2 Agent environment (separate venv, CUDA PyTorch ≈3 GB download)
```powershell
cd C:\pf\pact-compute
py -3.12 -m venv .venv-agent
.\.venv-agent\Scripts\python.exe -m pip install --upgrade pip
.\.venv-agent\Scripts\python.exe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
.\.venv-agent\Scripts\python.exe -m pip install -r deploy\agent\requirements-agent.txt
.\scripts\pact-agent.ps1 doctor
```
`scripts/pact-agent.ps1` uses `.venv-agent` automatically. `doctor` must print your GPU with a catalogue id (e.g. `rtx-4060-laptop`), the driver and CUDA versions, and `CUDA available: True`. If it says "not in catalogue", note the exact name it printed — you will add it to `gpu_catalog.json` in R2.

Laptop: set Windows power mode to *Best performance* and "when plugged in, sleep after" to *Never* while sharing.

### 2.3 Local loop: a server on your own PC (SQLite, nothing shared)
Terminal 1 — the server:
```powershell
cd C:\pf\pact-compute
$env:PACT_STATE_DIR='C:/Users/<you>/pact-state'
$env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact-state/pact.db'
$env:PACT_URL='http://127.0.0.1:8765'
$env:PYTHONPATH='backend'
$env:PACT_ADMIN_PASSWORD='<choose a local-only admin password>'   # read only on the very first start
.\.venv\Scripts\python.exe -m uvicorn pact.api:app --host 127.0.0.1 --port 8765
```
Terminal 2 — sign in with the CLI and create a join token for your machine:
```powershell
cd C:\pf\pact-compute
.\scripts\pact.ps1 login --server http://127.0.0.1:8765 -u admin --admin
.\scripts\pact.ps1 nodes enroll <yourname>-pc --name "<Your name>'s PC" --pool campus
```
It prints a single-use `enroll_...` token and the exact command. (Console alternative: open `http://127.0.0.1:8765/#/platform/fleet` → *Enroll a real GPU*. Use exactly `127.0.0.1`, not `localhost`: the console refuses writes from a different origin than `PACT_URL`.)

Terminal 3 — the agent:
```powershell
cd C:\pf\pact-compute
.\scripts\pact-agent.ps1 enroll --server http://127.0.0.1:8765 --token <enroll_token>
.\scripts\pact-agent.ps1 benchmark      # measures FP32 TFLOPS + memory bandwidth = the passport (L1)
.\scripts\pact-agent.ps1 run            # leave it running
```
`enroll` creates `%USERPROFILE%\.pact-agent\` with the node's Ed25519 key. **That key never leaves this machine; never commit or copy it.** The node goes *burn-in* → *ready* after the passport. `pact submit` options: `--profile whole|fraction-0.5|mig-…`, `--count`, `--hours`, `--param key=value` (repeatable). Check: console *Machines → My GPUs* / *Control room* fleet map shows your node, `.\scripts\pact.ps1 nodes show <yourname>-pc` prints driver, CUDA, RTT and checks.

You also need a project with a grant to submit work: either run the demo seed once (`$env:PACT_ADMIN_PASSWORD='<same>'; .\.venv\Scripts\python.exe scripts\platform_demo.py --server http://127.0.0.1:8765` — it adds simulated GPUs in other pools too), or create a project + grant on pool `campus` in the console (*Control → Allocations*). Make sure the grant is on the pool your real node is in, otherwise the work lands on simulated GPUs.

### 2.4 Task TS: the team's Tailscale network and an interim shared server (yours)

**You own this.** You create and administer the team's Tailscale network ("tailnet"): a free private network that lets our three PCs reach each other from any home, college or mobile network, with HTTPS, without opening router ports or exposing anything to the internet. Until the owner's always-on hub exists (H2, after your batch), **your PC is the interim shared server**: the owner's and Teammate B's GPUs join it, and the two-node L6 check (5.4) runs on it.

#### 2.4.1 Create the tailnet (≈10 min)
1. Install Tailscale for Windows from `https://tailscale.com/download` (or `winget install tailscale.tailscale`). It is a VPN client and needs admin rights once; this install is agreed for the project.
2. Sign in with **your own** Google, GitHub or Microsoft account (with 2-factor on). This creates the tailnet on the free Personal plan (up to 3 users). You are its admin.
3. In the admin console (`https://login.tailscale.com/admin`):
   * **DNS** → turn on **MagicDNS** and **HTTPS certificates**. Note your tailnet name (`<tailnet>.ts.net`).
   * **Machines** → your PC → *Edit machine name* → `<yourname>-pc`. Your server's address becomes `https://<yourname>-pc.<tailnet>.ts.net`. (The name `pact-hub` is kept for the owner's permanent hub.)
   * **Users** → *Invite users* → the owner and Teammate B (ask them privately for the email they want to use). Then make the **owner an Admin too** (Users → owner → *Edit role*), so the team isn't locked out if you're unavailable.
   * Leave **Funnel off**. Never run `tailscale funnel`: it publishes a port to the whole internet.
4. Access rules: the default policy lets the three of us reach each other, which is fine to start. Once everything below works, tighten it in **Access controls** so members can only reach the server's HTTPS port (keep a copy of the default policy to revert if something breaks):
   ```json
   {
     "tagOwners": { "tag:pact-hub": ["autogroup:admin"] },
     "acls": [
       { "action": "accept", "src": ["autogroup:member"], "dst": ["tag:pact-hub:443"] },
       { "action": "accept", "src": ["autogroup:admin"],  "dst": ["*:*"] }
     ]
   }
   ```
   and give your PC the tag `tag:pact-hub` (Machines → your PC → *Edit ACL tags*) while it is the interim server. Check the owner can still open the server afterwards.
5. Check: `tailscale status` lists your PC; after they accept, the owner's and Teammate B's machines appear too.

#### 2.4.2 Run the interim shared server on your PC
Use a **separate state directory and port** from your development loop (2.3), so test data never mixes with shared data:
```powershell
cd C:\pf\pact-compute
$env:PACT_STATE_DIR='C:/Users/<you>/pact-shared'
$env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact-shared/pact.db'
$env:PACT_URL='https://<yourname>-pc.<tailnet>.ts.net'
$env:PACT_SECURE_COOKIE='1'
$env:PYTHONPATH='backend'
$env:PACT_ADMIN_PASSWORD='<a strong password, kept in your password manager>'   # read on the first start only
.\.venv\Scripts\python.exe -m uvicorn pact.api:app --host 127.0.0.1 --port 8766
```
In a second terminal publish it **inside the tailnet only**, with HTTPS:
```powershell
tailscale serve --bg 8766
tailscale serve status        # shows https://<yourname>-pc.<tailnet>.ts.net -> http://127.0.0.1:8766
```
The server still listens only on `127.0.0.1`; Tailscale terminates HTTPS and forwards to it. `PACT_URL` must be exactly the `https://…ts.net` address (the console refuses writes from any other origin). SQLite is fine for this interim server (a few users, one process); the permanent hub uses PostgreSQL in Docker Compose.

Stop sharing: `tailscale serve reset`. Stop the server: Ctrl+C.

#### 2.4.3 Bring the owner and Teammate B in
1. Open `https://<yourname>-pc.<tailnet>.ts.net`, sign in as `admin`, and before anything else enrol **MFA** for the admin account.
2. Create PACT accounts for the owner (role admin) and Teammate B (producer + researcher) with temporary passwords (console: *People and access*, `#/platform/people`). Send each password privately; they change it and enrol MFA at first sign-in.
3. Create a project with a grant on pool `campus` for the tests.
4. Create single-use join tokens, one per GPU:
   ```powershell
   .\scripts\pact.ps1 login --server https://<yourname>-pc.<tailnet>.ts.net -u admin --admin
   .\scripts\pact.ps1 nodes enroll <yourname>-gpu --name "<Your name>'s GPU" --pool campus --owner admin
   .\scripts\pact.ps1 nodes enroll owner-gpu --name "Owner's RTX 4050" --pool campus --owner <owner-username>
   ```
   Send each token privately to its GPU's owner (they work once). Teammate B gets theirs at the start of batch 3.
5. Join your own GPU to the shared server with a separate agent home (keeps your local-loop identity):
   ```powershell
   $env:PACT_AGENT_HOME="$HOME\.pact-agent-shared"
   .\scripts\pact-agent.ps1 enroll --server https://<yourname>-pc.<tailnet>.ts.net --token <your_token>
   .\scripts\pact-agent.ps1 benchmark
   .\scripts\pact-agent.ps1 run
   ```
   Run **one agent at a time** per GPU (stop the local-loop agent first). Two nodes claiming one GPU on the same server are flagged as a **sybil** duplicate (R4) and the second is blocked.
6. **Acceptance (this is H2's test, met for the interim server):** the owner, on a *different network* (e.g. phone hotspot), opens the address, signs in with MFA, and their agent enrolls and shows *ready* in the Control room fleet map next to yours. Record both GPUs, the RTT shown by `pact nodes show`, and the date in the progress log.
7. Agree time windows with the owner and Teammate B when your PC, the server and `tailscale serve` will be on; write them in the progress log.

#### 2.4.4 Later: the permanent hub
When the owner runs the permanent hub (Docker Compose, H2/H3) it gets the machine name `pact-hub` → `https://pact-hub.<tailnet>.ts.net`. As tailnet admin you then: approve and tag that machine `tag:pact-hub`, remove the tag from your PC, and set its key expiry to *disabled* (Machines → *Disable key expiry*) so the hub doesn't drop off after 180 days. Everyone re-enrolls agents there with new tokens (`$env:PACT_AGENT_HOME="$HOME\.pact-agent-hub"`). The interim server's data is test data and is not migrated; `tailscale serve reset` on your PC.

**What you hold after TS** (personal, never in git or chat): your Tailscale login (with 2FA), the interim server's admin password and MFA, the `pact-shared` state directory (contains the SQLite database and local credentials — don't share or commit it).

### 2.5 R1 acceptance runs (do these on the local loop now, repeat on the interim shared server after 2.4)
```powershell
.\scripts\pact.ps1 projects                                         # find your project id
.\scripts\pact.ps1 submit gemm-burn --project <project-id> --pool campus
.\scripts\pact.ps1 submit resnet50-train --project <project-id> --pool campus
.\scripts\pact.ps1 jobs
.\scripts\pact.ps1 verify <job-id>
```
1. **gemm-burn** → it runs on your GPU (agent terminal prints `start ...`), metering lines appear on the workload page every 10 s, at least one challenge passes, and `pact verify` shows **L1–L5 verified** and the receipt chain valid.
2. **resnet50-train** (or `embeddings` if VRAM < 4 GB) → progress, checkpoints, metering lines and credits charged.
3. **reclaim test**: while a job runs, `.\scripts\pact-agent.ps1 reclaim on` → the job checkpoints and goes back to waiting; `reclaim off` → it resumes from the checkpoint.
4. Write into HANDOFF.md progress log: GPU model, VRAM, driver, CUDA, PyTorch version, Windows/WSL, each check result, any error text.

If a verification layer fails on honest work, that is a **finding, not something to hide**: write down which layer, the numbers (from the Verification panel), and fix the threshold only with evidence (section 6 has the R2 calibration that is the right place for it).

---

## 3. G1 — NVML per-process accounting (agent + verification)

**Goal:** for every telemetry sample, know which processes used which GPU and how much memory, mark whether each PID belongs to a workload the agent started, and use that in verification.

**Where:** `agent/gpu.py` (`Probe.sample`, `_nvml_sample`), `agent/executor.py` (it knows each task's subprocess PID), `allocation.agent_sync` → `inventory.ingest` (telemetry arrives as a list of per-GPU dicts), `verification.py` (`physics_check`, `interval_status`), `metering.py` (where intervals get their status).

**Design:**
1. In `Probe.sample`, per GPU, add `processes: [{"pid": int, "mem_mib": float|None, "sm_util": float|None}]` using `pynvml.nvmlDeviceGetComputeRunningProcesses` (+ `nvmlDeviceGetGraphicsRunningProcesses` if useful) and, when supported, `nvmlDeviceGetProcessUtilization`. Every NVML call can raise `NVMLError_NotSupported`; catch it and set `"processes_supported": false` instead of crashing. On Windows (WDDM driver mode) `usedGpuMemory` is often `None` — keep `None`, don't invent 0.
2. The agent marks each PID `"ours": true` if it is a workload subprocess **or a child of one** (use `psutil.Process(pid).parents()`; `psutil` is already in the agent requirements). Add `"workload": "<id>"` for ours. Do not send other processes' names (privacy) — only `ours`, pid, memory, util.
3. Server: store it with the telemetry as today (no new table needed; it is inside the sample dict). If you add any column/table you **must** add migration `0010` (see CLAUDE.md: `alembic check` must stay clean).
4. Verification (new small function in `verification.py`, e.g. `process_check(samples, workload_id)`):
   * `ok`: the workload's own PID appears on each GPU it was placed on for most samples while it reports `running`;
   * `absent`: the workload says it is running but its PID never appears on the GPU → interval **suspect** (claims work it isn't doing on that GPU);
   * `shared`: foreign processes used > X % of memory/util during the interval → do **not** fail, but record `shared_gpu: true` so the physics/fingerprint thresholds are not blamed and the owner sees it;
   * `unknown`: the platform doesn't support per-process data → no effect (but shown).
   Feed this into `interval_status` alongside physics/fingerprint/receipts.
5. Console: on the workload page Verification panel show the process check result in plain English (`help/content.ts` if you add a panel).

**Tests to write** (`tests/test_platform_process_accounting.py`): pure-function tests for `process_check` (ok / absent / shared / unknown), an `agent_sync` test that sends telemetry with `processes` and checks the interval status, and an agent unit test with a fake NVML (monkeypatch) that raises NotSupported → `processes_supported: false`, no crash.

**Manual check:** run gemm-burn on your GPU, open the workload page → process check `ok`; start a second GPU program yourself (e.g. a quick `python -c "import torch; x=torch.randn(8192,8192,device='cuda'); [x@x for _ in range(2000)]"` in `.venv-agent`) during the job → `shared` shows up. Record whether your OS gives per-process memory (WDDM often doesn't).

---

## 4. G2 — Health checks: XID, ECC, thermal throttling, PCIe width

**Goal:** four new Nagios-style passive checks per GPU, sent from the agent, shown in the console and on `pact nodes show`, with SOFT/HARD states from the existing `monitoring.py`.

**Where:** `agent/__main__.py` → `passive_checks(workdir)` (today only `disk`) and the place in `cmd_run` that sends `body['checks']` on first sync and every ~60 s; server side `monitoring.passive(db, node, results, now)` already turns `{'service', 'exit_code', 'output'}` dicts into checks. Exit codes: 0 OK, 1 WARNING, 2 CRITICAL, 3 UNKNOWN. Output format like Nagios: `"THERMAL OK - no thermal slowdown | temp=64;83;90"`.

**Checks (service names `gpu<i>_xid`, `gpu<i>_ecc`, `gpu<i>_thermal`, `gpu<i>_pcie`):**
* **Thermal throttling**: NVML `nvmlDeviceGetCurrentClocksEventReasons` (older name `...ThrottleReasons`) bits `HW_THERMAL_SLOWDOWN`, `SW_THERMAL_SLOWDOWN`, `HW_SLOWDOWN`, `HW_POWER_BRAKE_SLOWDOWN`; or `nvidia-smi --query-gpu=clocks_event_reasons.hw_thermal_slowdown,...` (older drivers: `clocks_throttle_reasons.*`). WARNING if any thermal slowdown was active in the window, CRITICAL if it was active > 50 % of samples. Count over the sampling window, not one instant.
* **PCIe link width**: `pcie.link.width.current` vs `pcie.link.width.max` (and gen). **Laptop and desktop GPUs drop width/gen at idle to save power** — only judge it **while a workload is running** (util > 50 %); idle → OK "idle, not judged". WARNING if current < max under load.
* **ECC**: `nvmlDeviceGetTotalEccErrors` (volatile, uncorrected → CRITICAL; corrected rising → WARNING). Consumer GPUs don't have ECC → **UNKNOWN "ECC not supported on this GPU"**, never CRITICAL.
* **XID**: on Linux, NVML events (`nvmlEventSetCreate` + `nvmlDeviceRegisterEvents(..., nvmlEventTypeXidCriticalError)`, poll with `nvmlEventSetWait` in the sampler thread) or kernel log lines `NVRM: Xid`. On Windows these events are usually not supported → UNKNOWN with that reason. Any XID in the window → CRITICAL with the XID number (XID 79 "fallen off the bus", 48 double-bit ECC, 13/31/43 are app faults → WARNING).
* Optional: a server-side handler that **drains** the GPU on HARD CRITICAL (`monitoring.drain_gpu_handler` exists — reuse it) so no new work lands on a faulty GPU.

**Tests** (`tests/test_platform_gpu_health.py`): the check-building functions with fake NVML values (each state, including NotSupported → UNKNOWN and idle PCIe → OK), and an `agent_sync` test that sends the four checks and asserts the monitoring rows/state types (SOFT then HARD after `max_attempts`).

**Manual check:** `pact nodes show <node>` lists the new checks; run gemm-burn and watch the thermal check on a laptop (they often throttle — that is a real result, record it); PCIe shows current/max under load.

---

## 5. R3 — L6 spot re-execution (the main research piece)

**Goal:** a random sample of finished work is re-run on a **different** node with the same template, parameters and seed; the server compares the results; a mismatch disputes the charged intervals and lowers the producer's reputation. Sampling is more frequent for new/doubtful nodes (Proof-of-Sampling style).

**Decided protocol (agreed with the owner; do not invent a new transport):** reuse the existing agent heartbeat (`POST /api/v2/agent/sync` → `commands_for` returns commands; the agent already understands `start`, `stop`, `challenge`). A re-execution is just a **new workload** of kind `verification`, started with the normal `start` command on another node. No new agent command type is needed unless you find you must; if you add one, keep it backwards compatible (old agents ignore unknown types).

### 5.1 Make results comparable (do this first)
GPU float results are **not bit-identical across GPU models** (different kernels, TF32, atomics). So results are compared by a *result summary with a tolerance*, plus an exact digest when it happens to match:
* Add to `workloads/sdk.py` a helper `result(digest: str, summary: list[float], **meta)` that emits `{"pact": "result", ...}`.
* In `agent/executor.py`, handle `kind == 'result'` like `artifact`: put it into the signed receipt chain (so it can't be swapped later) and into the report (`report['result'] = {...}`).
* Make **gemm-burn** and **embeddings** deterministic and emit a result:
  * gemm-burn: generate inputs from a seed param (`params.seed`, default from the workload id) with `torch.Generator`, compute, and emit `summary` = e.g. 16 numbers (row sums of a fixed set of rows of the product, as float64) and `digest` = sha256 of the rounded summary. Prefer integer-valued fp16 inputs in a small range so the sums are exact (like the L2 challenge does with integers).
  * embeddings: it already seeds `manual_seed(42)`; take a fixed slice of the output (e.g. first 64 rows), emit summary = per-row norms + a few cosine similarities; digest of the rounded array.
* Training templates (resnet/bert/lora) are **not** re-executed in this batch (non-deterministic by nature); state that in the docs. Interactive `workspace` never.
* Server compare function in `verification.py`: `compare_results(a, b, rel_tol=1e-3, abs_tol=1e-4)` → `identical` (digests equal) / `equivalent` (all summary numbers within tolerance) / `mismatch` / `incomplete` (a side has no result). Choose tolerances from evidence: run the same job twice on your GPU and once on another GPU (owner's RTX 4050 or Teammate B's) and record the max difference — write the numbers in the progress log.

### 5.2 Server side
* `settings.verification.reexecution_base_rate` exists (0.05). Probability per finished eligible workload = `verification.sampling_rate(gpu.rep_alpha, gpu.rep_beta, base=reexecution_base_rate)` (it already falls with good reputation and rises for new nodes). Use a **deterministic RNG seeded from the workload id** (e.g. `random.Random(workload.id)`) so tests are reproducible; allow a test override.
* Hook: in `allocation.finish(db, w, 'succeeded', ...)` (or right after it in the controller cycle) — if eligible and sampled, create a re-execution workload:
  * same template/params/seed/profile/count, `kind`/marker `verification`, `spec.reexecution_of = <original id>`, `priority_class` low, **excluded nodes** = the original's nodes (the scheduler must not place it there — add an `exclude_nodes` constraint in `scheduler.py`/`build_state` placement, with a test),
  * charged to the platform, **not** the researcher (no hold on their project wallet; use an org-level verification account or `charge` = 0 and record GPU-seconds only — follow how `metering.py` treats unverified intervals),
  * if no other suitable node exists, leave it `pending` with a clear reason ("needs a second node with ≥ X GB") and **time it out** after e.g. 24 h with outcome `skipped: no second node`; never block or delay the original's billing forever.
* When the re-execution finishes: `compare_results(original.result, reexec.result)`:
  * `identical`/`equivalent` → record `verification.reexecution = {status, rel_diff, node}` on the original, reputation `update_reputation(..., passed=True)` for the original node's GPUs;
  * `mismatch` → create a `Dispute` (`models.Dispute`, see how `metering.py` line ~266 creates them) for the original's charged cents, `update_reputation(..., passed=False, weight=3)`, an integrity `finding('reexecution_mismatch', 'critical', ...)`, a workload event and a live notice (use the same feed publish as other workload events). The dispute goes to the admin to resolve (`metering.resolve_dispute` exists).
  * Note: if the **re-executor** is the dishonest one, a mismatch can't tell who lied. Handle with a tie-break: on mismatch, schedule a third run on a third node if one exists (majority wins); if not, dispute without blaming either reputation and say so. Document this limitation.
* API: show it — `GET /api/v2/workloads/{id}` should include `verification.reexecution`. If you add any new route, add it to `tests/v2_policy.py` with roles. Consider `pact verify <job>` printing an L6 line.
* Console: the workload Verification panel shows **L6** (sampled? pending/ok/mismatch, on which node, max relative difference). This also unlocks the planned verification chips L1–L6.

### 5.3 Tests (`tests/test_platform_reexecution.py`)
* compare_results: identical, equivalent within tol, mismatch, incomplete.
* sampling: deterministic for a given id; new node sampled more often than a high-reputation node (use the real `sampling_rate`).
* end to end with **two fake agents via the HTTP routes** (look at `tests/test_platform_sybil.py` / `test_platform_api.py` for how tests enroll agents and call `/api/v2/agent/sync`): node A finishes gemm-burn with a result → re-execution created, **placed on node B only** → B reports the same summary → original marked ok, reputation up; second case B reports a different summary → dispute row, reputation down, finding raised.
* no second node → pending with reason, then times out as `skipped`.
* researcher's wallet is not charged for the re-execution.
* authorization: an outsider can't see the re-execution of another org's job (matrix test covers new routes).

### 5.4 Real check (needs two real GPUs)
Two real nodes on **one** server: yours + the owner's RTX 4050, both on your interim shared server (2.4.3), or Teammate B's after they join in batch 3. Set `reexecution_base_rate` to 1.0 for the test (`pact settings set verification reexecution_base_rate=1.0`), run gemm-burn, confirm a re-execution ran on the *other* node and came back `equivalent`; record the measured relative difference. Set the rate back to 0.05. If a second real node isn't available before your PR, say so in the PR and the progress log: Teammate B's batch starts by doing this check (they have the second GPU).

---

## 6. R2 — Measure every template on your real GPU

**Goal:** replace estimates with measurements for your GPU model.
1. For each template that fits your VRAM (`gemm-burn`, `embeddings`, `resnet50-train`, `bert-finetune`, `llm-inference`, `lora-finetune` if ≥ 6 GB): run it 3 times with default params on your idle GPU (close games/browsers with GPU use), record from the workload page/API: throughput (template's metric), average power (W), energy per unit of work (J per image/token/TFLOP), peak VRAM, and the L3/L4 verification result.
2. Write a small script `scripts/measure_templates.py` that does the runs through the API (submit → wait → read `/workloads/{id}` and `/workloads/{id}/metrics`) and writes `reports/real-gpu/<gpu-model>-<date>.json` (commit this; it's evidence, not a secret). Seeds fixed; label `provenance: real`.
3. Update the catalogue entry of your GPU in `backend/pact/campus/data/gpu_catalog.json` only where you measured (keep a `measured_on` note), and add your GPU if `doctor` said "not in catalogue" (match on the exact NVML name in `catalog.match`).
4. **Fingerprints:** collect labelled telemetry windows from these runs and call `verification.fit_centroids(labelled)`; compare with the current `CENTROIDS`. Only replace the constants if the new ones classify your honest runs better **and** still separate the kinds — write a test that the fitted centroids classify held-out windows correctly.
5. Calibrate R3 tolerances (5.1) and physics thresholds only from these measurements, and say so in the progress log.

---

## 7. G3 — Real fractions on a consumer GPU

**Today:** a `fraction-0.5` job gets `PACT_MEMORY_FRACTION=0.5`, and `workloads/sdk.py` calls `torch.cuda.set_per_process_memory_fraction(0.5, 0)`. That limits PyTorch's allocator only; compute is time-sliced, not limited.

**Do:**
1. Memory: prove the limit holds — a test workload (or param on gemm-burn, e.g. `params.try_alloc_gb`) that tries to allocate more than its share must fail **inside the job** with a clear message ("exceeded its 50 % memory share"), not crash the agent. Note: `set_per_process_memory_fraction(..., 0)` uses device 0 of the *visible* devices — check that with `CUDA_VISIBLE_DEVICES` set by the executor the index is right on a multi-GPU machine.
2. Compute: **CUDA MPS** with `CUDA_MPS_ACTIVE_THREAD_PERCENTAGE` and `CUDA_MPS_PINNED_DEVICE_MEM_LIMIT` works on **native Linux only** (not Windows, not WSL2). If you have native Linux: have the agent start/stop an MPS control daemon per GPU when fractional work is placed, pass those env vars to the job, and measure that two half-jobs each get ≈ half the throughput of a whole job. On Windows/WSL2: implement the detection, report `fraction_mode: "memory-limit + time-slicing"` in the node inventory so the console says honestly what a fraction means on that node.
3. Tests: executor sets the env vars for fraction jobs; MPS path is used only when the probe reports Linux + MPS available; the honest label appears in the node view.

---

## 8. Before you push: the full checklist

From `pact-compute/`:
1. Backend full suite (SQLite URL in the command) — passed ≥ your baseline + your new tests, 0 failed.
2. `cd frontend; npm.cmd run build; npm.cmd test` — build clean, tests ≥ 57 passed.
3. If you changed models: `alembic upgrade head` on a scratch SQLite file, then `alembic check` clean, downgrade/upgrade of your new migration clean.
4. TS done (2.4: tailnet with the owner and Teammate B invited, interim server reachable over HTTPS from another network, owner's GPU joined). Real runs from sections 2.5, 3, 4, 5.4, 6, 7 done on your GPU, results written in HANDOFF.md section 6 (progress log) with dates. Tick your boxes in HANDOFF.md section 4 (R1, R2, R3, G1, G2, G3).
5. Docs: update `deploy/agent/README.md` (new checks, what fractions mean per OS, re-execution), `help/content.ts` for any new panel.
6. `git status` / `git diff --stat`: only intended files. **Not** in the commit: `.env`, `*.db`, `.local/`, `~/.pact-agent*`, kubeconfigs, `reports/final-validation/contention-postgres.json` (restore it if a test rewrote it: `git restore reports/final-validation/contention-postgres.json`).
7. Commit in small steps with clear messages (one per task is good).

## 9. Push and hand over to Teammate B
```powershell
git push -u origin <yourname>/batch-2-real-gpu
```
Open a pull request into `main` titled `Batch 2: real GPUs, G1–G3, R2, R3 (L6 re-execution)`. In the description: what each task does, test counts before/after, real-GPU results (GPU, driver, numbers), what is **not** done and why, and the exact steps for a reviewer to reproduce. Then:
* tell the owner (reviews and merges — you don't merge yourself);
* tell Teammate B **after the merge**: "batch 2 merged at commit `<sha>`; the R3 two-node check is/isn't done; accept my Tailscale invite; the interim server is `https://<yourname>-pc.<tailnet>.ts.net`; your account and join token come by private message; my PC is on during `<time windows>`."
* Don't keep pushing to the same branch after the PR is merged; anything new = a new branch from the updated `main`.

---

## 10. Master prompt for your coding agent

Paste everything between the lines into your coding agent as the first message, from the repository root `C:\pf`. Fill in the `<...>` fields. Run it once for the whole batch; if the agent's context fills up, start a new session with the same prompt and add "continue from the progress log".

---

You are a senior engineer on PACT-Compute, a student team's admin-operated GPU allocation platform modelled on NVIDIA Run:ai (FastAPI + SQLAlchemy/Alembic backend under `pact-compute/backend/pact/`, v2 platform in `pact-compute/backend/pact/platform/`, React + TypeScript console in `pact-compute/frontend/`, pytest in `pact-compute/tests/`). I am `<your name>`, "Teammate A", and I own a real NVIDIA GPU: `<GPU model, VRAM, OS>`.

My batch, in this order: R1 (link my real GPU and run gemm-burn and resnet50-train end to end with L1–L5 verified), TS (I create the team's Tailscale tailnet and run an interim shared PACT server on my PC published with `tailscale serve`, section 2.4 — the tailnet admin console steps are mine to click, you give me the commands and checks), G1 (NVML per-process accounting used in verification), G2 (XID / ECC / thermal / PCIe passive health checks), R3 (L6 spot re-execution), R2 (measure every template on my GPU, fit fingerprint centroids), G3 (real fractions: memory limit everywhere, CUDA MPS on native Linux only, honest labels elsewhere).

**Read first, before writing code:** `HANDOFF_TEAMMATE_A.md` (all of it — it is my task spec; follow its agreed designs, especially section 5 for R3, its "Questions you might have" answers and its brief table), then every file in its "START HERE" table in that order, reading only the parts it names. Then tell me in a few lines: what you understood, the files you will change per task, and how you will prove each works. Continue without waiting unless a decision is not already made in my handoff.

**Hard rules:**
* Git: work only on branch `<yourname>/batch-2-real-gpu` (create it from an up-to-date `main`). Small commits with clear messages. Never push to `main`, never force-push, never rewrite history, never `git reset --hard` or `git clean`. Push only when I say so.
* Secrets: never print, log, commit or paste values from `.env`, `*.db`, `.local/`, `local-credentials.json`, `market-credentials.json`, `~/.pact-agent*` (node keys) or kubeconfigs. Don't dump environment variables. Placeholders in docs.
* Database: tests always on SQLite with the URL set in the command (`$env:PACT_DATABASE_URL='sqlite:///C:/Users/<me>/pact_test.db'`), never in `.env`. Never touch the Neon PostgreSQL in `.env`.
* Installs: no system-wide installs, no paid services, no big datasets. Ask me before any download over ~1 GB (CUDA PyTorch) — I run GPU commands and downloads myself if you can't.
* Tailscale: never run `tailscale funnel` (public internet); the shared server listens on `127.0.0.1` only and is published inside the tailnet with `tailscale serve`; never write tailnet names of other people, email addresses, auth keys or the shared server's admin password into git or logs.
* Real GPU: you may not be able to see my GPU; when a step needs the real GPU, give me the exact commands, wait for my output, and use only what I report. Never present simulated or guessed numbers as measured. Simulated telemetry stays labelled `simulated`.
* Windows: edit files with your edit tools or Python, never PowerShell `Get-Content`/`Set-Content` (they corrupt UTF-8).

**How to work:**
* Smallest correct change following existing patterns; read neighbouring code first.
* Every behaviour change gets a test; a bug fix gets a failing test first. Every new `/api/v2` route goes into `tests/v2_policy.py`. Any model change gets Alembic migration `0010…` (upgrade/downgrade/upgrade clean on scratch SQLite; `alembic check` clean).
* Agent code must never crash on unsupported NVML calls: catch NotSupported and report UNKNOWN / unsupported honestly.
* Re-execution compares results with a tolerance (float results differ across GPU models); calibrate tolerances from my measured runs; the scheduler must place a re-execution on a different node than the original; the researcher is never charged for it.
* After each task: run the full backend suite (`$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<me>/pact_test.db'; .\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<me>/pt` from `pact-compute/`), `cd frontend; npm.cmd run build; npm.cmd test`; the passed count must never go down (baseline: `<my baseline numbers>`). Tick the task in `HANDOFF.md` §4, add a dated progress-log line in §6 (what changed, how verified with numbers, what is left), update `deploy/agent/README.md` and `frontend/src/help/content.ts` where the change makes them wrong, then commit.
* If blocked by something only a person can do (a second real GPU, the hub address, a join token, a design choice), stop and tell me exactly what is needed. Don't work around it with fake data.
* Decisions the handoff leaves to me (measured tolerances, thresholds, naming, wording): make them from evidence and log each as a `DECISION (needs review):` line in the HANDOFF.md progress log with the alternative and why. Don't reopen the decisions the handoff lists as made; ask me before anything outside them (billing rules, scheduler semantics, schema beyond the task, other people's tasks).

**Quality bar:** production grade, not a demo — clear error messages that say what to do next, authorization on every route, no silent failures, idempotent controllers, honest labels (simulated vs real, verified vs unverified), plain-English help text.

**When the whole batch is done:** give me (1) per task: what changed and how it was verified, (2) test counts before/after, (3) real-GPU results table, (4) what is not done and why, (5) the exact `git push` command and a ready-to-paste PR title and description.

---
