# Teammate A (Nithesh): start here

## 0. DO THIS FIRST (17 December 2026): save your work and connect your GPU to the demo

**This section replaces everything below for now.** The owner runs the team demo on their laptop (the "hub"): PACT in
Docker Compose with PostgreSQL, Prometheus and Grafana, scheduling onto Kubernetes with the real KAI scheduler, and the
owner's RTX 4050. The demo works without you; your GTX 1650 joining it makes it a real multi-GPU, multi-location setup and
lets us run the two-GPU re-execution (L6) check live. Nothing here needs a coding agent; it is about 30 minutes.

### 0.1 Push everything you have (tonight)
Your last commit (`4309c3d`) says "continuation handoff", but no handoff file reached GitHub, so some work is still only on
your PC. In your clone (`C:\pf` or wherever it is), in PowerShell:
```powershell
cd C:\pf
git status                                   # what is changed or new
git switch -c nithesh/batch-2-finish         # a NEW branch of your own, from where you are now
git add -A
git status                                   # check the list BEFORE committing (next step)
```
Before you commit, make sure the list has **none** of these: `.env`, `deploy/compose.env`, anything under `.local/`,
`*.db`, `.pact-agent*` folders, `pact-compute/deploy/monitoring/secrets/`, kubeconfigs, files with passwords or join tokens.
If one is there: `git restore --staged <path>` to take it out again. Then:
```powershell
git commit -m "Nithesh: work in progress before the demo"
git push -u origin nithesh/batch-2-finish
```
Do **not** push to `main`, `sasha/batch-3-round-2` or `sasha/batch-3-deploy-ui-sim`; the owner merges your branch.
Also put 3–5 lines in the commit message or a short `NITHESH_NOTES.md`: what you finished, what is half done, what is
broken (for example: is the ResNet NaN on your GTX 1650 fixed?). Then message the owner "pushed".

### 0.2 Get the demo version of the code (after the owner says "merged to main")
Your agent must run the same code as the hub:
```powershell
cd C:\pf
git switch main
git pull --ff-only
```
Your existing `pact-compute\.venv-agent` (CUDA PyTorch) stays as it is; nothing to reinstall. Check:
```powershell
cd C:\pf\pact-compute
.\scripts\pact-agent.ps1 doctor              # must show the GTX 1650 and "CUDA available: True"
```

### 0.3 Tailscale: you are the admin of the team network
You already installed Tailscale and signed in; that created the team's tailnet with you as admin. Your progress file says
"Serve still requires account activation": that is two switches in the admin console. Open
`https://login.tailscale.com/admin` and:
1. **DNS** → turn on **MagicDNS**, then turn on **HTTPS Certificates**. (This is the "activation" Serve was waiting for.)
2. **Users** → **Invite users** → the owner's email (ask the owner privately; never put it in git). Invite Sashank too if
   he wants to open the console from his laptop.
3. When the owner has joined: **Users** → the owner → **Edit role** → **Admin**, so the team is not locked out if you are away.
4. Leave **Funnel off**. Never run `tailscale funnel` (it would put the server on the public internet).
5. Check: `tailscale status` lists your PC and the owner's laptop.

### 0.4 Join your GPU to the hub
The owner sends you **privately**: the hub address `https://<owner-laptop>.<tailnet>.ts.net`, your PACT account with a
temporary password, and a single-use join token for your GPU (`enroll_...`).
1. Open the hub address in your browser and sign in; change the temporary password when asked.
2. Stop any other PACT agent on your PC (Ctrl+C in its window): one agent per GPU, or the hub blocks the second as a
   duplicate GPU.
3. Enroll with a separate agent home, so your old local setup is kept:
   ```powershell
   cd C:\pf\pact-compute
   $env:PACT_AGENT_HOME="$HOME\.pact-agent-demo"
   .\scripts\pact-agent.ps1 enroll --server https://<owner-laptop>.<tailnet>.ts.net --token <enroll_token>
   .\scripts\pact-agent.ps1 benchmark
   .\scripts\pact-agent.ps1 run              # leave this window open during the demo
   ```
