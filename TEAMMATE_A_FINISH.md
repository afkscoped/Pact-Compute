# Teammate A — finish batch 2 (15 December 2026)

Written by the repo owner after reviewing commit `de2202e` (branch `TEAMMATE-A`). Read this first, then
`HANDOFF_TEAMMATE_A.md` (your full task spec). Section 2 lists the files to read; section 3 is the prompt for your coding agent.

> **Update 16 December 2026:** you were unavailable, so Teammate B now goes first (`TEAMMATE_B_START.md`). When you
> come back: `git fetch origin` and fast-forward/merge `origin/main` again (it may contain B's batch 3), re-run the
> baseline, then continue below. B leaves your areas (agent, verification, re-execution, metering, catalogue
> templates, measure/eval scripts and their reports) alone. The two-node L6 check (R3) is now done together with B:
> agree a time when both GPUs are on your tailnet server.

## 1. Message from the owner

Good work: G1, G2 and L6 are solid, and the real GTX 1650 runs are exactly what we needed.

1. **Review fixes.** Your commit and the owner's fixes are now in `main` (with the owner's R5 work). Fast-forward
   your branch to `main` before you continue (commands in the prompt). The fixes:
   - L6 disputes: waiving one now refunds the researcher and reverses the payouts (before, it refunded nothing).
     It is also kept apart from the "unverified time" dispute.
   - The third-node tie-break: if the third node agrees with you, the dispute closes and the flag moves to the
     re-run node. It also works now for jobs with no pool.
   - A CRITICAL XID or ECC result from your agent now drains the GPU at once.
   - `health.py` reformatted, and the agent README sections reorganised.

   - A flaky test of yours (`test_agent_sync_process_evidence_controls_interval_status`) now starts on a 10 s
     boundary; it failed about 30 % of runs.

   Tests on `main`: 700 passed, 10 skipped, 0 failed (CI, Python 3.12; 701 / 9 with torch installed).
2. **What is left for you, in order:**
   1. Tailscale Serve and invites.
   2. R1: embeddings or resnet50-train, plus the reclaim test.
   3. R3: the two-GPU check with the owner's RTX 4050.
   4. R2: measurements.
   5. G1/G2/G3 manual checks.
   6. Then ONE pull request into `main`.
3. **Two things to look into:**
   - gemm-burn measured about 0.3 TFLOPS when your passport said 1.55. Find out why before those numbers go in
     the report.
   - The ResNet run hit a non-finite loss. Fix it or explain it.
4. **From the owner, privately (never in git or the group chat):** the email addresses for the Tailscale
   invites. Please make the owner a second admin on the tailnet.
5. **Two-GPU check:** the owner joins your shared server with the RTX 4050. Agree a time window. Send the owner
   the server address, their account and their join token privately, and say when your PC and
   `tailscale serve` will be on.
6. **If the owner can't join before you finish**, open the PR anyway and say in it that the two-GPU check is
   still open. Teammate B does it first in batch 3. Don't wait on it.
7. **Rules:** work on your branch only, no pushes to `main`, and don't merge the PR yourself. The owner reviews
   and merges it. Then send Teammate B the hand-over message (`HANDOFF_TEAMMATE_A.md` section 9).

## 2. Files to read properly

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

## 3. Prompt for your coding agent

Paste everything in the block below as the first message, from the repository root.

```text
You are a senior engineer on PACT-Compute (FastAPI + SQLAlchemy/Alembic backend in pact-compute/backend/pact/, v2 GPU platform in pact-compute/backend/pact/platform/, React + TypeScript console in pact-compute/frontend/, pytest in pact-compute/tests/). I am Teammate A. My GPU: NVIDIA GTX 1650, 4 GB, driver 592.00, native Windows, PyTorch 2.11.0+cu128. Continue and FINISH my batch 2. Do not restart it.

## Read first
1. TEAMMATE_A_FINISH.md (this task) and HANDOFF_TEAMMATE_A.md: my full task spec. Follow its agreed designs and its section 8 checklist.
2. CLAUDE.md: project rules.
3. HANDOFF.md section 4 (rows R1-R3, G1-G3) and the newest lines of section 6 (progress log), including the owner's 2026-12-15 review entry.
4. reports/batch-2/PROGRESS.md and TASK_MATRIX.md: where I stopped.
Then tell me in a few lines what is done, what is left, and the order you will do it in. Continue without waiting.

## Git: get the owner's review fixes first
My work (commit de2202e on origin/TEAMMATE-A) is now in origin/main together with the owner's review fixes and R5.
  git fetch origin
  git switch TEAMMATE-A        (or my local batch-2 branch that tracks it)
  git merge --ff-only origin/main
Then run the baseline. Expected: about 700 passed, 10 skipped, 0 failed (701 / 9 if torch is installed). Frontend: build clean, 57 tests pass. Write my exact numbers down.

## What is left (in this order)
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
6. Finish: the HANDOFF_TEAMMATE_A.md section 8 checklist, then push my branch and open ONE pull request into main titled "Batch 2: real GPUs, G1-G3, R2, R3 (L6 re-execution)". It must include:
   - what each task does;
   - test counts before and after;
   - a table of real-GPU results;
   - what is NOT done and why (e.g. the two-GPU check if the owner could not join);
   - exact steps for the owner to reproduce.
   Then give me the hand-over message for Teammate B (HANDOFF_TEAMMATE_A.md section 9).

## Hard rules
- Git: only my batch-2 branch. Never push to main, never force-push or rewrite history, no `git reset --hard` or `git clean`. Small commits with clear messages. Push only when I say so.
- Secrets: never print, log, commit or paste values from .env, *.db, .local/, ~/.pact-agent* (node keys), join tokens, passwords, tailnet names of other people or email addresses. Use placeholders in docs.
- Database: tests always on SQLite with the URL set in the command ($env:PACT_DATABASE_URL='sqlite:///C:/Users/<me>/pact_test.db', $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', --basetemp=<writable dir>). Never touch the Neon database.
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
```
