# PACT-Compute / PACT-Campus — demo guide

**18 December: the short step-by-step for today is [DEMO_TODAY.md](DEMO_TODAY.md).**

**For the evaluation, start with [DEMO_CHEATSHEET.md](DEMO_CHEATSHEET.md):** logins and the exact values to type on each tab, and how Teammate A adds his GPU.

How to start the project, what every tab does, a role-by-role demo script, and the methodology and novelty to explain to the teacher.

---

## 1. Start and stop (three files in the project folder)

| Double-click | What it does |
| --- | --- |
| `run-demo.cmd` | Builds and starts everything (website, background worker, GPU runner) and opens http://127.0.0.1:8767. First run takes 5–10 minutes (installs packages); later runs take about a minute. |
| `demo-accounts.cmd` | Shows the usernames, passwords and which **Workspace** to pick for each. Never show this window on the projector. |
| `stop-demo.cmd` | Stops the services. Accounts, jobs and results are kept. |

From PowerShell anywhere:

```powershell
& 'C:\Users\raddo\Documents\main el 5th sem\run-demo.cmd'
```

Useful options: `run-demo.cmd -NoBrowser` (do not open a browser), `-NoGpu` (no GPU runner; jobs will not execute), `-Refresh` (reinstall everything if something is broken). Logs: `pact-compute\.local\faculty-demo\*.log`.

The demo uses its own local database (`pact-compute\.local\faculty-demo\demo.db`), so it needs no internet, no Groq key and no cloud database. Start it **before** class and keep the laptop on charge.

### Accounts

| Username | Workspace to pick at sign-in | Role in the story |
| --- | --- | --- |
| `admin` | Operations and research | Runs the platform: sees everything, approves rules, grants credits, runs research |
| `demo-producer` | Producer (GPU owner) | A lab that owns the RTX 4050 and rents it out |
| `demo-consumer` | Consumer (student) | A student (Vision Lab) who books GPU time |
| `demo-consumer-2` | Consumer (student) | A second student (Research Studio) — for the "two people want the same slot" race |
| `demo-reviewer`, `demo-reviewer-2` | Operations and research | Faculty/TA who approve each student workspace's agreements |
| `asha`, `ravi`, `meera` | Operations and research | GPU platform researchers (Vision lab, NLP lab) with projects, credits, grants and running workloads |
| `priya` | Consumer (student) | The student on the GPU platform (Vision lab project, credits): requests GPUs and proposes contract agreements. `demo-consumer` belongs to a separate buyer organisation and uses the classic GPU exchange |

**GPU platform (Phase 2).** On first start the launcher also seeds the GPU platform: a Computer Science department with Vision lab and NLP lab, 12 simulated GPUs (8 × A100, 4 × H100), a grant, a shield rule, seven workloads and a digital-twin run; the researcher passwords are shown by `demo-accounts.cmd`. If a CUDA PyTorch environment exists (`pact-compute\.venv-agent`, or set `PACT_DEMO_AGENT_PYTHON` to its `python.exe`), the laptop's own GPU joins the same fleet as node **Lab RTX (real GPU)**, owned by `demo-producer` in pool `campus`, and `demo-producer` publishes an offer for it, so real and simulated GPUs are scheduled side by side.

Use **separate browser profiles** for each person (for example Edge = admin, Chrome = consumer, Edge second profile = producer). Private windows of the same browser can share a login.

---

## 2. The project in plain words

Many colleges have GPUs sitting idle in labs and research rooms while students struggle to get GPU time before deadlines. PACT turns this into a small **campus GPU market that runs on credits (not money)**:

- A **producer** (a lab that owns a GPU) publishes when its GPU is free and the price in credits per GPU-hour.
- A **consumer** (a student) gets a weekly credit allowance, asks for a quote, books the slot, and the job really runs on the GPU.
- Every booking must follow written **rules** (lab notices, course rules, service agreements). The system turns the English rules into machine-checkable logic and checks them before and during execution.
- Because owners can price automatically (bots, reinforcement-learning agents, even LLMs), the project **audits the pricing bots**: it learns each bot's behaviour as a state machine and checks whether it is secretly colluding (punishing anyone who lowers prices) or would break a rule.

