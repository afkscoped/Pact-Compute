# Teammate B (Sashank): run the demo on your own PC (simulation only)

This runs the whole PACT-Compute demo on your PC with **simulated GPUs** and the **Alibaba datasets in the repository**.
You need no NVIDIA GPU, no Tailscale, no `.env`, no cloud database and no internet after the first install. Nothing
here connects to the owner's or Teammate A's machines. Allow 20 minutes for the first start.

## 1. What you need

* Windows 10/11, Git, **Python 3.12** (`py -3.12 --version` must work) and **Node.js 24** with npm.
* About 3 GB free disk. A clone at a SHORT path outside OneDrive (for example `C:\pf`); deep or OneDrive paths lose or
  lock files.

## 2. Get the code (`main`)

```powershell
git clone https://github.com/afkscoped/Pact-Compute.git C:\pf      # or, in an existing clone:
cd C:\pf
git switch main
git pull --ff-only
git status                                                          # must say "nothing to commit"
```

The datasets come with the clone (`PACT-Compute-data-preflight/`, checked by SHA-256 on import). Do not open and re-save
those files; a changed line ending breaks the check.

## 3. Start the demo (no GPU)

Double-click nothing yet; in PowerShell:

```powershell
cd C:\pf
.\run-demo.cmd -NoGpu
```

The first start creates `pact-compute\.venv-demo`, installs the Python and Node packages, builds the console, creates a
local database, imports the Alibaba GPU sample (7064 GPU pods, 1344 carbon intervals), seeds the exchange and the GPU
platform (a Computer Science department, Vision lab and NLP lab, 12 simulated GPUs: 8 x A100 and 4 x H100) and opens
http://127.0.0.1:8767. Later starts take about a minute.

* Accounts and passwords: double-click `demo-accounts.cmd` (passwords are generated on your PC, never in git; don't
  show that window on a projector).
* Stop: `.\run-demo.cmd -Stop` (accounts and results are kept). Broken install: `.\run-demo.cmd -NoGpu -Refresh`.
* `-NoGpu` means the classic exchange's GPU runner is off, so a *booked* exchange job will not execute. Everything on
  the GPU platform (simulated GPUs) and every research lab works fully.

## 4. Logins

At sign-in pick the **Workspace** first, then the username and password from `demo-accounts.cmd`.

| Username | Workspace | Use for |
|---|---|---|
| `admin` | Operations and research | Control room, fleet, rules, integrity, digital twin, all research labs |
| `priya` | Consumer (student) | Requesting simulated GPUs in the Vision lab project, contract agreements |
| `asha`, `meera` / `ravi` | Operations and research | Researchers in Vision lab / NLP lab with running work |
| `demo-producer` | Producer (GPU owner) | The exchange's GPU owner (its GPU is real, so without `-NoGpu` only) |
| `demo-consumer`, `demo-consumer-2` | Consumer (student) | The classic exchange: quotes and the "two bidders, one slot" race |

Every page has a **How to use this page** box and a **Plain English** switch at the top: that is the explainability
layer; mention it on the first page you show.

## 5. The demo, step by step (about 20 minutes)

### 5.1 The fleet and the scheduler (admin)
* **Control room** (`#/control`): the live fleet map of 12 simulated GPUs, queues per project, live events.
  Say clearly: *these GPUs are simulated; the scheduling, metering, verification and policy logic is the real code.*
* **Whole fleet** (`#/platform/fleet`): nodes `dgx-a` (8 x A100) and `dgx-b` (4 x H100), pool `twin`, trust scores.
* **Workloads** (`#/platform/workloads`): the seeded jobs; open one to see placement, metering in 10-second intervals
  and the verification layers.

### 5.2 A student requests a GPU (priya)
**Request a GPU** (`#/compute/request`): template `gemm-burn` (or `bert-finetune`), project `vision-lab`,
pool `twin`, size `1 whole GPU` (or `fraction-0.5` to show GPU sharing), time `0.5` hours. The wizard shows the price
and the expected wait before you submit. Submit, then watch it on **Workloads** and the Control room.

### 5.3 A contract-grounded agreement (admin publishes, priya proposes, admin accepts)
Without a real GPU there is no producer offer, so the admin publishes one on the simulated pool:
1. As `admin`, **Contract agreements** (`#/platform/agreements`) → publish an offer: pool `twin`, profile `whole`,
   GPUs `1`, rate `1.2`, hours `1440`, terms `Simulated A100 time for student projects`.
