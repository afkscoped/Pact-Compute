# Demo cheat sheet: logins and what to type on each tab

The short version of [DEMO_GUIDE.md](DEMO_GUIDE.md) for the evaluation: who to sign in as, which tab to open, and the
exact values to enter. Every value below was checked on the demo on 17 December 2026. Numbers marked *expected* are what
the run gave then; with the same inputs they come out the same.

## Before the evaluators arrive (10 minutes)

1. Laptop on charge, Windows power mode **Best performance**, sleep **Never**, close games and other GPU programs.
2. Start: double-click `run-demo.cmd` (or `run-demo.cmd -NoBrowser`). Wait for *Faculty demo running*. The real GPU
   needs about a minute after that to warm up; it then shows **ready** under Machines → Whole fleet.
   For the real GPU to join, the launcher needs a CUDA PyTorch Python. If `pact-compute\.venv-agent` does not exist,
   set this first in the same PowerShell window:
   ```powershell
   $env:PACT_DEMO_AGENT_PYTHON="C:\Users\raddo\Documents\main el 5th sem\.claude\worktrees\pact-compute-review-redesign-073fb8\pact-compute\.venv-agent\Scripts\python.exe"
   ```
3. Double-click `demo-accounts.cmd`: it shows every username, password and workspace in one table. **Never show that
   window on the projector.** Passwords are generated on this laptop and are not in git.
4. Use one browser profile per person (for example Edge = admin, Chrome = student, Edge second profile = producer). Two
   tabs of the same profile share one login.
5. Open http://127.0.0.1:8767/?start=sign-in. Stop afterwards with `run-demo.cmd -Stop` (accounts and results are kept).

## Logins

At sign-in pick the **Workspace** first, then type the username and password (from `demo-accounts.cmd`).

| Username | Workspace to pick | Who they are in the story | Use them for |
|---|---|---|---|
| `admin` | Operations and research | Runs the platform | Control room, fleet, rules, integrity, digital twin, research labs |
| `demo-producer` | Producer (GPU owner) | Lab that owns the RTX 4050 | My GPUs, publishing GPU offers, accepting agreements |
| `priya` | Consumer (student) | Student in the Vision lab project (797 credits) | Requesting a GPU, proposing a contract agreement |
| `demo-consumer` | Consumer (student) | Student of the Vision Lab buyer group | The classic GPU exchange: quote, book, run, receipt |
| `demo-consumer-2` | Consumer (student) | Student of the Research Studio buyer group | Second bidder for the same slot |
| `asha`, `meera` / `ravi` | Operations and research | Researchers in Vision lab / NLP lab | Projects with credits, grants and running work |
| `demo-reviewer`, `demo-reviewer-2` | Operations and research | Faculty / TA | Approving a student group's agreement (classic exchange) |

Why two kinds of student: the GPU platform shows each person only their own organisation's GPUs, projects and offers.
`demo-consumer` belongs to a separate buyer organisation of the classic exchange, so it books there; `priya` is the
student on the GPU platform (created by the launcher on 17 December 2026).

## Suggested order (about 20 minutes)

### 1. The problem and the fleet (admin, 3 min)
* **Control room** (`#/control`): the live fleet map. Point out *Lab RTX (real GPU)* next to 12 simulated A100/H100
  GPUs (13 GPUs, 1 real). Click a GPU tile for live power, temperature and utilisation.
* **Whole fleet** (`#/platform/fleet`): node list with trust score and GPU passport (measured TFLOPS and bandwidth).
* Every page has a **How to use this page** box and a **Plain English** switch at the top: say this is the
  explainability for every feature.

### 2. Producer: lend a GPU (demo-producer, 2 min)
* **My GPUs** (`#/machines`): the RTX 4050, its trust score, what it earned.
* **Offers and agreements** (`#/platform/agreements`): the open offer *Lab RTX for student projects*, pool `campus`,
  1.2 credits per GPU-hour, 60 days. To show publishing one: pool `campus`, profile `whole`, GPUs `1`,
  rate `1.2`, hours `1440`, terms `Lab RTX for student projects`.