One sentence for the teacher: *"PACT is a campus GPU credit market where English rules are compiled into automata that check every booking, and pricing bots are themselves learned as automata so we can detect collusion and predict rule violations before they happen."*

---

## 3. What every tab does

Tabs are grouped in the left sidebar. Producers and consumers see only the tabs relevant to them; admin sees all. **Ctrl+K** opens a search box to jump to any page. The top bar shows the **Plain English on/off** switch, GPU status, the database, your credit balance and a light/dark switch.

**Explanations everywhere.** With Plain English on (the default, for every login), each page opens with a *How to use this page* box (what it is for, numbered steps for your role, how to read it, where the numbers come from), and every box on the page has an *In plain words* line with a *How to read this* expander, a data badge (Real data / Live measurement / Modelled / Generated test set) and hover definitions for technical words. Table columns have a **?** with their meaning. Turn it off for a clean view during a fast demo.

### Start here

| Tab | Who sees it | What it shows / does |
| --- | --- | --- |
| **Learn** | everyone | Step-by-step guides for admin, GPU owner, student and reviewer (your own role first, each step with a *Go there* button); how to read every research result; **where the data comes from** (what is real, modelled or generated, and the exact steps that turn the real Alibaba GPU trace into demand); how to read charts; a searchable dictionary of 85 terms. New accounts land here. |

### Workspace

| Tab | Who sees it | What it shows / does |
| --- | --- | --- |
| **Overview** (consumer: **Home**) | admin, consumer | Dashboard: GPU connected or not, running jobs, approved agreements, recent experiments. |
| **GPU exchange** | everyone | The market. Producers **Publish capacity** (pick GPU, time window, price). Consumers browse offers, **Request quote**, then **Confirm reservation**. |
| **Bookings** | everyone | Every reservation from your side: status (reserved → running → succeeded), max charge, actual usage, shared receipt. The producer sees the same booking but **without** the student's job name or files (privacy). |
| **Job queue** | admin, consumer | Each GPU job's life: admitted → leased → running → finished, its output file (image embeddings) and its audit evidence. **Submit GPU job** is reached from here. |
| **Agreements** | admin, consumer | Paste rules in English → **Extract rules** → each rule appears with the exact source text it came from → a reviewer **Approves**. Vague rules (e.g. "finish by 17:00" with no date/timezone) are blocked instead of guessed. |
| **Compute capacity** | admin, producer | The GPU runners: online/offline, memory, health; pause new work on a GPU. |
| **Credits** | everyone | The wallet. Students: available, held for bookings, weekly grant, and a ledger of every grant/hold/charge. Producers: credits earned. Admin: **Grant to all students** (e.g. extra credits before a deadline week). |
| **Team** | everyone | Invite people with a code, join a workspace, see members. |
| **Incidents** | admin | Problems needing a human: a GPU that went silent mid-job, rejected outputs, adjustment requests. |
| **Explainable AI** | everyone | Guides and explanations: why a job was placed where it was, step-by-step traces, the pricing agents' Q-tables and state machines, publication charts. |

### Campus research (the new research contribution)

| Tab | What it shows / does |
| --- | --- |
| **Campus overview** | Realistic campus GPU supply: sourced data for IIT GPU clusters (e.g. IIT Bombay PARAM Rudra, 60 × A100) plus estimates for lab desktops, research workstations and student laptops; when GPUs are online, grid carbon, speed by job type. |
| **Policy studio** | Paste a lab notice → **Compile policy**. Each sentence becomes a rule pattern, a temporal-logic formula (LTLf) and a small **monitor automaton** drawn as a graph. Sentences with no checkable rule ("use responsibly") are flagged for a reviewer to rewrite or dismiss — never guessed. **Use in simulation** sends the rules to the simulator. |
| **Simulation lab** | A seeded campus market: two GPU owners (pick the pricing bot for Owner A and B) post prices every hour; students arrive with deadlines and budgets. Choose **Modelled demand** or **Real Alibaba trace** (real job arrival timing and job lengths, scaled to the same total GPU work). **Run semester slice** → price chart (deadline weeks shaded) and which rules were broken. |
| **Audit lab** | Pick a pricing bot → **Learn and check**. The system learns the bot's behaviour as a state machine (L\* algorithm), draws it, runs a "what if a rival cuts its price?" probe to detect punishment, and checks it against every rule; any violation found is replayed on the real bot. |
| **Study results** | The research questions RQ1–RQ5, the LLM agent study and the **real-demand robustness check**. Each question has a *What this shows* box written from the saved numbers, and every column has a **?** explanation. Negative results are kept. |

