# PACT-Compute: plan for the teachers' changes (written 17 Dec 2026)

**Cluster and slicing lab** · See [roadmap §12](EL_VALIDATION_ROADMAP.md#12-cluster-and-slicing-lab) for an independent physical, simulated and hybrid workspace with streaming telemetry, software sharing, simulated MIG, a reproducible trace comparison and tests T21–T27.

**Current execution checklist** · [Validation roadmap and teacher gap analysis](EL_VALIDATION_ROADMAP.md) covers T01–T20, billing, file inference, automata, KWOK, the five presentation RQs and evidence gates. The [21-job report](pact-compute/frontend/physical-study.html) is also available from the console results page. Keep the original requirements below for traceability.

## Release checks following GPU integration on 17 December

The original checklist below is a backlog based on 8432ac2. See [the audit](EL_IMPLEMENTATION_AUDIT.md) for section-by-section evidence and [the team handoff](TEAM_EL_HANDOFF.md) for ownership. Main at 501efe8 includes the GPU tools and local demo updates. These checks take precedence over earlier deadlines, slide numbers and hardware assumptions. Connection work in §20 is deferred. All acceptance criteria below are proposed until reviewed.

### P0 · What can be demonstrated offline

- [ ] **O** creates a fresh isolated demo, runs the same seed twice in separate processes and compares decisions after stripping timestamps and IDs. Replace process-dependent hash seeds in campus/study.py with a stable digest. Save the commit, dataset and config hashes, seed, command, sample counts and raw output alongside each result. Fail the comparison on missing rows or changed decisions.
- [ ] **O** walks each role through sign-in, one permitted action, one denied action and reset. Verify CLI and token scopes at the API boundary. Show a producer's device health and missing sensors, a consumer's estimate and final receipt, and the admin's fleet view. Verify keyboard navigation, visible focus, screen-reader labels and text alternatives. Demo presets must never submit paid work on page load.
- [ ] **O** demonstrates all four objectives with one passing and one failing fixture each. For fairness compare entitled and delivered GPU-seconds plus wait by group. For rules trace text → parsed clause → automaton state → rejected action. For billing reconcile accepted work with the ledger. For misuse replay a colluding pair and a benign pair, show evidence, reputation changes, sampling probability and appeal outcome. Label fixture playback separately from live detection.
- [ ] For each decision show input values, units, provenance, rule or model version, decisive threshold, an input change that alters the result and a reproducible trace ID. Verify explanations against recorded decisions. A stale or missing signal must remain visible even in the 3D view.

### P1 · Five GPU work packages in dependency order

**1. A · Telemetry reliability is partial.** Start here because every later experiment depends on it.

- [ ] In agent/gpu.py and agent/metrics.py distinguish unsupported, denied, transient, stale and valid zero per field. Preserve healthy readings on partial failure. Record pseudonymous physical device, job, attempt fence, UTC, monotonic elapsed time, progress age, sample sequence and counter resets. Keep raw device identifiers private. Separate whole-device energy from attributed job energy.
- [ ] Test missing fan/XID, one failed power read, total NVML failure, device reset, recovery and export failure. Assert bounded retries, one summary per error category per minute, exact dropped counts and a recovery event. Compare CSV and API records after restart. Duplicate samples or stale progress must never create extra work credit. Report field coverage and maximum gap by device.

**2. A · Thermal verification is partial.** The current passport check can convert a low ratio below 0.35 into a retest. Endpoint samples can miss brief throttling.

- [ ] Sample clocks, throttle reasons, temperature and power throughout the challenge. Replay matched cool, transient slowdown, sustained slowdown, wrong-device and missing-sensor fixtures. Use existing traces first. Keep the existing thermal stop active, stop on sensor loss and never induce overheating.
- [ ] Compare baseline and candidate on the same labelled trials. Report accept, reject, retest and unresolved counts by condition, false accepts, false rejects, coverage and time to resolution. Allow one cooled retry before manual review. A thermal flag cannot clear a failed integrity check. Verify that an all-retest strategy fails the coverage check. Reproduce the slide 29 baseline before claiming improvement.

**3. A · ResNet has a fallback only.** Windows GTX 1650 currently changes both AMP and memory layout. This cannot isolate the cause.

- [ ] Offline, inject non-finite inputs, forward outputs, loss, gradients and updated weights. Record the first failing step and reject corrupt checkpoints, progress and billing. Test restart from the last finite checkpoint and verify the fallback selection by platform and model.
- [ ] On separately authorized hardware, hold input order, batch, software versions and seeds fixed. Compare FP32 and AMP crossed with contiguous and channels-last layout, then isolate cuDNN settings if needed. Require a reproduced failure and paired reruns across at least three seeds through the original failure step and checkpoint resume. Publish losses, finite checks, throughput and peak memory. An unreproduced issue stays open. **No ResNet on the GTX 1650 under current instructions.**

**4. A + O · Physical load mix is hardware-blocked.** Parallel requests alone do not prove concurrent computation.

- [ ] Test orchestration offline with fake leases. Reject duplicate physical devices even under different node IDs, stale leases, incompatible templates and insufficient aggregate credit. Inject failure on the third submission, cancel outstanding work and reconcile reservations and completed intervals exactly once.
- [ ] One card supports sequential controls. Two cards support a paired subset and separate L6 replays in both directions. Require signed original and replay receipts, distinct devices, matching template and input hashes, valid fences and a predeclared numerical tolerance. Record disagreements and failed attempts.
- [ ] The full §13 claim needs five distinct physical GPUs with compute, memory, training, bursty inference and idle control assigned separately. Keep the GTX on short GEMM or embeddings only. Verify each workload from progress and telemetry. Idle must hold a lease with no progress. Require at least one complete verification interval in common after clock uncertainty. Compute the lower bound as earliest adjusted end minus latest adjusted start, subtracting uncertainty from ends and adding it to starts. Reject gaps, duplicate receipts, queued-only jobs and zero overlap. Save the timeline, per-job charges and cancellation outcomes.

**5. A + O · L4 recalibration is pending.** The [GTX pilot](reports/real-gpu/EL-GTX1650.md) has 58 rows across 20 GEMM proxies. Seven files have two rows, eight have three and five have four. Even using whole files, at most 13 meet the three-utilisation-sample minimum in verification.features. None supplies a second workload class. Never concatenate unrelated jobs to pass that minimum.

- [ ] Freeze independently labelled jobs, device and session splits before fitting. Include legitimate workload changes, idle, lookalike workloads, missing power and hot runs. Exclude incomplete windows with recorded reasons. Missing power must not become zero. Keep all windows of a job together and fit normalization only on training data.
- [ ] Compare fixed CENTROIDS and fit_centroids on identical untouched jobs, then hold out each device in turn. Report support, confusion matrix, per-class precision/recall, macro F1, false flags, missed substitutions and abstentions by device and thermal state. Give job-level bootstrap intervals. The old 2/21 honest ResNet flags are a diagnostic baseline only. Missing class support blocks a generalization claim.
- [ ] Before unblinding, record acceptable error and coverage limits in the experiment manifest. Block promotion if limits are absent, coverage falls below target or missed substitutions exceed the agreed bound. Run the candidate in shadow mode, version the artifact and test rollback to the fixed model before enabling enforcement.

### P2 · Reconcile the supplied SUSTAIN-X PDF with the research claims

Use slide titles and question text across versions. Slide 5 in this PDF is “Why It Matters”. Slides 9–10 cover comparisons and slide 15 covers objectives. §2 refers to an earlier PPT. Keep slide 17 IDs separate from campus experiment IDs.

| Slide 17 question | Evidence required before presenting a result |
|---|---|
| RQ1 · layered verification | A runs layer ablations on identical honest and substituted jobs. Include hot devices, similar GPUs, missed detections and verification overhead. |
| RQ2 · shield wait cost | O pairs shield on/off with identical arrivals, capacity and seeds. Report median and p95 wait deltas, rejected jobs, unfinished jobs and rule violations. |
| RQ3 · automata and collusion | O reports clause parsing, rule traces and collusion as separate tasks. Keep the 184 clauses, 72 traces and 16 agents distinct. Omit the blank slide 31 comparison until both baselines run on the same split. |
| RQ4 · carbon and delay | O compares the same completed work and horizon. Integrate joules into kWh and apply timestamped grid factors with source, region and units. Report deferred and unfinished work. Keep modelled savings separate from metered energy. |
| RQ5 · twin fidelity | B replays the same arrivals, quotas and topology on pinned real KAI and the embedded scheduler. Compare placement, preemption, queue wait and completion. A separately validates predicted power, temperature and runtime on held-out physical jobs. KWOK node state alone cannot validate GPU physics. |

- [ ] **A** compares the twin against an unfitted baseline using independent work sizes. The paced proxy prescribes 80% idle and derives work from target duration, so its timing error cannot validate runtime prediction. Use watts MAE, temperature MAE in °C and utilisation error in percentage points, including idle. Report failed runs and per-device uncertainty.
- [ ] **O + B** review slides 28–36 against a frozen registry. Label 86%/79% as allocation, distinguish modelled CPU detection from physical evidence and specify pooled versus per-seed F1. Separate a second-card pilot from a completed two-card study. Mark unsupported values unavailable. Rebuild test counts from the named commit.
- [ ] For each Run:ai, Nagios/DCGM or IIT comparison record primary source, version, feature definition, equivalent workload, evidence link and limitations. Mark untested features unknown. Tie SDG 9 to verified work delivered on reused capacity, with a stated counterfactual and no double counting.
- [ ] Keep work-based billing disabled by default. Test duplicate receipts, retries, partial completion, invalid proof, cancellation, refunds and concurrent settlement against a fixed price version. Require ledger conservation and reconciliation to accepted units before any switch.

**Release decision.** O records pass, fail or blocked for each check with a linked artifact and reviewer. A failed or missing check limits the corresponding claim. A working UI, passing fixture or a deadline cannot substitute for physical evidence.

## Original scope and priorities

**Legend.** Priority: **P0** before Evaluation 2 (18 Dec, 9:30) · **P1** before Evaluation 3 (18 Dec, 13:30) ·
**P2** after the hackathon (paper/FGCS). Owner: **O** = owner + Claude, **A** = Nithesh (GTX 1650), **B** = Sashank (no GPU).
Every number shown in the console or paper gets a provenance tag: **measured** (real GPU), **real trace** (Alibaba,
NESO), **calibrated** (simulation fitted to measured data), **modelled** (assumption), **simulated**.

---

## 0. Where things stand (what the survey found)

| Area | What exists today | Gap against the request |
|---|---|---|
| Simulated GPUs | `platform/simulated.py`: telemetry from hand-set per-template ratios (`workloads/__init__.py` `model`), temperature = 38 + 45·P/TDP, speed from spec sheet | Not fitted to any real measurement; no validation error reported |
| L4 fingerprint | `verification.py` `CENTROIDS` hand-set; `fit_centroids` exists but is never used | Flagged 2 of 21 honest ResNet intervals on the RTX 4050 |
| Alibaba data | openb trace drives the digital twin, the KAI replays (B's S1), the Research lab and "trace" demand | Job runtimes estimated; twin never compared with reality (RQ5) |
| Scheduler | Embedded scheduler with KAI semantics in the demo; real KAI only on the k8s backend (B's S1 runs) | Inner workings (fair share, borrowing, reclaim, cycle actions) not visualised step by step; embedded vs real KAI never compared (S2) |
| Billing | `metering.workload_rate`: rate × GPU units × catalogue perf factor, charged per verified 10 s interval | Charges verified *time*, not *work done* |
| Carbon | NESO GB recorded grid intensity; joules metered per interval; v1 research lab models carbon-aware delay | Not in the v2 scheduler at all; nothing shows how a job's CO₂ is computed or reduced |
| Reputation | Beta-style α/β (pass +1, fail +3), re-check rate p, used by L6 | No page shows it evolving |
| Collusion | Simulation lab, Audit lab (L* automata), integrity scan `price_signalling` | No live/real-time view; no preloaded live scenario |
| Policy → automata | Policy studio compiles clauses, shows LTLf and monitor | No visual DFA, no step-through of a trace, limited robustness evidence |
| Explainability | "How to use this page" box, Plain English switch, `#/explain`, `#/learn` | Far shallower than the NLP EL console (Guide, Plain, Glossary/Term, Tip/Info, column-header help, verdicts written from the numbers, NextStep, figure captions, reproducibility block) |
| CLI | Any role can log in; admin scope only for admins with `--admin` | Teachers: CLI for admins only |
| Admin view | Fleet, Health (Nagios-style states), Workloads | No single "GPU wall" with health + live metrics + verified work per GPU |
| IIT research | `campus/inventory.py` + `campus/data/institutions.json` (IIT Bombay PARAM Rudra 60×A100, IIT Kanpur PARAM Sanganak 40×V100, IIT Kharagpur DGX H100), Monte Carlo campus supply | Only on the Campus overview page; not used for nodes or SDG analysis |
| Teammate B | S1: openb replayed through real KAI on 2/20/100 KWOK nodes (`reports/s1`), Compose, Helm, Grafana, cluster builder, Playwright | Results not in the console's results tab; S2 (twin vs KAI) not done |
| Tailscale | Demo served tailnet-only via `tailscale serve`; A's GTX 1650 joined and verified a job | Browser writes through the ts.net URL are rejected by the Origin guard; no network health view |
| PPT | 39 slides | Slide 5 promises four questions but lists three; RQ2 cost, RQ5, two-GPU L6, thermal false alarms, near-neighbour GPUs still open; test counts on slide 28 out of date |

---

## 1. Calibrate the simulated nodes to real data (point 1) · P0 v1, P1 v2, P2 validation

The rule: no simulated metric without a source. Calibration (fit) data and validation (test) data are always kept apart.

Data sources, all already in the repo or on our machines:
- Measured 1 Hz telemetry from the RTX 4050 and the GTX 1650, already in the demo database (`p_telemetry`), `reports/real-gpu/gtx-1650-2026-12-13.json` and `reports/batch-2/gpu-diagnostics.json`. It covers gemm-burn, ResNet-50, BERT fine-tuning and idle.
- Hardware passports, measured on our GPUs: achieved FP32 is 52 % of spec and bandwidth 135 % of spec on the GTX 1650.
- Spec sheets in `campus/data/gpu_catalog.json` (TDP, TFLOPS, bandwidth, VRAM).
- Alibaba openb: job GPU requests, fractions, QoS classes and durations, so the *load* is real.
- IIT facility data (`institutions.json`): which real GPU models a campus fleet has (see section 9).

Checklist:
- [ ] `platform/calibration.py`. For each workload type, fit from the real samples:
  - the mean, spread and 1-second autocorrelation of utilisation;
  - the curve of power against utilisation, as idle power plus slope × utilisation;
  - memory use;
  - the ratio of SM clock to utilisation.
- [ ] A first-order thermal model fitted to the real temperature traces: dT/dt = (R·P − (T − T_amb))/τ, fitting R and τ. It replaces 38 + 45·P/TDP.
- [ ] Scale to GPUs we don't own with a roofline model: throughput = min(peak FLOPS × efficiency, bandwidth × arithmetic intensity). The efficiency factors come from our measured passports, not from a guess.
- [ ] The simulated executor and the digital twin both read `calibration.json` instead of the hand-set ratios. Every simulated sample carries the tag `calibrated:<fit id>`.
- [ ] Evaluate the L4 candidate against the fixed baseline using work package 5 above. Report regressions as well as improvements.
- [ ] **Validation, leave one GPU out:** fit on the RTX 4050, predict the GTX 1650, and report the error per metric (MAPE for power, utilisation and temperature, plus the KS distance between distributions). Then swap the GPUs. If the error is above a threshold we pick, say so, and don't hide the number.
- [ ] KWOK nodes in the real-KAI path get the same calibrated profiles. KWOK fakes node *presence* only, so telemetry comes from our executor; state this in the page text.
- [ ] Section 11 shows this as the "Why these simulated numbers" page.

Tests: the fit is reproducible from fixed inputs; the validation errors are written to `reports/calibration/`; a CI check fails if calibration is missing.

## 2. Every PPT question and concern, slide by slide (point 2) · P0 for the code, P1 for the deck text

| Slide | Problem | Fix |
|---|---|---|
| 5 | Says four questions, the table has three | Add row 4, "Is anyone misusing the credits?" → Integrity lab. The "Four objectives" page (section 15) answers all four |
| 8, 10 | The "Yes" cells must be demonstrably true | Section 15 builds a live, tested proof for each column; section 12 is a parity page comparing PACT with each tool in the table |
| 8 | "Fair scheduling: Yes (uses KAI)": the demo runs our embedded KAI-semantics scheduler | Show both: the embedded scheduler live, plus B's real-KAI replays; S2 measures how closely they agree (section 7) |
| 16 | Reputation re-check rates (new ½, trusted ~⅕, floor 1/20) | A live reputation page (section 6) shows exactly this |
| 17 | RQ2 waiting cost pending | Measure the shield's waiting cost: compare queue wait with and without the shield on the same trace (section 14) |
| 17 | RQ4 carbon evaluated in simulation only | Section 8: measured energy on real GPUs plus a calibrated carbon framework |
| 17, 23, 35 | RQ5 (twin vs reality) and the two-GPU L6 check pending | Section 7 (S2 by B) and section 13 (with A) |
| 28 | Test counts out of date | Refresh from CI on the final commit |
| 29, 35 | 57 % false alarms on hot GPUs; near-neighbour GPU upgrade undetected | Thermal-aware L1, which normalises by measured clocks and throttle reasons. A second challenge with a memory-bound puzzle, so a GPU's compute-to-bandwidth ratio exposes a similar model. Both P2, each with a before/after number |
| 30 | "Allocation is not computing" | Report allocated *and* computing utilisation: calibrated for simulated GPUs, measured for real ones |
| 31 | "184 clauses: pattern matcher vs LLM" row has no numbers | Fill it in from `campus-*.json` (RQ1) or drop the row |
| 31, 32 | Carbon figures are modelled | Label them; add the measured-energy version (section 8) |
| 35 | 100-node control-loop slowdown | P2: batch the cluster calls; measure before and after |
- [ ] Produce an updated deck with these changes (P1), editing the PPTX the owner gave.

## 3. Defaults everywhere and demo logins (points 3 and 28) · P0

- [ ] Every form opens with sensible, explained defaults: Request a GPU, agreements, policy studio, simulation lab, audit lab, twin, research run, carbon, reputation, collusion and KAI scenarios.
- [ ] A **"Load demo scenario"** button on each lab page. It fills the form and says what will happen.
- [ ] Preloaded scenarios, seeded by the launcher so that every page has data on first open:
  - a KAI borrow-and-reclaim story;
  - a cheating GPU being caught (reputation);
  - a colluding pair of producers (section 5);
  - a hoarding project and a credit ring (Integrity);
  - a carbon-deferred batch job;
  - a refused request with its reason (shield);
  - a fully verified job with a work-based bill.
- [ ] Demo logins: keep the existing accounts (admin, demo-producer, priya, demo-consumer, demo-consumer-2, asha, meera, ravi, reviewers). Add one producer that owns A's GPU (`nithesh`), so the producer view shows a real remote GPU.
- [ ] Update `DEMO_CHEATSHEET.md` and `TEAMMATE_B_DEMO.md` with the new defaults.

## 4. Explainable AI everywhere, at NLP-EL depth (points 4 and 25) · P0 on the demo path, P1 on everything else

Bring over the NLP EL component set (from `frontend/src/components.tsx` in the NLP EL project) and use it on every page:
- [ ] `Guide` ("How to read this page", opened on the first visit).
- [ ] `Plain` (a plain-words box under every chart and table).
- [ ] `Glossary` and `Term` (hover definitions for quota, fair share, LTLf, DFA, Freivalds, Merkle root, reputation, gCO₂/kWh and the like).
- [ ] `Tip` / `Info` / `Th` (help on column headers).
- [ ] `inWords` (numbers in words).
- [ ] `NextStep` ("now go here, because…").
- [ ] `Fig` (numbered figure captions).
- [ ] Verdicts written *from the numbers*, not fixed text.
- [ ] A reproducibility block on every result: git sha, seeds, dataset hash, command.

**Decision-level explanations**, one "Why?" panel per decision, built from the real decision record:
- [ ] Placement: why this GPU, which nodes were rejected, and the reason for each.
- [ ] Pending: why still waiting (extends `why.py`).
- [ ] Refusal: the rule, its automaton state and the event sequence that would break it.
- [ ] Charge: the interval-by-interval bill, the verdict of each layer and the work-based amount.
- [ ] Re-check: the reputation, p, and the dice roll.
- [ ] Integrity finding: the evidence and the automaton path.
- [ ] Carbon deferral: grid intensity now vs later, deadline slack and CO₂ saved.
- [ ] Reclaim and preemption: which queue was over its fair share, and by how much.

Also:
- [ ] A counterfactual on each decision: "what would have changed the outcome", for example 1 fewer GPU, or later in the day.
- [ ] A provenance chip (measured / real trace / calibrated / modelled / simulated) on every number.
- [ ] Rebuild `#/explain` and `#/learn` around the ten core mechanisms, each with a worked example from the live data.

## 5. Real-time collusion detection with a preloaded default (point 14) · P0

- [ ] Add a **live market watch**:
  - Pricing agents post prices on a clock, and the page streams them.
  - Default cast: 2 Q-learning producers that learned to collude and 1 competitive producer, all on the seeded demand.
  - It can also watch the real producers' offers on the agreements market.
- [ ] The detector runs online:
  - Passive: price-signalling statistics.
  - Active: probe a deviation, then watch for a punishment response; this is the motif test, using the L* model.
  - The learned automaton is drawn with its states lighting up as prices arrive.
  - When the reward-and-punishment motif is confirmed, an alert opens an Integrity finding with the evidence.
- [ ] Baselines shown side by side, live: a markup threshold, impulse response and our automaton motif. On the seeded scenario, show *why* the threshold raises false alarms.
- [ ] Controls: speed, switch enforcement on/off, and swap an agent to competitive to show the alert clears.
- [ ] Citations on the page: Calvano et al. AER 2020; Angluin 1987 (L*); Oncina & García 1992 (RPNI); Muškardin et al. ATVA 2021 (AALpy).

## 6. Reputation, shown working (point 15) · P0

- [ ] A **reputation page** per GPU:
  - the α/β history timeline;
  - the reputation value and the re-check probability p, with the formula filled in with live numbers;
  - every re-check, each one's dice roll and result;
  - a curve of the chance a cheater is caught within m jobs.
- [ ] A preloaded honest GPU and a preloaded cheating GPU (simulated, labelled as such). A "make it cheat" button shows p rising and the catch.
- [ ] Research backing: cite this as a Beta reputation system (Jøsang & Ismail 2002) with asymmetric loss (+3 on a failure). Compare with fixed-rate sampling (Proof of Sampling, Zhang et al. 2024) on detection delay and on re-execution cost.

## 7. KAI scheduler: correct, and its inner workings visible (point 7) · P0 visual, P1 cycle log, P2 S2

- [ ] **Queue tree**: organisation → department → project, each showing:
  - deserved quota, over-quota weight and limit;
  - allocated, borrowed, pending;
  - computed fair share, with the KAI-style allocation of the spare capacity worked through in numbers.
- [ ] **Scheduling cycle log**: each cycle's actions (allocate, backfill, reclaim, preempt, consolidate) with a reason built from the numbers. Step through one cycle on the preloaded scenario.
- [ ] Visible GPU fractions, gang placement and node pools.
- [ ] Correctness:
  - golden tests for each KAI action on small scenarios with known answers;
  - **S2 (B)**: run the same small trace through the embedded scheduler and through real KAI on KWOK, then report agreement (placements, wait-time error). This answers RQ5 for the scheduler.
- [ ] Results tab: B's S1 tables and charts from `reports/s1`, with B credited.

## 8. Carbon-aware framework you can see (point 19) · P0 framework page, P1 scheduler integration

The estimation chain, shown as a flow on the page with numbers:
1. Energy per job, from **measured** joules on real GPUs (NVML energy counter), or **calibrated** power for simulated GPUs (section 1).
2. A PUE factor, modelled, with a stated source.
3. Grid intensity: the NESO GB 30-minute **recorded data** in the repo, plus an India grid factor from the CEA CO₂ baseline database, labelled as a yearly average (the exact value is to be looked up and cited).
4. gCO₂ = kWh × intensity for each interval, summed per job.

Checklist:
- [ ] **Carbon-aware deferral in the v2 scheduler** (missing today):
  - Batch and training jobs marked flexible may wait for a lower-intensity window, but only within their deadline. Interactive work never waits.
  - The decision record shows intensity now vs the chosen slot, and the slack used.
- [ ] Power capping, measured where the GPU allows it. Laptop GPUs often don't, so we measure performance per watt at the GPU's own power states and say what we could not cap.
- [ ] Page contents:
  - grid intensity timeline with job placements;
  - per-job carbon receipt;
  - the counterfactual "if run immediately" against actual, giving CO₂ saved and delay added;
  - a fleet total.
- [ ] Evaluation:
  - carbon-agnostic vs carbon-aware on the openb trace with NESO data, over many seeds;
  - report CO₂ saved, the 95th-percentile delay and deadline misses, with 95 % confidence intervals.
  - Compare with the temporal shifting of Wiesner et al. ("Let's Wait Awhile", Middleware 2021) and Radovanović et al. (IEEE Trans. Power Systems 2022).
  - Energy reporting follows Henderson et al. (JMLR 2020) and Lacoste et al. (2019).

## 9. IIT research, used twice (point 9) · P1

- [ ] **For the nodes:**
  - The simulated fleet is *modelled on* the real campus facilities: A100 40 GB PCIe nodes like PARAM Rudra, V100 nodes like PARAM Sanganak, H100 like the IIT Kharagpur DGX.
  - Each node page shows its provenance and source URL.
  - The nodes are not named as those facilities: "modelled on", never "is".
- [ ] **As research:**
  - The Monte Carlo campus supply estimate (`campus/inventory.py`) becomes an SDG 9.1 analysis: how many GPU-hours a campus's idle supply could give students without GPUs, with 90 % intervals.
  - The tab shows inputs, assumptions and provenance levels.

## 10. CLI for admins only; strong web tools for producers and consumers (point 10) · P0

- [ ] Server side: creating a CLI token requires the admin role. `cli login` as a non-admin gets a clear refusal that points to the web console. Tests for both.
- [ ] A web equivalent for everything producers and consumers used the CLI for:
  - submit with templates, with a choice of target node or pool;
  - the full verification report (same content as `cli verify`);
  - receipts download;
  - usage and bill CSV;
  - agreements;
  - for producers: reclaim on/off, the passport and the earnings statement.
- [ ] Update the docs and the deck: "CLI: administrators; web console: everyone".

## 11. A complete GPU platform: Run:ai + Nagios/DCGM parity, plus our own features (points 11, 12, 17) · P1, gap-driven

- [ ] **Parity audit:** a table of every Run:ai, KAI, Nagios and DCGM feature, with PACT's equivalent, where it lives in the console and the test that proves it. Missing ones become tasks.
  - **Run:ai / KAI:** projects and departments, quotas and over-quota, fair share, node pools, GPU fractions, MIG, workload types (training, inference, interactive), templates, a "why pending" view, analytics dashboards, role-based access, API and CLI.
  - **Nagios:** host and service checks; OK/WARNING/CRITICAL/UNKNOWN states; soft vs hard states; notifications; acknowledgements; scheduled downtime; flap detection; availability reports; check dependencies.
  - **DCGM:** the metric fields; health watches; diagnostics levels; XID errors.
- [ ] **Admin GPU wall** (point 12): one tile per GPU, real and simulated, showing:
  - health state;
  - utilisation, power, temperature, memory, clocks and throttle reasons;
  - the current job;
  - *verified work done* (TFLOPS·h or steps);
  - trust;
  - provenance.
  Click a tile for its history.
- [ ] Our own features stay on top: the shield, L1–L6, work-based billing, integrity, carbon and the SDG ledger.
- [ ] "Results" are kept in separate tabs from operations, as asked.

## 12. Comparison with existing tools and papers, with citations (points 8 and 18) · P1, P2 for the paper

- [ ] A **"How PACT compares" page** built from the PPT's two tables. Each cell links to live evidence: a page, a test or a result. Verify every "Yes" claim and downgrade any that can't be shown.
- [ ] **Baseline comparisons** on the same data and seeds, each with confidence intervals:

| Claim | Baselines (cited) | Metric |
|---|---|---|
| Scheduling | FIFO; static quotas (Slurm-like); DRF (Ghodsi et al. NSDI 2011); the FGD paper's packing baselines on the *same openb trace* (Weng et al. ATC 2023) | Allocation, *computing* utilisation, wait p50/p95, Jain fairness (Jain et al. 1984), fragmentation |
| Verification | None; fixed-rate sampling (Proof of Sampling, Zhang et al. 2024); re-running everything | Fraud paid, detection delay, re-execution overhead |
| Policy shield | Post-hoc audit; occurrence-only checks; runtime monitors (Bauer, Leucker & Schallhart TOSEM 2011); enforcement theory (Falcone et al. STTT 2012); shielding (Alshiekh et al. AAAI 2018) | Unsafe actions admitted, wait cost |
| Collusion | Markup threshold; impulse response (after Calvano et al. 2020); our automaton motif | Precision, recall, F1, false-alarm rate |
| Carbon | Carbon-agnostic; Wiesner et al. 2021 temporal shifting | gCO₂, delay p95, missed deadlines |
| Billing | Time-based (allocated hours, as in Run:ai and Vast.ai); time-based verified | Over-charge on idle or slow work |

- [ ] Every comparison states *why* PACT does better (which mechanism) and where it doesn't.

## 13. Real runs with Teammate A, measured properly (points 21–23) · P1 with A online

- [ ] A detailed metric sheet per real job, at 1 Hz from NVML:
  - utilisation, memory utilisation, memory used;
  - SM and memory clocks;
  - power and the energy counter;
  - temperature;
  - fan speed, where reported;
  - performance state and throttle reasons;
  - PCIe throughput;
  - XID events;
  - application metrics: TFLOPS, images/s, samples/s, steps.
  The sheet is exported as CSV.
- [ ] **Different loads on different nodes:**
  - verify node pinning end to end in the wizard and admin CLI, including actual device identity and placement failure.
  - add a "load mix" scenario that runs at the same time gemm-burn (compute-bound), a memory-bound kernel, BERT (training), bursty inference and idle hoarding;
  - put each on chosen GPUs and compare the measured fingerprints.
- [ ] **Two-GPU L6:** a job on the RTX 4050 re-run on the GTX 1650 and the other way round; report the agreement.
- [ ] The measured traces feed calibration (section 1) and its validation.
- [ ] Keep laptop runs short. A's GTX 1650 is limited to gemm-burn and embeddings. Defer sustained workloads until suitable hardware is available.

## 14. Results that are accurate and validated (points 5 and 18) · P0 registry, P1 re-runs, P2 paper-grade

- [ ] **Results registry** (`reports/results-registry.json`). Every number shown in the console, deck or paper has an entry:
  - value, unit, provenance;
  - the command that produced it, its seeds and the dataset hash;
  - git sha and date.
  Pages and the paper read only from the registry.
- [ ] `scripts/reproduce_results.py --check` re-runs the cheap ones and compares them within stated tolerances. CI fails on drift.
- [ ] Fix the known non-determinism: the `rq4 random_testing_words_needed` seed uses Python's salted `hash()`; replace it with a stable hash.
- [ ] Statistics:
  - at least 20 seeds where the run is cheap;
  - bootstrap 95 % confidence intervals;
  - paired tests (Wilcoxon) with effect sizes;
  - ablations: remove each verification layer, the shield, reputation and carbon deferral one at a time;
  - sensitivity analysis on the main parameters (load, cheater share, sampling floor).
- [ ] RQ2's waiting cost, measured (with and without the shield).
- [ ] No number appears without its provenance tag. Simulated results are always labelled.
- [ ] Laptop: heavy re-runs go to CI or B's PC, not the owner's laptop.

## 15. Proving the four objectives (point 20; image 2: Fair Scheduling, Rules Checked, Billing Verified, Misuse Detected) · P0

- [ ] A **"Four objectives" page**. Per objective:
  - the claim;
  - the live demo (one button, preloaded);
  - the metric and its baseline;
  - our result, with a confidence interval where it exists;
  - the automated test that proves it;
  - the honest limit.

| Objective | Live proof | Metric vs baseline |
|---|---|---|
| Fair scheduling | KAI queue tree: borrow then reclaim | Jain fairness, wait p95, computing utilisation vs FIFO/static quotas |
| Rules checked | Refused request with the automaton path | 0 unsafe admitted vs occurrence checks (72/72 traces), plus the wait cost |
| Billing verified | Interval-by-interval work bill; fake work not paid | Share of billing paid for fake work: 29.7 % → 0.29 % (the paper's twin result; to be re-checked) |
| Misuse detected | Live collusion alert; ring; hoarding | F1 0.91 vs threshold 0.63 (to be re-checked with confidence intervals) |

- [ ] An end-to-end acceptance test per column, in CI.

## 16. Billing by work actually done (point 13) · P1 (changes money logic)

- [ ] Per verified interval: **charge = rate × GPU units × (verified work in the interval ÷ reference work per interval for that GPU class)**, capped at the time-based price.
  - Work comes from the L5 receipts' progress (steps × FLOPs per step from the template), cross-checked against telemetry (L3/L4).
  - For workloads that report no progress, fall back to utilisation-weighted time, and say so on the bill.
- [ ] The bill shows both the time-based and the work-based amounts, and why they differ (for example a throttled or idle GPU).
- [ ] The ledger still sums to zero; the holds still cover the maximum. Tests cover a slow GPU, an idle GPU, a fake progress claim and agreement-pinned prices.
- [ ] It sits behind a setting until the owner approves switching the default.

## 17. Policy → automata: visible and research-backed (point 16) · P0 visual, P1 robustness

- [ ] A pipeline view for each sentence:
  1. the sentence;
  2. the matched specification pattern (Dwyer et al. ICSE 1999);
  3. the LTLf formula (De Giacomo & Vardi IJCAI 2013);
  4. a **drawn DFA**;
  5. "Step a trace": feed events and watch the state change until it accepts or is violated.
- [ ] Robustness, each with its own test set and reported numbers:
  - paraphrase, negation, units and time-window tests;
  - an equivalence check of each compiled DFA against a hand-written reference;
  - a check that unsupported sentences are *rejected, never guessed*.
- [ ] More pattern types where the PPT's 8 leave gaps, for example "within N hours after" and quotas per time window.
- [ ] Citations on the page: runtime verification (Bauer et al. 2011), edit automata and enforcement (Ligatti et al. 2005; Falcone et al. 2012), shielding (Alshiekh et al. 2018).

## 18. A more novel SDG 9 angle (point 6) · P1

Proposed, not yet agreed; the owner chooses:
1. **Verified SDG 9 impact ledger** (recommended; it builds on our own verification core). SDG indicators computed *only* from verified, hash-chained records, exported as an audit-grade report:
   - **9.1, equitable access:** verified GPU-hours delivered to students without GPUs, with a Gini/Lorenz curve of access across students.
   - **9.4, resource efficiency:** idle GPU-hours reclaimed, kWh and CO₂ avoided.
   - **9.5, research:** research jobs enabled, and their reproducibility.

   This is novel because most SDG reporting is self-reported, while this is verified.
2. **Federation across sites:** two homes or colleges sharing GPUs over a private network, already shown with A's GPU. Measure what a second site adds.
3. **Need-aware fair share:** a queue weight that gives priority to members without their own GPU, measured by the access Gini before and after.

## 19. Teammate B's work in the results, and using each other's GPUs (point 21) · P0 S1 results tab, P1 doc, P2 S2

- [ ] Results tab: B's S1 (real KAI, 2/20/100 KWOK nodes), the Compose/Helm deployment and the Grafana dashboard. B is credited.
- [ ] B's no-GPU PC as a **CPU impostor**: it tries to enrol as a GPU and is rejected by L2. This is real evidence for "a CPU cannot pass" (P1, once B joins the tailnet).
- [ ] B runs S2 and the heavy re-runs on his PC (16 GB, no GPU needed).
- [ ] A guide, "Using each other's GPUs", for O, A and B:
  - accounts;
  - which pool or node to target;
  - how credits flow between owners;
  - who can see what.

## 20. Tailscale hosting with A, analysed and hardened (point 26) · P0 Origin fix, P1 analysis

- [ ] Allow the configured ts.net origin in the browser write guard. Today the guard is strict to `PACT_URL`, so a browser using the ts.net URL can view but not act. Add an explicit allow-list setting, with tests.
- [ ] A **network panel** per node: Tailscale path (direct or relay), round-trip time, last heartbeat, lease state, and what happens when the laptop sleeps (drain, reclaim, checkpoint).
- [ ] A security note:
  - serve (tailnet only) vs funnel (public);
  - tailnet ACLs that let A reach only port 443;
  - enrolment token handling;
  - agents pull work, so no inbound ports.
- [ ] A measured analysis: latency and its effect on the L2 deadline margin (A's 115 ms vs the 589 ms deadline over the network), heartbeat loss and recovery time.

## 21. Accessibility and looks (point 27) · P1

- [ ] An axe audit with B's Playwright suite on every page. Fix contrast, focus order, labels and chart text alternatives.
- [ ] Keyboard paths and reduced motion.
- [ ] A consistent visual system: spacing, type scale, provenance chips and colour meaning (verified, suspect, failed).
- [ ] Charts follow one style; every chart gets a `Plain` caption.
- [ ] Check the layouts at projector resolution (1280×720) and on mobile.

## 22. Paper and journal (noted) · P2

- [ ] FGCS (Elsevier) target, saved in memory. After the hackathon:
  - retitle to match the abstract;
  - Elsevier format;
  - results only from the registry;
  - real two-GPU evidence.

---

## 23. The "3D digital twin": verify it, and do it properly (teacher's question, added 17 Dec) · P0

What actually exists today, checked in the code:
- **There is no 3D view anywhere in the console.** No three.js, WebGL or 3D library is installed, and no page draws one.
- The digital twin (`platform/twin/`, page `#/platform/twin`) is a discrete-event *simulation*. It replays the Alibaba openb trace, or our own fleet, through scheduling-policy variants. It shows its results as tables and charts.
- The Control room's fleet map is 2D tiles.

If a teacher was shown a "3D twin", it was not this code. Say so plainly at the evaluation.

Checklist:
- [ ] **Verify the twin works as intended**, with tests and a report (`reports/twin-validation/`):
  - **Conservation:** every trace job is accounted for exactly once (completed, running, waiting or rejected), and no GPU is over-allocated in any time step.
  - **Determinism:** the same seed gives the same result; a different seed gives a different but statistically consistent one.
  - **Sanity cases with known answers:** an empty cluster has zero wait; doubling capacity at a fixed load lowers the wait; at 0 % load nothing waits; quota reclaim lowers the inference p95 wait, as claimed.
  - **Trace fidelity:** the replayed job mix matches the openb file (GPU counts, fractions, QoS shares, duration distribution) to within stated tolerances.
  - **Against reality:**
    - Against real KAI: B's S1 replays on the same trace slice, comparing allocation, wait p50/p95 and completions (this is S2 / RQ5).
    - Against real GPUs: short trace jobs run on the RTX 4050 and GTX 1650, comparing predicted and measured durations and power, with the twin using the calibrated profiles from §1.
  - Report every error honestly, including where the twin is wrong.
- [ ] **Build a real 3D twin view** (`#/platform/twin3d`), a light dependency (three.js via @react-three/fiber, or a CSS/SVG isometric view if the bundle cost is too high):
  - Racks, nodes and GPUs laid out by pool. Each GPU is coloured by state (idle, busy, borrowed, reclaimed, suspect, unhealthy) and sized by its share.
  - Real GPUs are marked as real. Simulated ones are labelled "calibrated simulation".
  - **Live mode** follows the platform's current fleet. **Replay mode** scrubs a twin run on a time slider, showing jobs arriving, queueing, being placed, borrowing and being reclaimed, with queue bars per project.
  - Click a GPU for its metrics, current job, health, trust and the "why placed here" explanation.
  - A "How to read this" guide; a plain-words caption on every view; keyboard access; a 2D fallback for accessibility and slow laptops.
  - It must be correct: the 3D scene renders the *same* data as the tables, and a test checks that the counts match.

## Order of work

**Tonight (P0), on the demo path first:**
1. §3 defaults and scenarios
2. §10 CLI admin-only
3. §20 Origin fix
4. §6 reputation page
5. §7 queue tree
6. §17 DFA view
7. §5 live collusion
8. §8 carbon framework page
9. §15 four-objectives page
10. §19 S1 results tab
11. §14 registry
12. §1 calibration v1
13. §4 XAI kit on these pages

**Tomorrow morning (P1):**
- §16 work-based billing (behind a setting)
- §8 scheduler deferral
- §11 GPU wall and parity
- §13 load mix and pinning, plus the A runs
- §9 IIT
- §12 comparison page
- §18 SDG ledger
- §21 accessibility
- §2 updated deck

**After the hackathon (P2):**
- multi-seed statistics
- S2
- thermal-aware L1
- near-neighbour challenge
- control-loop batching
- the paper

The workstreams touch separate files (backend calibration; frontend lab pages; scheduler and billing). After approval they can run in **parallel sessions**, one per workstream, to fit the time. Tests run in CI, not on the owner's laptop.

## Honest limits up front

- **Not everything fits by 9:30 tomorrow.** P0 covers what evaluators will see. Sections 16 (billing) and 8 (scheduler deferral) change core logic and need care.
- **Simulated stays simulated.** Calibration makes simulated GPUs *justified* (fitted to real data, with a validation error), not real.
- **Laptop GPUs may not allow power capping or report every DCGM field.** We report what the hardware gives and say what's missing.
- **The CEA India grid factor and some citations' details** must be checked against the source before they go into the paper.

## Decisions (17 Dec)

The owner approved P0 for tonight, with parallel sessions, and added §23. The other decisions use the recommended defaults
until the owner says otherwise:
- billing by work stays behind a setting;
- SDG 9 option 1;
- no 3 GB download;
- the A runs happen when A is online.

## Decisions originally asked

1. Approve P0 for tonight as listed, and parallel sessions for it.
2. Work-based billing: build it behind a setting, then switch the default only after you see it (recommended)?
3. SDG 9 novelty: option 1, the verified impact ledger (recommended), and/or options 2 and 3.
4. Allow the 3 GB Alibaba v2026 `server_hourly` download for real fleet utilisation and power? CLAUDE.md says no huge datasets; it is optional.
5. Is A available tomorrow morning for the two-GPU and load-mix runs?