4. Check in the console: **My GPUs** shows your GTX 1650 as *ready*; the owner sees it on the Control room fleet map.
5. Run one check job yourself: **Request a GPU** → *GEMM burn-in* → pool `team` → Submit; it must reach *Succeeded* and
   show L1–L5 verified. **Do not use resnet50-train on the GTX 1650** (the NaN bug), use `gemm-burn` or `embeddings`.

Every new terminal needs `$env:PACT_AGENT_HOME="$HOME\.pact-agent-demo"` again before `pact-agent.ps1 run`.

### 0.5 During the demo
* PC plugged in, Windows power mode *Best performance*, sleep *Never*, agent window open, Tailscale connected, from the
  agreed time until the owner says it's over. No games or other GPU programs during it.
* The owner will run the two-GPU re-execution check: a job runs on one GPU and is re-run on the other. You don't need to do
  anything except keep the agent running. If your agent window prints errors, screenshot it (without tokens) for the owner.
* After the demo: `Ctrl+C` the agent. `.\scripts\pact-agent.ps1 reclaim on` also gives your GPU back at any time.

### 0.6 If something doesn't work
| Problem | Fix |
|---|---|
| `tailscale serve` / HTTPS error on the owner's side | MagicDNS and HTTPS Certificates must both be on (0.3 step 1) |
| Browser can't open the hub address | `tailscale status`: both machines online? Same tailnet? Ask the owner if the hub is running |
| `enroll` says the token is invalid | Tokens work once. Ask the owner for a new one |
| Node stays *burn-in* | Run `benchmark`, then keep `run` going |
| "duplicate GPU" on the fleet map | Another agent for the same GPU is enrolled on the hub; tell the owner which one to retire |
| Job fails on your GPU | Use `gemm-burn`, not ResNet; send the owner the job id |

### 0.7 After the demo
Your remaining batch-2 items (section 5 below: ResNet NaN fix, reclaim test, R2 measurements, G1–G3 manual checks) continue
on `nithesh/batch-2-finish`, started from the updated `main`. Push there; the owner merges.

---

# Earlier instructions (16 December 2026)

You take over the branch `sasha/batch-3-deploy-ui-sim` from Sashank (Teammate B). It contains everything in `main`
plus 15 commits of batch 3 and this handoff. Sections 1 to 8 are the current instructions. Sections 9 to 11 are the older details of
your own batch 2 tasks; where they disagree, sections 1 to 8 win.

## 1. Rules

- Work on `sasha/batch-3-deploy-ui-sim`. Never push to `main` or merge into it, never force-push or rewrite history.
- **Open no pull request until the team agrees.** This replaces the older "open ONE pull request" instructions, here and in
  `HANDOFF_TEAMMATE_A.md` and `HANDOFF_TEAMMATE_B.md`.
- Run `git pull --ff-only` before you start and before you push. Tell Sashank when you take over, so that only one of you
  pushes at a time.
- **Never use `.env` or the Neon database.** Tests use SQLite with the URL set in the command. Docker Compose uses its own
  local PostgreSQL.
- Never commit or share `deploy/compose.env`, kubeconfigs, node keys, join tokens, passwords or database files.
- Label simulated results as simulated. Tick a task only when its real check has passed.

## 2. Get the branch and set up

You need Git, Python 3.12, Node 22 or newer, Microsoft Edge and, for Compose and Tasks 7 to 9, Docker Desktop. Clone to a
short path outside OneDrive. In PowerShell:

```powershell
git clone https://github.com/afkscoped/Pact-Compute.git C:\pf     # skip this if you already have a clone
cd C:\pf
git status                                                        # an existing clone: commit your own work first
git fetch origin
git switch sasha/batch-3-deploy-ui-sim
git pull --ff-only
cd pact-compute
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock.txt
cd frontend; npm.cmd ci; npm.cmd run build; cd ..
```

