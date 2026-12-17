# Team handoff: the teachers' changes, 17–18 Dec 2026 (owner, Teammate A Nithesh, Teammate B Sashank)

## Mandatory three-laptop demo gate

Every subsequent handoff must carry this gate forward. Sashank, Nithesh and Sohan each run pact-demo.cmd independently. Follow [DEMO_MASTER_GUIDE.md](DEMO_MASTER_GUIDE.md). Record the revision, UTC interval, hardware, failures and redacted evidence separately per presenter. Shared access is web-only with individual accounts. Keep Nithesh's T07, T10 and T25 validation separate.

- [x] Added isolated local and replay profiles, a shared server profile, private browser join, diagnostics, profile stop and archive reset. Local API smoke on this development machine verified five sign-ins per profile, seven seeded workloads, one proposal and four archive series after restart.
- [ ] Each presenter verifies admin, producer, consumer and reviewer paths, GPU slicing and clustering, billing, verification, research replay and disconnected use.
- [ ] Rehearse host transfer with a single writer and original device identities. Validate eligible local file inference under owner limits. GTX 1650 remains monitor-only.


**17 Dec EL update** — Read [the implementation audit](EL_IMPLEMENTATION_AUDIT.md) before the earlier instructions below. The GPU implementation at f2b4ba7 adds targeted placement, replay tooling, agent measurements and a paced single-card OpenB proxy. Physical replay agreement, simultaneous five-device load and L4 recalibration remain unproven. Owner should reconcile the results registry with the slides. B should supply matched KAI traces and configuration. A should validate telemetry before fitting L4.

Use the [release checks at the top of the upgrade plan](EL_UPGRADE_PLAN.md) for current priorities, hardware limits and evidence requirements. Earlier schedules and slide numbers are historical.

Written by the owner's agent on 17 Dec 2026 (night) so that anyone on the team can carry on if the owner's credits run
out. Section 3 is for Teammate A (has a GPU), section 3b for Teammate B (no NVIDIA GPU). Everyone reads sections 1, 2, 4
and 5.
**Read `EL_UPGRADE_PLAN.md` first.** It has the full list: 23 sections, each with a checklist, a priority and an owner.
This file says what is already done, what is in flight, and what is left, in order.

Evaluations: **18 Dec 9:30 (Eval 2)** and **13:30 (Eval 3)**.

## 1. Where the code is

| Work | Branch / PR | State |
|---|---|---|
**Update 17 Dec, late night: all five PRs below are merged into `main` (at `ef413a0`), each with CI green.**

| Work | PR | State |
|---|---|---|
| Plan, shared explainability kit (`frontend/src/help/xai.tsx`), CLI for admins only, Tailscale origin for browser writes, results registry, "Four objectives and results" page (`#/lab/evidence`) | #16 | Merged |
| KAI queue tree + scheduling-cycle log (`#/platform/scheduler`), policy → DFA view in the policy studio, GPU reputation page (`#/platform/reputation`) (plan §6, §7, §17) | #17 | Merged |
| Live collusion watch with a preloaded colluding pair (`#/lab/collusion`) (§5) | #18 | Merged |
| Digital twin verification + 3D twin view (`#/platform/twin3d`) (§23) | #19 | Merged |
| Simulated GPUs calibrated to our real telemetry, carbon estimation chain, carbon-aware deferral, "Why these simulated numbers" page (`#/lab/calibration`) (§1, §8) | #20 | Merged |

**After `git pull`, run `npm.cmd ci` in `pact-compute/frontend`, then `npm.cmd run build`.** PR #19 added three.js
(`three`, `@react-three/fiber`); without `npm ci` the build fails with "Cannot find module 'three'". three.js loads
only when the 3D page opens: that chunk is about 247 KB gzipped, and the main bundle doesn't include it.
**Restart the demo** after building: the running server doesn't have the new routes.

See all open PRs with `gh pr list --repo afkscoped/Pact-Compute`. **Always pass `--repo afkscoped/Pact-Compute`**; gh otherwise defaults to the fork.

