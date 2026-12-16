# Teammate B: you go FIRST now (16 December 2026)

Written by the repo owner. **This file overrides the order in `HANDOFF_TEAMMATE_B.md`.** That file is still your
full task spec (designs, tests, checklist). Read this first. Section 2 lists the files to read; section 3 is the
prompt for your coding agent.

## 1. Message from the owner

Teammate A can't work on the project right now, so you start now instead of waiting for them.

1. **You don't need to wait for A's pull request.** Your handoff says "start after batch 2 is merged". It is: A's
   batch-2 code, the owner's review fixes and R5 are all in `main` (commit `91ce111` or later). Create your branch
   from the current `main` and start coding.
2. **What still waits for A:** only the **two-node L6 check** (your handoff §2.4). It needs A's Tailscale network
   and A's GPU online at the same time as yours. It moves to the **end** of your batch. If A is still away when the
   rest is done, open your PR without it and write "two-node L6 check: blocked, waiting for Teammate A". You'll do
   it with A later as a small follow-up.
3. **Your new order:**

   | # | Task | Needs |
   |---|---|---|
   | 1 | Setup + green baseline (handoff §1) | Nothing |
   | 2 | **R1 (your node), local only**: link your GPU to a server on your own PC (handoff §2.1–2.3) | Your GPU; CUDA PyTorch (~3 GB, your call) |
   | 3 | **H3** `docker compose up` (API + PostgreSQL + optional MinIO) | Docker Desktop |
   | 4 | **H6 live**: Prometheus + Grafana against the platform | Docker |
   | 5 | **U4** Cluster builder page | Docker dev cluster |
   | 6 | **U6** Playwright flow per role + axe + help rewrite | Installed Edge |
   | 7 | **H7** Helm chart | Docker dev cluster |
   | 8 | **S1** openb replay into KWOK (100–500 fake nodes) through KAI | Docker dev cluster |
   | 9 | **S2** Embedded twin vs real KAI: results table | Docker dev cluster |
   | 10 | **Two-node L6 check** (handoff §2.4), when A is back | A's tailnet invite + join token, A's GPU online |

4. **Don't change A's open areas.** A will come back to finish R1 (resnet, reclaim), R2 (catalogue and
   fingerprint centroids from real measurements), the R3 two-GPU check and the G1/G2/G3 manual checks. To avoid
   merge conflicts, **read but don't change**: `platform/agent/`, `platform/verification.py`,
   `platform/reexecution.py`, `platform/metering.py`, the templates and `perf_estimate` in `platform/catalog.py`,
   `scripts/measure_templates.py`, `scripts/verifier_eval.py`, `reports/real-gpu/`, `reports/verifier-eval/`.
   If one of them blocks you, tell the owner first.
5. **Baseline on current `main`** (CI, Python 3.12): **700 passed, 10 skipped, 0 failed** backend; 57 frontend
   tests; the frontend build is clean. With torch installed you get 701 / 9. If you get something else on a clean
   `main`, stop and tell the owner.
6. **Merging.** The owner reviews and merges your PR as soon as it's ready, without waiting for A. A then pulls
   `main` (with your work) when they're back. Never merge it yourself and never push to `main`.
7. Everything else in `HANDOFF_TEAMMATE_B.md` still holds: the decisions already made (compose profiles, loopback
   ports, Helm with one controller replica, Playwright on Edge, axe tags, start S1 at 100 nodes), the secrets rules
   and the §10 checklist.

## 2. Files to read properly

All paths from the repo root, on the current `main`.

**Instructions (read all):**

| File | Why |
|---|---|
| `TEAMMATE_B_START.md` (this file) | The new order and what waits for A |
| `HANDOFF_TEAMMATE_B.md` | Your full task spec: designs per task, tests, §10 checklist, §11 hand-back |
| `CLAUDE.md` | Project rules and the Windows commands that work |
| `TEAM_HANDOFF.md` | How the team and GPUs fit together; §3 lists the credentials your compose/Helm files take as variables |

**What changed in `main` since your handoff was written (skim):**