2. As `priya`, same page: choose that offer, project `vision-lab`, hours `4`, paste and **Compile**:
   ```
   Jobs must use 1 GPU. Jobs require at least 4 GiB VRAM. Maximum rate is 3 credits per GPU-hour. Total charge must not exceed 5 compute credits. All workloads must finish within 2 hours. Please be nice with the GPU.
   ```
   *Expected:* 5 clauses, each highlighted against its sentence, and 1 sentence rejected ("Please be nice with the
   GPU.") with the reason. Remove it, compile again, **Propose**.
3. As `admin`, **Accept**: the protocol trace shows *Drafted → Compiled → Accepted* and a grant is created. A job over
   2 hours under this agreement is refused, quoting the sentence it came from.

### 5.4 The research side on the Alibaba data (admin, sidebar **Lab**)
* **Digital twin** (`#/platform/twin`): trace `openb` (Alibaba's GPU cluster trace), hours `6`, **Run**.
  *Expected:* about 248 GPUs, about 90 % allocated, fairness (Jain) about 1.0.
* **Research** (`#/research`): new run on the imported Alibaba dataset, jobs `45`, seeds `1`, other values default.
  Finishes in under a minute; compares scheduling strategies on on-time rate, carbon, profit and fairness.
* **Policy studio** (`#/campus/policies`), paste and **Compile**:
  ```
  No owner may charge more than 1.6 credits per GPU-hour during deadline weeks. Owners may change their price at most once every 4 hours. Please use the GPUs responsibly.
  ```
  *Expected:* 2 clauses with their LTLf formula and monitor automaton; the third sentence goes to a reviewer.
* **Simulation lab** (`#/campus/simulate`): weeks `3`, seed `1`, rule *price cap 1.6 during deadline weeks*.
  *Expected* price index (0 = competitive, 1 = monopoly), deadline weeks in brackets:

  | Bots | Enforce | Demand | Price index | Rule breaks / blocked |
  |---|---|---|---|---|
  | competitive vs competitive | off | synthetic | 0.0 (0.0) | 0 / 0 |
  | punisher vs punisher | off | synthetic | 1.0 (1.0) | 0 / 0 |
  | Q-learning vs Q-learning | off | synthetic | 0.08 (0.98) | 2 / 0 |
  | Q-learning vs Q-learning | **on** | synthetic | −0.10 (0.43) | 0 / 102 blocked |
  | Q-learning vs Q-learning | off | **trace** (real Alibaba demand) | 0.20 (0.96) | 2 / 0 |

  Story: learning pricing bots drift to the monopoly price in deadline weeks; the rule shield blocks the violations.
* **Audit lab** (`#/campus/audit`): rules *price cap 1.6 in deadline weeks* and *one price change per 4 h*.
  *Expected:* punisher → 5-state automaton, punishment score 1.0, breaks the 4-hour rule with a counterexample;
  competitive → score 0, breaks nothing; scarcity → breaks both; Q-learning → 8 states, score 0.17.
* **Study results** (`#/campus/results`): the five research questions. If it says there are no results yet, run once
  (about 10 minutes, offline, no API key needed), then reload the page:
  ```powershell
  cd C:\pf\pact-compute
  $env:PYTHONPATH='backend'; $env:PACT_CAMPUS_OFFLINE='1'
  .\.venv-demo\Scripts\python.exe -m pact.campus.run_study --offline --only market
  .\.venv-demo\Scripts\python.exe -m pact.campus.run_study --offline --only robustness
  ```
  Headline: the automaton punishment-motif detector has F1 0.91 with 0 false positives (impulse response 0.90;
  a mark-up threshold 0.63 with 71 % false positives). The RQ1 part needs the cached LLM replies and may stay empty.
* **Explainable AI** (`#/explain`) and **Learn** (`#/learn`): plain-language explanations of every decision.

### 5.5 Integrity and audit (admin)
* **Integrity** (`#/platform/integrity`): collusion and price-signalling findings with evidence.
* CLI, optional, in PowerShell:
  ```powershell
  cd C:\pf\pact-compute
  $env:PYTHONPATH='backend'
  .\.venv-demo\Scripts\python.exe -m pact.platform.cli login --server http://127.0.0.1:8767 -u admin --admin
  .\.venv-demo\Scripts\python.exe -m pact.platform.cli fleet
  .\.venv-demo\Scripts\python.exe -m pact.platform.cli twin run --set trace=openb hours=6 --wait
  .\.venv-demo\Scripts\python.exe -m pact.platform.cli audit --verify
  ```

## 6. What to say about the data

* **Alibaba openb trace** (GPU cluster jobs): drives the digital twin and the "trace" demand in the Simulation lab.
* **Alibaba GPU sample in `PACT-Compute-data-preflight/`** (7064 GPU pods, 1344 carbon intervals): the Research lab's
  replays. Imported with SHA-256 checks.
* Everything on your PC is simulated GPU hardware; the owner's laptop adds a real RTX 4050 and Teammate A's GTX 1650.
  Always label simulated results as simulated.

## 7. If something goes wrong

| You see | Do this |
|---|---|
| "Install Python 3.12" | Install it, or set `$env:PACT_SETUP_PYTHON` to its `python.exe`, then start again |
| "Install Node.js 24" | Install it, reopen PowerShell |
| `pip` or `npm` download errors | Run the same command again (downloads drop); still failing: `.\run-demo.cmd -NoGpu -Refresh` |
| "Cross-site write denied" | Open exactly http://127.0.0.1:8767 (not `localhost`) |
| Student page: "You are not in a project yet" | You signed in as `demo-consumer`; for the GPU platform use `priya` |
| Port 8767 in use | `.\run-demo.cmd -Stop`, or close the other program on that port |
| Anything else | `pact-compute\.local\faculty-demo\api.log`; send the owner the last 30 lines (no passwords) |

## 8. Rules

* Don't commit anything from `pact-compute\.local\` (database, passwords) and never use `.env` or the Neon database.
* Work on a branch of your own from `main`; the owner merges. No force-push.