### Experiments

| Tab | What it shows / does |
| --- | --- |
| **Research Lab** | Replays real GPU workload traces (Alibaba) with British grid carbon data and compares five scheduling/pricing arms. **Run experiment**, then move the round slider and inspect the pricing automaton. |
| **Data sources** | The raw datasets, their SHA-256 integrity checks and the assumptions used. |

---

## 4. The demo (15–20 minutes)

Before class: double-click `run-demo.cmd`, wait for the browser, open `demo-accounts.cmd` privately, and sign each person in on their own browser profile. Do one practice booking.

**Step 0 — The story (1 min).** Say the one-sentence summary from section 2. Show the login page: three kinds of user — GPU owner, student, operations.

**Step 1 — Admin: the big picture (2 min).** Sign in as `admin` → *Operations and research*.
- **Overview**: "GPU connected" is the real RTX 4050 runner reporting in. The website, the database, the background worker and the GPU runner are separate programs.
- **Campus overview**: where the GPU supply in a real college comes from and how much of it is estimated vs. observed.

**Step 2 — Rules become logic (3 min).** Still admin.
- **Agreements** → *Load example* → **Extract rules**. Six rules appear; click one to show the exact sentence it came from and the unit conversion (4 GiB → 4096 MiB). **Approve policy**.
- New draft with `Jobs must finish by 17:00.` → it is **blocked**: no date or timezone. "We never guess a rule."
- **Policy studio** → **Compile policy** on the campus example. Click "no owner may charge more than 1.6 credits during deadline weeks" → show its formula and its automaton graph. Five sentences become rules; "Please use the GPUs responsibly" is flagged as *no supported rule pattern* for a reviewer.

**Step 3 — The GPU owner publishes (2 min).** Sign in as `demo-producer` → *Producer (GPU owner)*.
- **Compute capacity**: the RTX 4050 is online.
- **GPU exchange** → **Publish capacity**: name it (e.g. "Vision lab RTX — class demo"), keep the window, price e.g. 1.20 credits/hour → **Publish offer**.

**Step 4 — The student books and the job really runs (4 min).** Sign in as `demo-consumer` → *Consumer (student)*.
- **Credits**: 50 credits from the weekly grant (the chip in the top bar shows the same).
- **GPU exchange** → find the offer → **Request quote** → pick the approved agreement → **Get quote**: shows the maximum charge and when the quote expires. A quote does not reserve anything yet.
- **Confirm reservation**. Go to **Credits**: the maximum charge is now **held**.
- **Bookings**: watch reserved → running → succeeded (around 10 seconds). Open the job: the output is a file of 960-number image embeddings with a hash per input image, plus signed evidence.
- **Credits** again: the hold is released and only the **actual GPU time** is charged.

**Step 5 — Both sides see one truth, with privacy (1 min).**
- Producer → **Bookings**: the same booking, shown as a generic workload (no student job name, no files). **Credits**: the credits earned.
- Optional race: `demo-consumer-2` quotes the same slot; whoever confirms second is told the slot changed. "Quotes are proposals; confirmation is the locked step."

**Step 6 — Admin controls (1 min).** As admin: **Credits** → **Grant to all students** (e.g. 10 credits, "Deadline week top-up"). **Job queue** shows every job; **Incidents** is where stuck GPUs would appear.

**Step 7 — Auditing the pricing bots (4 min).** As admin (any role can view these).
- **Simulation lab** (3 weeks, seed 1, rule "cap 1.6 credits in deadline weeks"):
  - *Competitive* vs *Competitive* → prices sit at the competitive level all semester (price index 0).
  - *Reward-punishment* vs *Reward-punishment* → prices are pinned at the monopoly level the whole time (price index 1.0) and fewer students are served — this is collusion, even though it never breaks the 1.6 cap.
  - *Q-learning* vs *Q-learning* (default) → cheap in normal weeks but the learning bots push prices up in deadline weeks (deadline price index ≈ 0.98) and the cap rule is broken twice. Tick **Enforce owner rules at runtime** and run again: zero violations and the deadline price index falls to about 0.43.