| File | Read | Why |
|---|---|---|
| `HANDOFF.md` | §6 progress log, lines dated 13–16 Dec 2026 | What A's batch 2, the review fixes and R5 changed |
| `TEAMMATE_A_FINISH.md` | §1 | What A has done and what is still open (so you don't do it) |
| `HANDOFF_TEAMMATE_A.md` | §5 (R3 design) | How L6 should behave, for your step 10 |
| `pact-compute/deploy/agent/README.md` | "Verification and health on real GPUs (batch 2)" | Agent needs for your local GPU (step 2) |

**Per task, then read the code your handoff's START HERE table (row 11) names:**

| Task | Main files |
|---|---|
| R1 local | `pact-compute/deploy/agent/README.md`, `scripts/pact-agent.ps1`, `platform/agent/__main__.py` (read only) |
| H3 | root `Dockerfile`, `deploy/entrypoint.sh`, `DEPLOYMENT.md`, `BACKUP_RESTORE.md`; new `docker-compose.yml` + `deploy/compose.env.example` |
| H6 live | `pact-compute/deploy/monitoring/` (README, `prometheus.yml`, `grafana-pact-gpus.json`), `tests/test_monitoring_assets.py` |
| U4 | `frontend/src/control.tsx`, `workspaces.ts`, `main.tsx`, `ui/kit.tsx`, `v2.ts`, `help/content.ts`; backend `platform/api.py` (k8s, nodes, settings, queue routes), `platform/k8s/manifests.py`, `platform/catalog.py` (MIG profiles, read only); `tests/v2_policy.py` |
| U6 | `frontend/playwright.config.ts`, `frontend/e2e/roles.spec.ts`, `frontend/test/workspaces.test.ts`, `help/content.ts` |
| H7 | root `Dockerfile`, `deploy/entrypoint.sh`, `pact-compute/deploy/k8s/README.md`, `deploy/k8s/dev-cluster.ps1`; new `deploy/helm/` |
| S1, S2 | `pact-compute/deploy/k8s/README.md`, `dev-cluster.ps1`, `platform/twin/traces.py`, `scripts/platform_demo.py`, `PACT-Compute-data-preflight/` (never re-save) |

## 3. Prompt for your coding agent

Paste everything between the lines as the first message, from the repository root (for example `C:\pf`), after
you have pulled `main` and created your branch. Fill in the `<...>` fields. If the agent's context fills up, start a
new session with the same prompt plus "continue from the progress log".

---

You are a senior engineer on PACT-Compute, a student team's admin-operated GPU allocation platform modelled on NVIDIA Run:ai (FastAPI + SQLAlchemy/Alembic backend under `pact-compute/backend/pact/`, v2 platform in `pact-compute/backend/pact/platform/`, React + TypeScript + Tailwind console in `pact-compute/frontend/`, pytest in `pact-compute/tests/`, Docker/Kubernetes assets in `Dockerfile`, `deploy/` and `pact-compute/deploy/`). I am `<your name>`, "Teammate B". I have a real NVIDIA GPU (`<GPU model, VRAM, OS>`) and Docker Desktop.

**Situation:** Teammate A is unavailable for now, so I go FIRST. A's batch 2 (real GPUs, G1–G3, L6 re-execution), the owner's review fixes and R5 are already merged in `main`. `TEAMMATE_B_START.md` overrides the task order in `HANDOFF_TEAMMATE_B.md`.

My batch, in this order: (1) setup and green baseline, (2) link my real GPU to a server on my own PC (handoff §2.1–2.3, local only), (3) H3 docker compose (API + PostgreSQL + optional MinIO), (4) H6 run Prometheus + Grafana live, (5) U4 cluster builder page, (6) U6 Playwright flow per role + axe + help rewrite, (7) H7 Helm chart, (8) S1 openb replay into KWOK at 100–500 fake nodes through KAI, (9) S2 embedded twin vs real KAI results table, (10) the two-node L6 check with Teammate A's node (handoff §2.4), ONLY when A is back. If A is still away, skip it and list it as blocked in the PR.

**Read first, before writing code:** `TEAMMATE_B_START.md` (all), then `HANDOFF_TEAMMATE_B.md` (all of it: my task spec; follow its agreed designs, its "Questions you might have" answers and its brief table, except where `TEAMMATE_B_START.md` changes the order or the waiting rule), then the files in `TEAMMATE_B_START.md` §2 and the code in the handoff's START HERE table, reading only the parts named. Then tell me in a few lines: what you understood, the files you will create/change per task, and how you will prove each works. Continue without waiting unless a decision is not already made.

**Hard rules:**
* Git: `git switch main; git pull`, then work only on branch `<yourname>/batch-3-deploy-ui-sim` created from that `main`. Small commits, clear messages. Never push to `main`, never force-push, never rewrite history, never `git reset --hard` or `git clean`. Push only when I say so.
* Teammate A's open areas, read but don't change: `platform/agent/`, `platform/verification.py`, `platform/reexecution.py`, `platform/metering.py`, templates and `perf_estimate` in `platform/catalog.py`, `scripts/measure_templates.py`, `scripts/verifier_eval.py`, `reports/real-gpu/`, `reports/verifier-eval/`. If one blocks me, stop and tell me.
* Secrets: never print, log, commit or paste values from `.env`, `deploy/compose.env`, `deploy/monitoring/secrets/`, `*.db`, `.local/`, `local-credentials.json`, `market-credentials.json`, `~/.pact-agent*` or kubeconfigs. Don't dump environment variables. Compose files and Helm charts contain **no secret values**: only `${VAR}`, `env_file` or `existingSecret` references; committed examples use `<placeholder>`.
* Database: tests always on SQLite with the URL in the command (`$env:PACT_DATABASE_URL='sqlite:///C:/Users/<me>/pact_test.db'`), never in `.env`. Never touch the Neon PostgreSQL in `.env`. Compose/Helm use their own local PostgreSQL container.
* Docker: Docker Desktop is allowed for this project (compose stack, `deploy/k8s/dev-cluster.ps1`). Don't touch containers, volumes or images the project didn't create. Bind published ports to `127.0.0.1` unless I say otherwise. Ask me before pulls/downloads over ~1 GB in total and before raising Docker Desktop's resource limits.
* No paid services, no system-wide installs (helm/kubectl via the containers/tools the dev-cluster script already uses, Playwright via the installed Edge), no big datasets (only the committed `PACT-Compute-data-preflight/` files; never re-save them).
* Real GPU and real runs: when a step needs my GPU, browser or Docker and you can't run it, give me exact commands, wait for my output, and use only what I report. Never present simulated numbers as measured; KWOK/fake-GPU and twin results are labelled simulated.
* Windows: edit files with your edit tools or Python, never PowerShell `Get-Content`/`Set-Content` (UTF-8 corruption). Shell scripts committed for containers use LF line endings.

**How to work:**
* Baseline first on the clean branch: expect about 700 passed / 10 skipped / 0 failed backend (701 / 9 if torch is installed) and 57 frontend tests. Write down the exact numbers. If tests fail on clean `main`, stop and tell me.
* Smallest correct change following existing patterns; read neighbouring code first. Console work uses the shared kit (`src/ui/kit.tsx`), data layer (`src/v2.ts`), workspaces (`src/workspaces.ts`) and style of `control.tsx`; every new `<Page>`/`<Panel>` title gets help text in `src/help/content.ts`.
* Every behaviour change gets a test; a bug fix a failing test first. New `/api/v2` routes: authorization, audit entry, test, and an entry in `tests/v2_policy.py`. Model changes: a new Alembic migration after the current head (upgrade/downgrade/upgrade clean, `alembic check` clean).
* Deployment assets get static tests (parse YAML: health checks, loopback ports, no secrets, every required variable documented), like `tests/test_monitoring_assets.py`.
* After each task: full backend suite (`$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'; $env:PACT_DATABASE_URL='sqlite:///C:/Users/<me>/pact_test.db'; .\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<me>/pt` from `pact-compute/`), `cd frontend; npm.cmd run build; npm.cmd test` (and `npm.cmd run test:e2e` once U6 exists); passed counts never go down. Tick the task in `HANDOFF.md` §4, add a dated progress-log line in §6 (what changed, how verified with numbers, what is left), update docs the change makes wrong, commit.
* If blocked by something only a person can do (Teammate A's Tailscale invite, join token or node online, an account, a design choice), stop and tell me exactly what is needed, then continue with the next task. No fake data presented as real.
* Decisions the handoff leaves to me (names, speed-up factor, node counts, wording): make them from evidence and log each as a `DECISION (needs review):` line in the HANDOFF.md progress log with the alternative and why. Don't reopen decisions the handoff lists as made; ask me before anything outside them (new backend behaviour beyond U4's small routes, schema changes, non-loopback ports, Docker resource limits, other people's tasks).

**Quality bar:** production grade: clear error messages that say what to do next, authorization everywhere, no silent failures, idempotent controllers and scripts, honest labels, accessible UI (no serious/critical axe violations in dark and light themes), plain-English help.

**When the batch is done (with or without step 10):** give me (1) per task: what changed and how it was verified, (2) test counts before/after incl. e2e, (3) the real-check results and the S2 table, (4) what is not done and why (step 10 if A was away), (5) the exact `git push` command and a ready-to-paste PR title and description (title: `Batch 3: compose, live monitoring, cluster builder, e2e + axe, Helm, S1/S2`).

---
