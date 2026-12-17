# Teammate A (Nithesh): start here

> **17 December 2026: read [TEAMMATE_A_HANDOFF.md](TEAMMATE_A_HANDOFF.md) first.** Everything below is merged into `main`; where this file says to switch to `sasha/batch-3-round-2` or never to push to `main`, that handoff file wins.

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

# State of batch 3 after Task 8 (17 December 2026)

Facts about the branch `sasha/batch-3-round-2`: what is done, what is not, and what to be careful with. Sashank stopped after Task 8.
The branch contains `main`, all of `sasha/batch-3-deploy-ui-sim`, and commit `4309c3d` of `nithesh/batch-3-continuation-handoff`.
Details and design decisions: [HANDOFF.md](HANDOFF.md), section 4 (task board) and section 6 (progress log).

**Ground rules:** never push to `main`, and open no pull request until the team agrees. This replaces the older "open one pull request"
texts in `HANDOFF_TEAMMATE_A.md` and `HANDOFF_TEAMMATE_B.md`. Never use `.env` or the Neon database. Never commit `deploy/compose.env`,
kubeconfigs, tokens, passwords or database files.

## 1. Get the branch and set up

Needed: Git, Python 3.12, Node 22 or newer, Microsoft Edge, and Docker Desktop for Compose and the Kubernetes test cluster. A short path
outside OneDrive avoids lost and locked files. PowerShell:

```powershell
git clone https://github.com/afkscoped/Pact-Compute.git C:\pf      # or use an existing clone with no uncommitted work
cd C:\pf
git fetch origin
git switch sasha/batch-3-round-2
git pull --ff-only
cd pact-compute
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock.txt
cd frontend; npm.cmd ci; npm.cmd run build; cd ..\..
```

