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
| Plan, shared explainability kit (`frontend/src/help/xai.tsx`) | `sasha/el-p0-core`, PR #16 | Pushed, CI passed. **Waiting for the owner to approve the merge** (the agent may not merge it alone) |
| CLI for admins only; Tailscale origin allowed for browser writes; results registry; "Four objectives and results" page | same branch, later commits on PR #16 | Pushed with this file; CI runs on the PR |
| KAI queue tree + scheduling-cycle log, policy → DFA view, reputation page (plan §6, §7, §17) | session "governance-visuals", its own branch and PR | In progress |
| Live collusion watch with a preloaded colluding pair (§5) | session "live-collusion", own PR | In progress |
| Simulated GPUs calibrated to our real telemetry + carbon framework and carbon-aware scheduling (§1, §8) | session "calibration-carbon", own PR | In progress |
| Digital twin verification + a real 3D twin view (§23) | session "twin-3d", own PR | In progress |

See all open PRs with `gh pr list --repo afkscoped/Pact-Compute`. **Always pass `--repo afkscoped/Pact-Compute`**; gh otherwise defaults to the fork.

When a PR is green, review it, merge it, then `git pull` on `main`. Expect small conflicts in `frontend/src/workspaces.ts`, `main.tsx`, `help/content.ts` and `tests/v2_policy.py`: every PR adds nav entries, routes and help text. **Keep both sides.**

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
- **Finding from the registry; fix the paper and deck.**
  - The paper's "quota reclaim cut the inference p95 wait by 71 %" is the ratio of the seed means.
  - The mean of the per-seed changes is about −57 %, with a 95 % interval of −77 % to −36 % over 5 seeds.
  - Quote both, or the per-seed mean with its interval.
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
   - Same small openb slice and node count through the twin (`platform/twin`) and through your KAI-on-KWOK setup (`reports/s1`).
   - Report the agreement: placements, allocation, wait p50/p95, completions.
   - Add the numbers to the results registry (`pact-compute/backend/pact/platform/evidence.py`, a new `*_entries()` function plus a test).
2. **Heavier re-runs with more seeds** (§14): the twin configs in `paper/run_twin.py` with ≥20 seeds, and `python -m pact.campus.run_study --offline`. Commit the result files so the registry picks them up. Your PC, not the owner's laptop.
3. **Accessibility and look** (§21): run your Playwright + axe suite on every page, including the new ones (`#/lab/evidence` and the pages from the four sessions once merged). Fix contrast, focus and labels.
4. **Deck fixes** (§2):
   - slide 5: add question 4, "Is anyone misusing the credits?";
   - slide 28: refresh the test counts from CI;
   - slides 31 and 32: the reclaim figure is −71 % pooled / −57 % per-seed mean (see section 2);
   - say plainly that the twin is a 2D simulation unless the 3D view PR is merged.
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
  - updated deck: slide 5 is missing question 4, slide 28's test counts, the 71 % wording (§2).
- **P0, partly done:** the launcher now adds default scenarios once (`add_demo_scenarios` in `scripts/demo.py`, marker `demo-scenarios.json`):
  - a digital-twin run on the **real Alibaba openb trace** with recorded NESO data, comparing reclaim on/off, 2 of 8 cheating nodes with and without verification, and carbon-aware waiting;
  - two preloaded rules: "each workload may use at most 4 gpus" (submit 6 to see a refusal) and "no new work on gpus hotter than 85 c".

  Still open: "Load demo scenario" buttons on each page (each session adds its own), and a demo producer account `nithesh` owning A's GPU.
- **P2:** multi-seed statistics for every result; S2 (embedded vs real KAI, Sashank's PC); near-neighbour GPU challenge; control-loop batching; the FGCS paper.

## 5. Rules (same as always)

- Read `CLAUDE.md`. Work on your own branch from `main`; never push to `main` and never force-push.
- Never commit `.env`, `.local/`, passwords or enrolment tokens.
- Label simulated numbers as simulated. Put new headline numbers into the registry (`platform/evidence.py`), not into page text.
- The owner's laptop is low on resources: run heavy jobs on your machine, and let CI run the full suite.