When a PR is green, review it, merge it, then `git pull` on `main`. Expect small conflicts in `frontend/src/workspaces.ts`, `main.tsx`, `lab.tsx`, `help/content.ts`, `platform/api.py`, `platform/evidence.py` and `tests/v2_policy.py`: every PR adds nav entries, routes, registry sources and help text. **Keep both sides.**

### What the four later PRs found (quote these honestly)

- **Reclaim (PR #19, 10 seeds).**
  - The paper's "reclaim cut the inference p95 wait by 71 %" only holds on seeds 1–5.
  - Over 10 seeds it is −31 %, and the 95 % interval (−65 % to +13 %) includes zero.
  - Counting jobs that never started, it is −47 % (−66 % to −29 %), lower in all 10 seeds.
  - **Quote about −45 % with that interval**, not 71 %. Registry ids: `twinval-reclaim-*`.
- **Twin vs real KAI (PR #19, offline, against Sashank's `reports/s1` runs).**
  - Allocation is within 1 point at 20 and 100 nodes, and 8 points off at 2 nodes.
  - p95 wait is within −20 % to +10 %, and 83–87 % of jobs end the same way.
  - Median wait is about 2× KAI's, because the twin schedules every 30 s and KAI about every second.
  - Evictions are fewer, because the twin has no bin-packing consolidation.
- **Twin checks (PR #19).**
  - Conservation, determinism and known-answer cases pass.
  - Two twin bugs were fixed: lost jobs in the summary, and borrowed work not marked for reclaim.
  - Trace durations fail a strict test (median 10 % longer), and arrivals are compressed 45–71×.
- **Collusion watch (PR #18, seed 1).**
  - The scripted reward-punishment pair is confirmed at hour 43 and opens Integrity finding #1.
  - The competitive producer is never flagged.
  - The price threshold raises 189 / 96 false-alarm producer-hours on scarcity / follower pricing; our motif test raises 0.
  - **Our Q-learners raise prices but do not learn punishment** (best motif score 0.38, rule needs 0.5). Never claim they learn collusion.
- **Reputation (PR #17).** A new GPU cheating on 30 % of jobs is caught within 10 jobs 80 % of the time with adaptive checking, against 58 % at the same fixed check budget (1000 seeded trials). After 120 clean jobs the check rate falls to 0.20, which is the weak spot.
- **Policy compiler (PR #17), behaviour change.** It now refuses sentences that lift a rule ("not limited", "unlimited", "no cap"). Before, "sessions are not limited to 4 hours" compiled as a 4-hour limit.
- **Calibration (PR #20).**
  - The data is thin: 10 s averages, idle and light load on the RTX 4050, idle plus one 6-minute burn on the GTX 1650. No ResNet/BERT telemetry exists.
  - Leave-one-GPU-out power MAPE is 196 % / 51 % (old hand-set model: 411 % / 189 %). The large percentages come from 2–3 W idle readings.
  - Held-out burn runs: power within 15.7 % (old model 223 %).
  - Training/inference profiles are labelled "one measured value" or "modelled".
- **Carbon-aware deferral (PR #20, 20 seeds, openb, recorded NESO).**
  - Saves 4.65 % of job CO₂ (95 % CI 3.6–5.8 %).
  - p95 start delay for batch/training rises from 2.75 h to 6.8 h.
  - **Deadline misses double (5.8 % → 12.3 %)**, because deferred jobs pile into the same clean slot. Spreading them is the open next step.
- **Credits page bug, fixed while merging PR #20.** The workspace "treasury" showed a v2 project wallet once any project had credits. It now picks the real treasury (`credits.workspace`, test in `tests/test_credits.py`).

## 2. What changed tonight (PR #16), and why

- **CLI for administrators only** (a teachers' requirement).
  - Non-admins can no longer create write-scoped API tokens. They get `403 cli_admin_only` and still get read-only tokens for dashboards.
  - `pact login` refuses a non-admin with a pointer to the web console.
  - Files: `platform/identity.py` `create_token`, `platform/cli.py` `cmd_login`.
  - Tests: `tests/test_cli_admin_only.py`, updated `tests/test_platform_auditor.py`.
- **Tailscale.**
  - The browser guard rejected changes made from `https://<laptop>.<tailnet>.ts.net`, so visitors could only view.
  - New setting `PACT_EXTRA_ORIGINS` (exact origins, comma-separated) in `config.py` and `api.py`.
  - `scripts/demo.py` adds this machine's ts.net address automatically when Tailscale is connected.
  - Test: `tests/test_extra_origins.py`.
- **Results registry** (`platform/evidence.py`, `GET /api/v2/results/registry`).
  - Every headline number is read from a committed result file, with its SHA-256, the command that made it, its provenance and a 95 % bootstrap interval where seeds exist.
  - Sources: `reports/s1/*.json` (Sashank's real-KAI replays), `reports/verifier-eval/…json`, `reports/real-gpu/gtx-1650-2026-12-13.json` (your runs), `paper/data/twin_results.json` and `reports/campus/PACT_CAMPUS_RESULTS.md`.
  - Test: `tests/test_results_registry.py`.
- **Finding from the registry; fix the paper and deck.** (Superseded by the 10-seed check in section 1: quote about −45 %.)
  - The paper's "quota reclaim cut the inference p95 wait by 71 %" is the ratio of the seed means.
  - The mean of the per-seed changes is about −57 %, with a 95 % interval of −77 % to −36 % over 5 seeds.
  - Fake-billing share: 29.7 % → 0.29 % (confirmed). Collusion F1: 0.909 vs 0.625 for the threshold (confirmed).
- **"Four objectives and results" page** (`frontend/src/evidence.tsx`, route `#/lab/evidence`, in the Lab menu). For each objective, matching slide 8 of the deck (Fair scheduling, Rules checked, Billing verified, Misuse detected):
  - the question it answers and how PACT does it;
  - a verdict written from the numbers;
  - links to the live demo;
  - the test files that prove it;
  - the honest limit and citations;
  - every registry number with "Reproduce this result".

  Then energy/carbon, scale on the real KAI scheduler (Sashank) and your real GPU runs.
- **Shared XAI kit** (`frontend/src/help/xai.tsx`): `ProvenanceChip`, `WhyPanel`, `Formula`, `Verdict`, `Fig`, `NextStep`, `Repro`, `Glossary` and `Cite`. Use it on every new page, with `help/kit.tsx` (Plain English switch, page guide, `Term`, `Info`, `Th`).

## 3. Teammate A: what only you can do (needs your GTX 1650), in this order

1. **Join the demo again.** The owner starts the demo and runs `tailscale serve --bg 8767`, then you run your agent as before (`TEAMMATE_A_HANDOFF.md`).
   - Note: on the owner's laptop, Tailscale showed "starting / NoState" tonight. Check that `tailscale status` lists both machines before the evaluation.
2. **Two-GPU L6 re-execution check** (plan §13; deck slides 23 and 35).
   - Run a job on the RTX 4050 and re-run it on your GTX 1650, then the other way round. Report the agreement.
   - This closes "L6 across two physical GPUs is pending".
3. **Load mix on real GPUs** (§13): compute-bound gemm-burn, BERT training, bursty inference and idle. Keep the full 1 Hz NVML sheet:
   - utilisation, memory, SM and memory clocks;
   - power and energy;
   - temperature, fan, performance state and throttle reasons;
   - PCIe, XID;
   - TFLOPS / samples per second.

   These traces feed the calibration (§1) and the 3D twin's real-vs-predicted check (§23).
4. **Short Alibaba trace jobs on your GPU** (§23 "against real GPUs"): run about 20 openb jobs scaled to minutes, then compare the twin's predicted durations and power with the measured ones.
5. Your remaining batch tasks from `TEAMMATE_A_HANDOFF.md`: ResNet NaN, R2 centroids (the calibration session refits the L4 centroids; check its PR first), telemetry error noise, thermal-aware L1 (the 57 % false alarms on hot GPUs).

## 3b. Teammate B: RTX 3060 onboarding and parallel EL work

Sashank now has an RTX 3060. Start with [the RTX 3060 handoff](TEAMMATE_B_HANDOFF.md) for private tailnet access, agent enrollment and the five GPU work items. The tasks below can be done while shared GPU access is pending.

Use your own branch from the latest `main` (for example `sashank/el-<task>`), push it, and open a PR. The owner merges
it. Pick from this list; each item touches separate files, so it merges cleanly:

1. **S2, embedded scheduler vs real KAI** (plan §7, §23; RQ5).
   - PR #19 did this offline against your recorded `reports/s1` runs (section 1).
   - Still open: a fresh matched run, with the same openb slice, node count and seed, on both sides, including placements.
   - Add any new numbers to the results registry (`pact-compute/backend/pact/platform/evidence.py`, a new `*_entries()` function plus a test).
2. **Heavier re-runs with more seeds** (§14): the twin configs in `paper/run_twin.py` with ≥20 seeds, and `python -m pact.campus.run_study --offline`. Commit the result files so the registry picks them up. Your PC, not the owner's laptop.
3. **Accessibility and look** (§21): run your Playwright + axe suite on every page, including the new ones (`#/lab/evidence` and the pages from the four sessions once merged). Fix contrast, focus and labels.
4. **Deck fixes** (§2):
   - slide 5: add question 4, "Is anyone misusing the credits?";
   - slide 28: refresh the test counts from CI;
   - slides 31 and 32: replace the −71 % reclaim figure with about −45 % (10 seeds, section 1);
   - the 3D twin view is merged (`#/platform/twin3d`), so screenshot it; also add the twin-vs-KAI agreement and the carbon deadline-miss trade-off.
5. **CPU-impostor demo** (§19), once you join the tailnet: enrol your no-GPU PC as a "GPU" and show L2 rejecting it. This is real evidence that a CPU cannot pass.
6. **Defaults and demo scenarios** (§3), if nobody has done them yet: prefilled forms and "Load demo scenario" buttons, seeded by `scripts/demo.py`.

You can run everything with `run-demo.cmd -NoGpu` (see `TEAMMATE_B_DEMO.md`). Features that need a real GPU (L6 across two GPUs, real telemetry) won't show on your PC; that's expected.

## 4. Left to do after the sessions finish (plan priorities)

- **P1, before 13:30:**
  - work-based billing behind a setting (§16);
  - admin GPU wall and Run:ai/Nagios/DCGM parity audit (§11);
  - node pinning in the wizard (§13);
  - IIT facilities as node models plus an SDG 9.1 analysis (§9);
  - "How PACT compares" page with cited baselines (§12);
  - verified SDG 9 impact ledger (§18);
  - accessibility pass (§21);
  - updated deck: slide 5 is missing question 4, slide 28's test counts, the 71 % wording (§2);
  - carbon: spread deferred jobs over several clean slots so deadline misses don't double;
  - calibration: real ResNet/BERT telemetry from A's GPU (1 Hz), then refit.
- **P0, partly done:** the launcher now adds default scenarios once (`add_demo_scenarios` in `scripts/demo.py`, marker `demo-scenarios.json`):
  - a digital-twin run on the **real Alibaba openb trace** with recorded NESO data, comparing reclaim on/off, 2 of 8 cheating nodes with and without verification, and carbon-aware waiting;
  - two preloaded rules: "each workload may use at most 4 gpus" (submit 6 to see a refusal) and "no new work on gpus hotter than 85 c".

  The scheduler page (borrow-then-reclaim) and the collusion watch (scripted pair) now start from a preloaded scenario. The reputation page has a seeded honest GPU and a seeded cheating GPU.
  Still open: "Load demo scenario" buttons on the remaining pages, and a demo producer account `nithesh` owning A's GPU.
- **P2:** multi-seed statistics for every result; S2 (embedded vs real KAI, Sashank's PC); near-neighbour GPU challenge; control-loop batching; the FGCS paper.

## 5. Rules (same as always)

- Read `CLAUDE.md`. Work on your own branch from `main`; never push to `main` and never force-push.
- Never commit `.env`, `.local/`, passwords or enrolment tokens.
- Label simulated numbers as simulated. Put new headline numbers into the registry (`platform/evidence.py`), not into page text.
- The owner's laptop is low on resources: run heavy jobs on your machine, and let CI run the full suite.