- **Audit lab**: tick the rules "Cap 1.6 credits in deadline weeks" and "At most one price change per 4 h".
  - *Reward-punishment* → **Learn and check**: the learned state machine (amber = high price, red arrows = price cuts), the counterfactual probe scores it **1.0** ("if the rival cuts, it retaliates, then returns to high prices" = collusion signature), and the conformance check predicts it **will break the 4-hour rule**, confirmed by replaying the counterexample on the real bot.
  - *Competitive* → score 0, no rule broken.
  - *Scarcity pricer* → score 0 (**not** collusive — its high prices follow demand) yet it **does** break both rules. "Collusion and rule-breaking are different questions; we answer both."
  - *Q-learning* → score about 0.17 (weak punishment) and breaks both rules.
- **Study results**: one or two headline numbers (section 6), then scroll to *Robustness: real Alibaba demand*: "we reran it on real cluster demand — detection and prediction hold, rule repair changes, so we report it as preliminary." **Learn → Where the data comes from** shows exactly what is real.

**Step 7b — The GPU platform (5 min, admin).** Sign in as `admin`; the workspaces are in the top-left switcher.
- **Control room** → fleet map: 12 simulated GPUs and the **Lab RTX (real GPU)**, one scheduler (KAI semantics) for both.
- **Request a GPU** (My compute): pick `resnet50-train`, pool `campus`, 1 GPU → the live quote → submit. The job runs on the real GPU; open it under **Workloads**: progress, power chart, metering lines and the **Verification** panel (timed challenge, signed receipts, physics, fingerprint, process check). Only verified 10-second intervals are charged.
- **Quotas and grants**, **Usage and budgets**: grants that expire on their own, budgets with 50/80/100 % alerts.
- **Contract agreements**: as `asha`, pick demo-producer's offer, paste an agreement (e.g. *Jobs must use 1 GPU. Maximum rate is 3 credits per GPU-hour. Jobs must finish within 2 hours.*), **Check clauses** → each sentence becomes a clause linked to its words; an unsupported sentence is rejected with a reason. Propose; as `demo-producer`, accept; the protocol trace and clause compliance update live.
- **Integrity** and **Digital twin** (Lab): abuse findings with evidence; the twin replays the Alibaba openb trace with what-if variants.
- CLI: `.\scripts\pact.ps1 login --server http://127.0.0.1:8767 -u admin --admin`, then `fleet`, `jobs --everyone`, `verify <job>`, `agreements`, `monitor`.

**Step 8 — Close (30 s).** "An English rule became an approved, checkable policy; a student booked a real GPU with credits; the job ran and was settled to actual usage; and the bots that set prices were audited as automata for collusion and rule-breaking."

Optional extras if asked: **Team** invitations and the reviewer approving a student's agreement (`demo-reviewer`); the impossible 32 GiB rule that gets approved but **rejected at booking** (approval ≠ admission); **Research Lab** run with 1 seed and 45 jobs.

---

## 5. Methodology (from scratch)

### 5.1 System (what was built)

1. **Architecture.** React + TypeScript console → FastAPI REST API → SQL database (SQLite locally, PostgreSQL in the cloud via Alembic migrations). A separate **worker** runs research jobs; a separate **GPU runner** on the GPU machine pulls authorised work with a lease (a time-limited lock with a "fence" number so a stale runner cannot overwrite a newer one) and reports back.
2. **Agreements → policy.** A rule extractor (deterministic patterns; an LLM is optional and always checked by a verifier) maps sentences to typed constraints (memory, deadline, max charge, deferral, carbon preference, reporting) and keeps the source span. A reviewer approves it; ambiguous text blocks approval.
3. **Admission and dispatch.** A job is admitted only if an approved policy and the GPU inventory can satisfy it, and is re-checked just before dispatch.
4. **Execution.** The runner computes MobileNet-V3 image embeddings on the GPU (CUDA driver path) and returns the output with SHA-256 hashes.
5. **Evidence.** Every step is an event. A temporal monitor replays the events against the protocol (quote → confirm → lease → run → settle) and gives a pass/fail verdict; evidence bundles are hashed and HMAC-signed.
6. **Market and credits.** Producers post time-windowed offers; consumers get expiring quotes and confirm under a database lock (no double booking). Credits use an append-only ledger with unique keys: weekly grant, **hold** of the maximum charge on booking, **settle** to actual usage when the job ends, payout to the producer's treasury. Each step is idempotent (running it twice changes nothing).