No `.env` file is needed. Docker Compose uses its own local PostgreSQL and **your own** `deploy/compose.env`, never somebody else's:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\new-compose-env.ps1     # creates random secrets, never overwrites a file
docker compose up -d --build
docker compose ps
```

Without that file you cannot get back into the database in your Docker volumes, so keep a private copy.
Guides: [Compose](deploy/COMPOSE.md), [Helm](deploy/HELM.md), [Kubernetes test cluster](pact-compute/deploy/k8s/README.md).

## 2. Done: Tasks 1 and 3 to 8

| Task | Commits | Simulated, or not tested |
|---|---|---|
| 1. Setup and baseline | none | |
| 3. H3 Docker Compose | `0c6c1eb`, `a47c1a9` | No MinIO, and no artifact-to-bucket check (section 6) |
| 4. H6 live monitoring | `bd6ae71`, `182fd0c` | SIMULATED GPUs. A real GPU on the dashboard is not tested |
| 5. U4 cluster builder | `d6b7ade`, `31d6598`, `474b6ae`, `cd44d17`, `fe6b2cc` | SIMULATED nodes, real KAI scheduler |
| 6. U6 browser tests, accessibility, help | `1f0680c`, `0272394`, `6787aab`, `ae27b72`, `9ff002a`, `073ec9e` | Two real-GPU browser tests NOT RUN (section 4) |
| 7. H7 Helm chart | `85691ac`, `774d083`, `9ff53f6`, `7300e1c` | SIMULATED GPUs, tried on the test cluster. One pod (section 6) |
| 8. S1 trace replay | `da66332`, `c36882e` (two Kubernetes bugs), `5cd9d71`, `4865ca8`, `5fe1176`, `0c9eef0`, `8af0e01` | SIMULATED nodes and GPUs, real KAI scheduler. 20 nodes twice, 100 nodes once, seed 1 only |

S1 results, limits and credits: [reports/s1/README.md](reports/s1/README.md).

Last test results (17 December 2026, Sashank's PC, no NVIDIA GPU), with the code and tests of `0c9eef0`:

| Suite | Result |
|---|---|
| Backend | 789 passed, 21 skipped, 0 failed |
| Frontend | build clean, 65 passed |
| Browser | 22 passed |

Ten of the skips are Helm chart tests. With Docker on PATH, that file had 13 passed on 16 December. The others need PostgreSQL, PyTorch or a
GTX 1650.

## 3. Not done: Task 9 (S2, the digital twin against real KAI)

Not started. Requirements: [HANDOFF_TEAMMATE_B.md](HANDOFF_TEAMMATE_B.md), section 9. In short: the same nodes, jobs and seed in the twin and
in S1; GPU allocation, waiting time (p50, p95, p99), evictions, finished jobs and fragmentation; seeds 1 to 3 at least; a report
`reports/s2/<date>.md` that explains the differences; and a test that needs no cluster.

* **S1 files it needs:** `reports/s1/2026-12-17-20n-s1-a.json`, `2026-12-17-20n-s1-b.json` and `2026-12-17-100n-s1.json`. Each holds the
  settings, nodes, jobs with their times, and one sample per minute.
* **Matching twin settings:** trace `openb`, 1 hour, seed 1, `synthetic_load` 0.85, `quota_fraction` 0.8; 20 nodes with 8 tenants, 100 nodes
  with 16 tenants.
* **Seeds 2 and 3 do not exist yet for S1.** One 20-node run takes about 20 minutes with `pact-compute/scripts/replay_openb_k8s.py`.
* **Three PACT bugs that can distort the comparison** (section 5, numbers 2, 3 and 4): ended jobs that stay on the cluster, jobs that fail
  because of an eviction, and evictions that PACT does not notice. The S1 files count evictions from the cluster itself, not from PACT.
* **Known differences that are not bugs in the comparison:** KAI also evicts jobs to pack GPUs better, which the twin does not; evicted
  simulated jobs start from zero in PACT, but resume in the twin; PACT's own delays, which are large at 100 nodes.

## 4. Not done: needs an NVIDIA GPU

Full texts: [HANDOFF_TEAMMATE_A.md](HANDOFF_TEAMMATE_A.md) and [HANDOFF_TEAMMATE_B.md](HANDOFF_TEAMMATE_B.md), section 2.

| Item | State |
|---|---|
| Task 2, link Teammate B's GPU | Not done: that PC has no NVIDIA GPU |
| Task 10, two-node L6 check (same as the open part of R3) | Not done: needs two NVIDIA GPUs on one server |
| R1 | Partly: a GTX 1650 joined a local server and gemm-burn was verified. Open: resnet50-train or embeddings, reclaim and resume, the shared server |
| R2 | Partly: three gemm-burn runs. Open: the other templates, the catalogue and the centroids. gemm-burn measured about 0.3 TFLOPS, the passport 1.55; not explained |
| R3 | Code and tests done. Open: the real two-GPU check |
| G1, G2, G3 | Code and automated tests done. Open: the full checks on real hardware |
| Two browser tests, `exchange.spec.ts` and `workspace.spec.ts` in `pact-compute/frontend/e2e/` | **NOT RUN** on this branch |

Reported by Nithesh on 16 December 2026, not checked by Sashank:

* The GTX 1650 reached **87 °C**. The agent reported THERMAL CRITICAL, with slowdown in 31 of 60 samples. Long GPU runs were put on hold until
  its cooling is checked. Speed measured while it slows down is not a valid result.
* ResNet produced a non-finite loss on the GTX 1650. The cause is not known. The branch has a test for it
  (`pact-compute/tests/test_gtx_resnet.py`), but no fix. It is skipped without that GPU.
* The ResNet and GEMM investigation scripts and their logs (`resnet_probe.py`, `gemm_compare.py`) are **not in the repository**. They were
  only on Nithesh's PC, in the ignored `.local` folder.

On a CPU (CPU-ONLY, float32) the loss of ResNet is finite. That proves nothing about the GTX 1650.

## 5. Open bugs, most serious first

1. **Cancelling a job that waits in KAI does not remove it from the cluster.** PACT shows "cancelled", but KAI can still start it later.
2. **Some ended jobs stay on the cluster and can keep getting GPUs:** jobs that PACT marks failed, and jobs that end in the moment of an eviction.
3. If KAI evicts a pod before it has a node, PACT can mark the whole job failed. This explains every failed job in the S1 runs.
4. PACT notices only about half of KAI's evictions.
5. **The L6 check of `embeddings` is weak.** It effectively ignores 64 of the 72 compared numbers: they are about 1e-8, far below the absolute
   tolerance of 1e-4, so zeros would pass too. Only the 8 cosine values are really compared. gemm-burn was not checked for this.
6. A simulated job evicted by KAI starts again from zero, although the message says that it resumes from its checkpoint.
7. At 100 simulated nodes one controller cycle takes up to about half a minute, and the API then answers some requests with an error (500).
8. Your own password and MFA can only be changed through the API (`POST /api/v2/me/password`, `/me/mfa/begin`, `/me/mfa/confirm`).
9. A changed `PACT_SIGNING_SECRET` is ignored after the first start.
10. XID errors never reach the metrics, so that Grafana panel stays empty for real GPUs too.
11. After a job ends, the metrics and the fleet map keep the GPU's last busy values.
12. With `kubectl` on PATH and no cluster, `kubectl` hangs and 5 tests time out (section 8).
13. Smaller: every GPU tile has the amber "degraded" border; Resume is shown for jobs that cannot be resumed; projects and departments can only
    be created through the API; `tests/test_authorization_matrix.py` only works when it is the first test file to import the app.

The ResNet problem of section 4 is open too. Fixed since the last version of this file: jobs without a pool that took GPUs of a Kubernetes pool
(`da66332`), and draining or retiring a simulated node, which Kubernetes did not learn about (`c36882e`).

## 6. Open team decisions

* **Jobs on a Kubernetes cluster that is recreated.** Seen live: they stay "running" in PACT, with nothing on the cluster, and **keep being
  charged** until they finish. Options: requeue, stop and refund, or only alert.
* **Helm uses one pod** instead of separate API and controller Deployments. Reason: [deploy/HELM.md](deploy/HELM.md) and HANDOFF.md section 6.
  The owner's review is still open.
* **A replacement for MinIO.** Its official images are no longer available, so object storage was left out of Compose.
* Other lines marked `DECISION (needs review)` in HANDOFF.md section 6, such as retired nodes being only blocked on the cluster, not deleted.
* When to open the pull request.

## 7. Demo notes

* **Last known good demo version: `7300e1c`.** Later commits add the two Kubernetes fixes and S1. All suites in section 2 passed with them,
  but the full demo was not clicked through again.
* **Checked, and safe to show:** sign-in for each role, simulated jobs that run and finish, the cluster builder, Grafana with simulated GPUs,
  and the S1 report with its charts. Say every time that the GPUs are simulated and that the KAI scheduler is real.
* **Avoid:**
  * cancelling a job that is waiting in KAI (bug 1);
  * recreating the test cluster while jobs run, or `dev-cluster.ps1 -Delete` (about 1 GB to download again);
  * a live 100-node replay: it takes over an hour and nearly filled 16 GB of RAM;
  * the XID and "Memory copy utilisation" panels, which are empty with simulated GPUs;
  * long jobs on the GTX 1650 (section 4);
  * comparing the 20-node and 100-node results as a trend: they used different speeds and project counts.

## 8. Run every test suite

From `pact-compute/`, in PowerShell. Create the folder `C:\Users\<you>\pact-test` first.

```powershell
# Docker Desktop puts kubectl on PATH. Without a cluster it hangs and 5 tests time out. This changes only this terminal.
$env:Path = ($env:Path -split ';' | Where-Object { $_ -notlike '*Docker\resources*' }) -join ';'
Get-Command kubectl -ErrorAction SilentlyContinue        # must print nothing