### 3. Student: a contract-grounded agreement (priya, then demo-producer, 4 min)
On **Contract agreements** (`#/platform/agreements`) as `priya`:
* Offer: *Lab RTX for student projects*. Project: `vision-lab`. Hours: `4`.
* Text (paste, then **Compile**):
  ```
  Jobs must use 1 GPU. Jobs require at least 4 GiB VRAM. Maximum rate is 3 credits per GPU-hour. Total charge must not exceed 5 compute credits. All workloads must finish within 2 hours. Please be nice with the GPU.
  ```
  *Expected:* 5 clauses compiled, each highlighted against its sentence, and **1 sentence rejected** ("Please be nice
  with the GPU.") with the reason. Say: nothing is guessed; an unsupported sentence is sent back, never silently dropped.
* Delete the last sentence, compile again (all green), click **Propose**.
* Switch to the `demo-producer` window, same page: the proposal appears; click **Accept**. The protocol trace shows
  *Drafted → Compiled → Accepted* and an active grant on pool `campus` is created.

### 4. Student: run work on the real GPU (priya, 4 min)
**Request a GPU** (`#/compute/request`):
* Template `gemm-burn` (or `bert-finetune` for a real DNN), pool `campus`, size `1 whole GPU`, time `0.25` hours,
  project `vision-lab`. The wizard shows price and expected wait before you submit. Click **Submit**.
* **Workloads** (`#/platform/workloads`): the job runs on *lab-rtx:0*. Open it: verification layers
  (signed receipts, timed challenge, power/clock physics, workload fingerprint, GPU process check) and metering in
  10-second intervals. Only verified intervals are charged.
* For simulated GPUs use pool `twin` instead of `campus` (no agreement needed; Vision lab has its own quota there).
* Do **not** submit a job longer than 2 hours on `campus`: the agreement's clause refuses it, with the sentence it came
  from (a good thing to show once).

### 5. Classic exchange: book, run, receipt (demo-consumer, 3 min)
Sidebar **Lab** → **GPU exchange** (`#/market`):
* Offer *Lab RTX: open now* → **Request quote** → agreement *Verified local GPU policy* → **Get quote**: shows the
  maximum charge and an expiry time; nothing is reserved yet.
* **Confirm reservation**: credits for the maximum are held. Then **Bookings** and **Job queue**: the job runs on the
  real GPU through the native runner; open the booking for the signed receipt.
* Race (optional): `demo-consumer-2` quotes the same offer at the same time; only one confirmation wins.
* The launcher publishes fresh offers (now, tomorrow and the day after, 09:00–17:00) whenever none are open.

### 6. Research labs (admin, 4 min; all in sidebar **Lab**)
* **Policy studio** (`#/campus/policies`), paste and **Compile**:
  ```
  No owner may charge more than 1.6 credits per GPU-hour during deadline weeks. Owners may change their price at most once every 4 hours. Please use the GPUs responsibly.
  ```
  *Expected:* 2 clauses with their LTLf formula and monitor automaton; the third sentence goes to a reviewer.
* **Simulation lab** (`#/campus/simulate`): weeks `3`, seed `1`, rule *price cap 1.6 during deadline weeks*.
  *Expected* price index (0 = competitive price, 1 = monopoly price):

  | Bots | Enforce | Demand | Price index (deadline weeks) | Rule breaks / blocked |
  |---|---|---|---|---|
  | competitive vs competitive | off | synthetic | 0.0 (0.0) | 0 / 0 |
  | punisher vs punisher | off | synthetic | 1.0 (1.0) | 0 / 0 |
  | Q-learning vs Q-learning | off | synthetic | 0.08 (0.98) | 2 / 0 |
  | Q-learning vs Q-learning | **on** | synthetic | −0.10 (0.43) | 0 / 102 blocked |
  | Q-learning vs Q-learning | off | **trace** (real Alibaba demand) | 0.20 (0.96) | 2 / 0 |

  Story: learning bots drift to the monopoly price in deadline weeks; the rule shield blocks the violating actions.
* **Audit lab** (`#/campus/audit`): rules *price cap 1.6 in deadline weeks* and *one price change per 4 h*.
  *Expected:* punisher → 5-state automaton, punishment score 1.0, breaks the 4-hour rule (with a counterexample);
  competitive → 1 state, score 0, breaks nothing; scarcity → breaks both; Q-learning → 8 states, score 0.17.
* **Study results** (`#/campus/results`): the five research questions. Headline: the automaton punishment-motif
  detector has F1 0.91 with 0 false positives, against 0.90 for impulse response and 0.63 (71 % false positives)
  for a mark-up threshold. These were re-run on 17 December 2026 and reproduced exactly.
* **Research** (`#/research`): new run, dataset *the imported Alibaba sample*, jobs `45`, seeds `1`, keep the defaults.
  It finishes in under a minute (compares scheduling strategies on on-time rate, carbon, profit, fairness).
* **Digital twin** (`#/platform/twin`): trace `openb`, hours `6`, **Run**. *Expected* about 248 GPUs, about 90 %
  allocated, fairness (Jain) about 1.0.
* **Explainable AI** (`#/explain`) and **Learn** (`#/learn`): the plain-language explanation of every decision.

### 7. Integrity and audit (admin, 1 min)
* **Integrity** (`#/platform/integrity`): collusion and price-signalling findings, each with evidence.
* CLI (optional, in a PowerShell window). **The command line is for administrators only**: other roles are refused at
  `login` and do everything in the web console (they may still make read-only tokens for dashboards).
  ```powershell
  cd "C:\Users\raddo\Documents\main el 5th sem\pact-compute"
  $env:PYTHONPATH='backend'
  .\.venv\Scripts\python.exe -m pact.platform.cli login --server http://127.0.0.1:8767 -u admin --admin
  .\.venv\Scripts\python.exe -m pact.platform.cli fleet
  .\.venv\Scripts\python.exe -m pact.platform.cli agreements list
  .\.venv\Scripts\python.exe -m pact.platform.cli audit --verify
  ```

## If something goes wrong

| You see | Do this |
|---|---|
| Lab RTX shows *offline* right after start | Wait one minute (CUDA warm-up). Still offline: `run-demo.cmd -Stop`, then start again |
| Student overview says "You are not in a project yet" | You signed in as `demo-consumer`; for the GPU platform use `priya` |
| GPU exchange shows "0 offers" | Restart the demo (fresh offers are published at start) or publish one as `demo-producer` on **Capacity** |
| "Cross-site write denied" | Open exactly http://127.0.0.1:8767 (not `localhost`) |
| A job on `campus` waits with NO_CAPACITY | The real GPU is busy with another job; it starts when that one ends, or use pool `twin` |

## Teammate A's GPU (optional, makes it multi-GPU and multi-location)

Teammate A (Nithesh, GTX 1650) can add his GPU to this demo over Tailscale. His GPU agent connects out to the demo;
nothing is opened to the internet. His browser can watch the console through the Tailscale address but cannot make
changes there (the console accepts changes only from http://127.0.0.1:8767), so you drive the console and he keeps the
agent running. Allow 30–45 minutes the first time, and do it before the evaluation, not during it.

**Teammate A, the night before** (details in [TEAMMATE_A_FINISH.md](TEAMMATE_A_FINISH.md) section 0):
1. Push any unpushed work to a new branch of his own (section 0.1; never `.env`, `.local/`, `*.db`, tokens or
   kubeconfigs). Tell the owner "pushed".
2. Update his clone to the same code as the demo:
   ```powershell
   cd C:\pf
   git switch main
   git pull --ff-only
   cd pact-compute
   .\scripts\pact-agent.ps1 doctor     # must show the GTX 1650 and "CUDA available: True"
   ```
   His existing `pact-compute\.venv-agent` (CUDA PyTorch) is reused; nothing to reinstall.
3. Tailscale (section 0.3): he is the admin of the team tailnet. In https://login.tailscale.com/admin turn on
   **MagicDNS** and **HTTPS Certificates**, invite the owner's email (privately, never in git), and keep **Funnel off**.

**Owner, on this laptop:**
1. Accept Teammate A's Tailscale invitation and switch this laptop to that tailnet (Tailscale tray icon → the team
   account). Check: `tailscale status` lists both machines.
2. Start the demo as usual, then publish it on the tailnet only:
   ```powershell
   tailscale serve --bg 8767
   tailscale serve status        # shows the address, https://<this-laptop>.<tailnet>.ts.net
   ```
   The launcher reads this laptop's tailnet address at start and lets browsers on it make changes too. If Tailscale was
   not connected when the demo started, restart the demo, or set `$env:PACT_EXTRA_ORIGINS='https://<this-laptop>.<tailnet>.ts.net'` first.
3. Create his join token: sign in as `admin` → **Machines → Whole fleet** → *Enroll a real GPU*: node name
   `nithesh-gtx1650`, pool `campus`, owner `demo-producer` → **Create enrollment token**. Send him the token and the
   https address privately (a direct message, never a group chat or git). The token works once.
4. After the demo: `tailscale serve reset` (stops publishing), then `run-demo.cmd -Stop`.

**Teammate A, on the day:**
1. PC plugged in, power mode **Best performance**, sleep **Never**, Tailscale connected, no games or other GPU programs.
2. Stop any other PACT agent on his PC (Ctrl+C in its window): one agent per GPU.
3. Enroll with a separate agent home, so his own setup is kept, then leave the last command running:
   ```powershell
   cd C:\pf\pact-compute
   $env:PACT_AGENT_HOME="$HOME\.pact-agent-demo"
   .\scripts\pact-agent.ps1 enroll --server https://<this-laptop>.<tailnet>.ts.net --token <token from the owner>
   .\scripts\pact-agent.ps1 benchmark
   .\scripts\pact-agent.ps1 run
   ```
   Every new PowerShell window needs the `$env:PACT_AGENT_HOME=...` line again before `run`.
4. Owner checks: **Whole fleet** shows *nithesh-gtx1650* as **ready** (14 GPUs, 2 real). Run one `gemm-burn` on pool
   `campus` to see it scheduled there. **Never use `resnet50-train` on the GTX 1650** (known NaN bug); use
   `gemm-burn` or `embeddings`.
5. After the demo: Ctrl+C the agent. `.\scripts\pact-agent.ps1 reclaim on` also gives the GPU back at any time.

| Problem | Fix |
|---|---|
| `tailscale serve` asks to enable HTTPS | Teammate A must turn on MagicDNS and HTTPS Certificates (admin console → DNS) |
| His `enroll` cannot reach the address | `tailscale status` on both: same tailnet, both online? Is the demo running and `tailscale serve status` showing 8767? |
| `enroll` says the token is invalid | Tokens work once; create a new one |
| Node stays *burn-in* | He runs `benchmark`, then keeps `run` going |
| "duplicate GPU" on the fleet | Another agent of his is enrolled for the same GPU; retire the old node under Whole fleet |
| Tested 17 Dec 2026 | A's GTX 1650 joined over `tailscale serve` and a gemm-burn on it was VERIFIED. Browsers on the ts.net address can make changes when the launcher found the tailnet address (or `PACT_EXTRA_ORIGINS` is set); otherwise they can only view |