### 5.2 Research (how the questions were answered)

**Theory used**
- **Linear Temporal Logic on finite traces (LTLf)** and the **property specification patterns** of Dwyer et al. (absence, response, bounded existence…): a rule like "at most one price change per 4 h" is a temporal formula; every LTLf formula becomes a **finite automaton** that reads the event stream and says accept/violate.
- **Automata learning**: **Angluin's L\*** (active: asks the system questions and builds the smallest state machine consistent with the answers), **RPNI** and **IOAlergia** (passive: build a machine from logs only). Implemented with the AALpy library. A pricing bot becomes a **Mealy machine**: input = market state (rival's last price), output = its own price.
- **Algorithmic collusion**: Calvano et al. (2020) showed Q-learning pricing agents can learn to keep prices high by **punishing** price cuts and then returning to high prices (reward–punishment). Fish et al. (2024) showed LLM pricing agents can do the same. High prices alone are not proof — scarcity or a premium brand also gives high prices — so the signal is the **punishment structure**.
- **Product construction / model checking**: running the learned bot automaton and the rule automaton together finds a sequence of events after which the bot breaks the rule; the shortest such sequence is a **counterexample**.
- **Game theory benchmarks**: competitive (Nash) and joint-profit (monopoly) prices found by best-response search, to normalise prices into a 0–1 "price index".
- **Monte Carlo estimation** for the campus GPU inventory, with every figure labelled observed / derived / estimated and sourced.

**Experiments**
- **RQ1 — Can English campus rules be compiled correctly?** A corpus of rule documents generated from templates, split by phrasing family, plus an LLM-paraphrased test set (numbers checked so the meaning is unchanged). Compared the deterministic compiler, a direct LLM and an LLM guided by the pattern schema with a verifier. Measures: slot F1 (with 95% CI), pattern F1, behavioural agreement of the resulting automata.
- **RQ2 — Are the learned automata faithful?** Learn each bot (L\*, RPNI, IOAlergia, state-merge, n-gram, majority baseline) and measure next-action accuracy on held-out weeks.
- **RQ3 — Can collusion be told apart from legitimate high prices?** Agents with known ground truth (punishers = collusive; fixed premium, follower, scarcity = legitimate "hard negatives"). Compared a markup threshold, an impulse-response test and the automaton motif (counterfactual probe on the learned machine). Measures: precision, recall, F1, false-alarm rate.
- **RQ4 — Can rule breaks be predicted before they happen?** Conformance check of each bot × rule pair, every predicted violation replayed on the real bot, compared with what 30 simulated markets per bot × rule pair actually showed.
- **RQ5 — Can the rules be repaired?** Try rule templates (price caps, change limits) as runtime enforcement, with Q-learners re-trained under the rule; goal: lower deadline-week prices while students' missed deadlines and owners' profit stay acceptable.
- **LLM pricing agents** via Groq, two prompt wordings (as in Fish et al.), audited with the same passive pipeline. All runs are seeded; LLM replies are cached so results replay exactly.
- **Robustness on real demand.** RQ3–RQ5 rerun with the campus market's demand replaced by the real Alibaba GPU trace (`openb_pod_list_gpuspec33.csv`, SHA-256 checked): the hourly arrival pattern of 7,039 GPU jobs over the 34-day collection window (burstiness 5.98) and their real running times (81% within one hour), scaled by 0.803 so total GPU-hours equal the modelled market. Calendar, budgets, patience and deadlines stay modelled because no real campus data exists. Run with `python -m pact.campus.run_study --only robustness`.
- **Earlier PACT study** (Research Lab): Alibaba GPU trace + NESO carbon history, five arms incl. OR-Tools CP-SAT scheduling, 20 paired seeds × 90 jobs.