$env:PYTHONPATH='backend'; $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact-test/pact_test.db'
.\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<you>/pact-test/pt      # backend
cd frontend; npm.cmd run build; npm.cmd test; cd ..                                 # frontend
.\.venv\Scripts\python.exe scripts\e2e.py                                           # browser, about 3 minutes
```

* **Helm chart:** in a separate terminal with Docker on PATH and the same three `$env:PACT_…`/`PYTHON…`/`PYTEST…` variables:
  `.\.venv\Scripts\python.exe -m pytest -q tests/test_helm_chart.py`.
* **PostgreSQL** (`tests/postgres`, not run in this round): see "Local PostgreSQL" in [CLAUDE.md](CLAUDE.md). Only with a throwaway database.
* **Real GPU** (the two NOT RUN browser tests): `scripts/browser_validation.py`. It needs an NVIDIA GPU, `.gpu-venv`, the MobileNet weights in
  `.local/validation/browser` and the free port 8766. It writes into `reports/final-validation/`, which holds old evidence.
* A `PermissionError` printed after the pytest summary is harmless.

## 9. SUSTAIN-X 2026, SDG 9 (17 and 18 December 2026)

* **The presentation document for Evaluations 1 to 3 has not been made yet.**
* Evaluation 1: 17 December, 4:00 PM (20 marks). Evaluations 2 and 3: 18 December, 9:30 AM (40 marks) and 1:30 PM (60 marks).
* What the judging needs from this repository: saved proof (reports, test results, screenshots), simulated results labelled as simulated, limits
  stated openly, and credit for datasets and tools. Credits for S1: [reports/s1/README.md](reports/s1/README.md).