You do not need a `.env` file. For Docker Compose, create **your own** `deploy/compose.env` (do not ask for Sashank's).
From the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\new-compose-env.ps1
docker compose up -d --build
docker compose ps                       # wait until both services are healthy
```

The script generates the secrets and never overwrites an existing file. Keep a copy in your password manager: without it
you cannot get back into the database in your Docker volumes. Full guide: [deploy/COMPOSE.md](deploy/COMPOSE.md).

## 3. Run the tests

From `pact-compute/`, in PowerShell. Create the folder `C:\Users\<you>\pact-test` first.

```powershell
# Docker Desktop puts kubectl on PATH. Without a cluster it hangs and 5 tests time out.
# This removes it for this terminal only.
$env:Path = ($env:Path -split ';' | Where-Object { $_ -notlike '*Docker\resources*' }) -join ';'
Get-Command kubectl -ErrorAction SilentlyContinue        # must print nothing

$env:PYTHONPATH='backend'; $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact-test/pact_test.db'
.\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<you>/pact-test/pt
cd frontend; npm.cmd run build; npm.cmd test; cd ..
.\.venv\Scripts\python.exe scripts\e2e.py                # browser tests, about 3 minutes, throwaway server
```

Last results on this branch (Sashank's PC, 16 December 2026, no NVIDIA GPU):

| Suite | Result |
|---|---|
| Backend | 767 passed, 10 skipped, 0 failed |
| Frontend | build clean, 65 passed |
| Browser | 22 passed |

A `PermissionError` printed after the pytest summary is harmless. With torch installed, one skipped test may run instead.
If you see failures before you change anything, stop and tell Sashank.

**NOT RUN: two browser tests that need a real NVIDIA GPU**, `exchange.spec.ts` and `workspace.spec.ts` in
`pact-compute/frontend/e2e/`. Their sign-in steps were updated for the new console, but neither has passed on this branch.
`scripts/e2e.py` leaves them out; `scripts/browser_validation.py` runs them. Read that script first:
- it needs `.gpu-venv` and the MobileNet weights under `.local/validation/browser`;
- it needs port 8766 free, which your shared server also uses;
- it writes to `reports/final-validation/`, which holds old evidence. Do not commit changes there.

## 4. What is done (batch 3)

| Task | Result | Still open |
|---|---|---|
| 1. Setup and baseline | Done | |
| 3. H3 Docker Compose | Done: API and PostgreSQL 16, backup and recovery tested | MinIO and the artifact-to-bucket check skipped: its official images are gone |
| 4. H6 live monitoring | Done with **simulated** GPUs: Prometheus and Grafana | A real GPU on the dashboard |
| 5. U4 cluster builder | Done on the dev cluster with **simulated** nodes (`#/control/builder`) | |
| 6. U6 browser tests, accessibility, help | Done: 22 browser tests | The two GPU browser tests above |

Evidence and design decisions: the 16 December lines in [HANDOFF.md](HANDOFF.md) section 6. Lines marked
`DECISION (needs review)` still need a team review.

## 5. What is left, in this order

**First, your own tasks.** The steps are in section 11; the full specification is in [HANDOFF_TEAMMATE_A.md](HANDOFF_TEAMMATE_A.md).

| Step | Work | Watch out for |
|---|---|---|
| 1 | Tailscale Serve and invites (§2.4) | Never use `tailscale funnel`. Send invites and tokens privately |
| 2 | R1: embeddings or resnet50-train, and the reclaim test (§2.5) | An earlier ResNet run hit a non-finite loss |
| 3 | R3: two-GPU check (§5.4). This is also Task 10 | Needs a second NVIDIA GPU online. If nobody is available, record it as blocked and go on |
| 4 | R2: measurements (§6) | gemm-burn measured about 0.3 TFLOPS, the passport 1.55. Find out why before using the numbers |
| 5 | G1, G2 and G3 manual checks (§3, §4, §7) | CUDA MPS works only on native Linux |

**Then the rest of batch 3.** Instructions are in [HANDOFF_TEAMMATE_B.md](HANDOFF_TEAMMATE_B.md). None of these is started.

| Task | Instructions | Known risks |
|---|---|---|
| 7. H7 Helm chart | §7 | Exactly one controller replica. Secrets only by reference. Test with a PostgreSQL in the cluster, never Neon |
| 8. S1 trace replay into KWOK through KAI | §8 | Needs a lot of memory: start at 100 nodes, and record the limit if the PC struggles. Bugs 1, 2 and 3 below can distort the results |
| 9. S2 twin against real KAI | §9 | Needs the S1 results. Same node sample, jobs and seed for both. All results are simulated |

Tasks 7 to 9 use the dev cluster: `.\deploy\k8s\dev-cluster.ps1` from `pact-compute/`
([guide](pact-compute/deploy/k8s/README.md)). The first start downloads about 1 GB. `-Delete` removes the cluster, and you
would download it all again. Docker downloads sometimes stop with "EOF"; run the command again. The tests need `kubectl`
off PATH, so use separate terminals for the cluster and the tests.

**Blocked on Sashank's PC, because they need an NVIDIA GPU:**

| Task | Instructions | Status |
|---|---|---|
| 2. Link Teammate B's GPU | `HANDOFF_TEAMMATE_B.md` §2.1 to 2.3 | Not done. Your GTX 1650 is already linked to a local server (R1, partly done) |
| 10. Two-node L6 check | `HANDOFF_TEAMMATE_B.md` §2.4 | Not done. Same check as your R3; needs two NVIDIA GPUs on one server |

## 6. Open bugs and decisions, most serious first

1. **TEAM DECISION: jobs keep being charged after their Kubernetes cluster is recreated.** Seen live: the jobs stay
   "running" in PACT with nothing on the cluster, and are charged until they finish. Jobs that had not started would wait until
   someone cancels them. Options: requeue, stop and refund, or only alert. Until this is decided, do not recreate a
   cluster while jobs are running.
2. A job without a pool, in a project without a default pool, can be placed by the built-in scheduler on a GPU of a
   Kubernetes pool, and KAI does not know about it. Found in the code, not reproduced.
3. Draining or retiring a simulated node is not passed on to Kubernetes, so KAI can still place work there. Found in the
   code, not reproduced.
4. You cannot change your own password or turn on MFA in the console or the CLI. Only the API can:
   `POST /api/v2/me/password`, `/me/mfa/begin` and `/me/mfa/confirm`. This affects your Tailscale step, which asks for MFA.
5. A changed `PACT_SIGNING_SECRET` is ignored after the first start, so changing the variable does not rotate the secret.
6. XID errors never reach the metrics, so that Grafana panel stays empty for real GPUs too (your agent area).
7. After a job ends, the metrics and the fleet map keep its GPU's last busy values, so utilisation and power read too high.
8. With `kubectl` on PATH and no cluster, `kubectl` hangs: `GET /api/v2/k8s/status` fails and 5 tests time out.
9. Smaller: every GPU tile has the amber "degraded" border; Resume is shown for jobs that cannot be resumed; projects and
   departments can only be created through the API; `tests/test_authorization_matrix.py` only works when it is the first
   test file to import the app.

Bugs 2 to 9 are reported, not fixed. Other decisions for the team: a replacement for MinIO, and when to open the pull request.

## 7. First prompt for Claude Code

Open Claude Code in the repository root and paste:

```text
I am Nithesh, Teammate A on PACT-Compute. Read TEAMMATE_A_FINISH.md completely, then CLAUDE.md. Sections 1 to 8 of
TEAMMATE_A_FINISH.md override older instructions.
Check my setup without changing any tracked file: the branch is sasha/batch-3-deploy-ui-sim, git status is clean and the
branch is up to date with origin, and the tools in section 2 are installed. Run the tests as section 3 describes and
compare the results with its table. Never read or use .env or the Neon database, and never print secrets.
Then tell me what works, what is missing and what only I can do, and give me a plan for the first open step in section 5.
Change nothing until I approve the plan. Do not push, merge or open a pull request unless I tell you to.
```

## 8. After each task

Run all the tests in section 3; the passed counts must not go down. Update the task board (section 4) and the progress log
(section 6) in `HANDOFF.md`, then commit.

---

## 9. Background: the owner's review of batch 2 (15 December 2026)

The review fixes below are already in this branch.

- L6 disputes: waiving one now refunds the researcher and reverses the payouts (before, it refunded nothing).
  It is also kept apart from the "unverified time" dispute.
- The third-node tie-break: if the third node agrees with you, the dispute closes and the flag moves to the
  re-run node. It also works now for jobs with no pool.
- A CRITICAL XID or ECC result from your agent now drains the GPU at once.
- `health.py` reformatted, and the agent README sections reorganised.
- A flaky test of yours (`test_agent_sync_process_evidence_controls_interval_status`) now starts on a 10 s
  boundary; it failed about 30 % of runs.

From the owner, privately (never in git or the group chat): the email addresses for the Tailscale invites. Make the owner a
second admin on the tailnet. For the two-GPU check the owner joins your shared server with the RTX 4050: agree a time window,
and send the server address, their account and their join token privately.

## 10. Files to read for your own tasks

Paths under `pact-compute/` unless they start at the repository root.

**First, the instructions (repository root):**
- `TEAMMATE_A_FINISH.md` (this file).
- `HANDOFF_TEAMMATE_A.md` §2.4 (tailnet), §2.5 (R1 runs), §5.4 (two-GPU check), §6 (R2), §7 (G3), §8 (checklist),
  §9 (hand-over).
- `CLAUDE.md`.
- `HANDOFF.md` §4 rows R1–R3 and G1–G3, and the owner's 2026-12-15 line in §6.
- `reports/batch-2/PROGRESS.md`.

**What the owner changed in your code (read before you build on it):**
- `backend/pact/platform/metering.py`: `L6_DISPUTE`, `_refund_l6`, `resolve_dispute`, and the dispute lookup in
  `settle_incremental`.
- `backend/pact/platform/reexecution.py`: `_dispute`, `_open_dispute`, the third-node branch of `completed` and
  the pool filter.
- `backend/pact/platform/monitoring.py`: `GPU_FAULT` and `passive` (drain on a CRITICAL `gpu<i>_xid` or
  `gpu<i>_ecc` result).
- `backend/pact/platform/agent/health.py`: reformatted only, same behaviour.
- `tests/test_platform_reexecution.py` and `tests/test_platform_gpu_health.py`: the new tests.
- `deploy/agent/README.md`: the new "Verification and health on real GPUs" section. Keep it current.

**For the remaining tasks:**

| Task | Files |
|---|---|
| R1: resnet NaN, reclaim/resume | `backend/pact/platform/workloads/resnet_train.py`, `workloads/embeddings.py`, `workloads/sdk.py` (checkpoint/resume), `agent/__main__.py` (`cmd_reclaim`), `agent/executor.py` |
| R2: measurements, low gemm-burn TFLOPS | `scripts/measure_templates.py`, `workloads/gemm_burn.py`, `agent/gpu.py` (`benchmark`), `backend/pact/campus/data/gpu_catalog.json` (the `gtx-1650` row), `verification.py` (`CENTROIDS`, `fit_centroids`, `fingerprint`) |
| R3: two-GPU check, tolerances | `verification.py` (`compare_results`), `reexecution.py`, `settings.py` (`reexecution_base_rate`) |
| G1: "shared" check | `agent/executor.py` (`annotate_processes`), `verification.py` (`process_check`) |
| G2: PCIe under load | `agent/health.py` |
| G3: scheduled fraction job | `agent/gpu.py` (`fraction_capabilities`), `inventory.py` (`update_inventory`), `workloads/sdk.py` (`try_allocation`), `frontend/src/machines.tsx` |
| Console wording | `frontend/src/platform.tsx` (Verification panel), `frontend/src/help/content.ts` |

## 11. Your own tasks in detail

Written so that you can also give a step to your coding agent ("my GPU" is yours). Section numbers here refer to
`HANDOFF_TEAMMATE_A.md` unless another file is named.

1. TS: the team tailnet and the interim shared server (HANDOFF_TEAMMATE_A.md section 2.4).
   - Finish turning on Tailscale Serve (HTTPS certificates and MagicDNS in the admin console).
   - Publish the shared API (loopback port 8766, separate state dir, PACT_URL = the https://<my-pc>.<tailnet>.ts.net address, PACT_SECURE_COOKIE=1) with `tailscale serve --bg 8766`.
   - Invite the owner and Teammate B, and make the owner a second admin.
   - Enrol MFA for admin. Create accounts and single-use join tokens, sent privately.
   - Acceptance: the owner, on a different network, signs in with MFA, and their RTX 4050 agent shows Ready next to my GPU. Record both GPUs, the RTT from `pact nodes show` and the date.
   - The tailnet admin-console clicks are mine: give me the exact steps and checks.
2. R1 acceptance on my GPU (local server first, then the shared server):
   - embeddings or resnet50-train (pick what fits in 4 GB): progress, metering lines and credits appear.
   - Reclaim test: `pact-agent reclaim on` makes the job checkpoint and wait; `reclaim off` resumes it from the checkpoint.
   - The earlier ResNet run hit a non-finite loss. Find out whether it is a real training problem (learning rate or fp16 on the GTX 1650) and fix it in the template with a test, or record why it happens.
3. R3 real check (section 5.4): with the owner's RTX 4050 on the shared server, set `verification reexecution_base_rate=1.0`, run gemm-burn, and confirm the re-execution ran on the OTHER node and came back equivalent. Record the measured max relative difference, and confirm or change the provisional tolerances (rel 1e-3, abs 1e-4) from that evidence. Set the rate back to 0.05.
4. R2 (section 6): run scripts/measure_templates.py for every template that fits 4 GB (3 runs each, seed 42) and record skipped ones with the reason. Also:
   - Find out why gemm-burn measured about 0.27-0.30 TFLOPS when the passport measured 1.55 FP32 TFLOPS (fp16 path, the per-window .item() sync, small size?). Fix the template or explain it.
   - Update the gtx-1650 catalogue entry only where measured (with a measured_on note).
   - Fit centroids with verification.fit_centroids. Replace the constants only if they classify held-out honest windows better and still separate the kinds, with a test that proves it.
   - Commit reports/real-gpu/gtx-1650-<date>.json.
5. G1, G2 and G3 manual checks:
   - G1: run a second GPU program during a gemm-burn job and check the process check shows "shared".
   - G2: record the PCIe width under load.
   - G3: one fraction-0.5 job placed through the scheduler: it stays within its memory share, and the Machines page shows "Fractions: memory-limit + time-slicing". MPS is native Linux only; say so.

**Rules for these steps**

- Tailscale: never run `tailscale funnel`. The server listens on 127.0.0.1 only and is published inside the tailnet with `tailscale serve`.
- Real GPU: when a step needs my GPU, give me the exact commands, wait for my output, and use only what I report. Never present simulated or guessed numbers as measured. Simulated stays labelled simulated.
- Windows: edit files with your edit tools or Python, never PowerShell Get-Content/Set-Content (they corrupt UTF-8).
- Every behaviour change gets a test; a bug fix gets a failing test first. Every new /api/v2 route goes in tests/v2_policy.py. Any model change needs Alembic migration 0010 (upgrade, downgrade and upgrade again on scratch SQLite, and `alembic check` clean).
- After each task:
  - Run the full backend suite and `cd frontend; npm.cmd run build; npm.cmd test`. The passed count must never go down.
  - Restore reports/final-validation/contention-postgres.json if a test changed it.
  - Tick HANDOFF.md section 4 only with real acceptance evidence, and add a dated section 6 line.
  - Log each judgement call as "DECISION (needs review):" with the alternative and why.
  - Then commit.
- If blocked by something only a person can do (the owner joining, Serve activation, a design choice), stop and tell me exactly what is needed. Never work around it with fake data.