---

## 6. Results to quote (from `reports/campus/PACT_CAMPUS_RESULTS.md` and `pact-compute/RESEARCH_RESULTS.md`)

| Question | Result | Say also |
| --- | --- | --- |
| RQ1 rule compiling (40 documents per test set) | Deterministic compiler: slot F1 1.0 on template wording, **0.86** on LLM-paraphrased wording; LLM methods 0.96–0.98 on both | The deterministic compiler is perfect on wording it knows but drops on new wording; LLMs generalise better, and the guided LLM's verifier asks a reviewer instead of guessing |
| RQ2 automata fidelity | L\* reaches next-action accuracy 1.0 on all 16 agents with small machines (1–19 states); RPNI drops to 0.85 on one Q-learner | Active learning beats learning from logs |
| RQ3 collusion detection | Automaton motif (active): precision 1.0, recall 0.83, F1 **0.91**, 0 false alarms; markup threshold F1 0.63 with 71% false alarms | Misses the one-step punisher; passive-log motif finds nothing (F1 0) — honest negative result |
| RQ4 predicting violations | 70 predicted violations, all 70 confirmed on the real bot; all 16 violations seen in 30 simulated markets per pair were among them (those appeared after 1.7 h on average) | 54 predicted breaks never happened in those runs — prediction finds more than observation |
| RQ5 rule repair | No template met all three goals once the Q-learners re-learned (three worked while they stayed frozen) | Shows the trade-off between protecting students and owner profit |
| Robustness: real Alibaba demand | RQ3 and RQ4 unchanged (automaton F1 0.91, 0 false alarms; 70/70 confirmed, 16/16 seen breaks predicted). RQ5 changes: with real, burstier demand two rules (no increase above 50%, cap 1.6 in deadline weeks) keep working after re-learning | Detection and prediction do not depend on the modelled demand; rule repair does, so present it as preliminary |
| Earlier PACT study (13 Nov, reproduced byte-identically) | Temporal monitor 72/72 verdicts, 0 unsafe accepts; FSM pricing prediction 79.3% vs 74.9% baseline; carbon-aware scheduling ≈169 g less modelled CO₂ for ≈27 min more p95 wait | Controlled test sets; modelled, not measured, carbon |

There is no single overall "accuracy" — each task has its own measure and test set.

---

## 7. Novelty (what is new)

1. **One governance loop** that no prior work combines: English rule → temporal logic → monitor automaton; pricing bot → learned automaton; product of the two → **predicted violation** → replayed on the real bot → rule repair. Rule checking (runtime verification) and bot auditing (automata learning) are normally separate fields.
2. **Collusion detected by structure, not price level.** Reading reward–punishment directly off a learned state machine separates collusion from legitimate high prices (scarcity, premium), where markup tests raise false alarms.
3. **Checked before it happens.** The conformance check predicts rule breaks the market had not yet shown, and every prediction is confirmed by replay (no false predictions).
4. **Applied to a real, working system**: a campus credit market with real GPU execution, credit settlement to actual usage, per-workspace privacy and signed evidence — not only a simulation.
5. **Honest evaluation**: hard-negative agents, held-out wording families, paraphrased test sets, seeded and cached runs, and negative results reported.

What we do **not** claim: real money or payments, proof of collusion in a real market, arbitrary student code execution (the live job is a fixed embedding workload; a Docker sandbox and college single sign-on are future work).

---

## 8. If something goes wrong

- **Page does not load**: run `run-demo.cmd` again; if port 8767 is busy, run `stop-demo.cmd` first.
- **"GPU connected" missing**: look at `pact-compute\.local\faculty-demo\runner.log`; make sure you did not use `-NoGpu`.
- **Wrong password**: use `demo-accounts.cmd` and pick the matching **Workspace** in the sign-in form.
- **"Not enough credits"**: admin → **Credits** → **Grant to all students**.
- **Quote expired / slot changed**: request a new quote — this is expected behaviour.
- **Anything else broken**: `run-demo.cmd -Refresh` reinstalls everything.
