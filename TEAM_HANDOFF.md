# TEAM_HANDOFF.md — team of three, three real GPUs (12 December 2026)

Branch: `claude/pact-compute-review-redesign-073fb8` (not pushed, not merged).
It contains all of `sasha/batch-1` (fast-forward, 22 commits) plus the console redesign and a new quote endpoint on top.
`HANDOFF.md` stays the long-form log; this file is the short version the three of us work from.

**No secret values are in this file.** Everything below that looks like `<...>` is a placeholder. Real values go in a password manager or a private message, never in git, chat logs, screenshots or issues.

---

## 1. Answers to the teammate's six questions

**1. Migration 0009 on Neon.** **Decision (owner, 12 Dec 2026): the team no longer depends on Neon.** The team hub runs PostgreSQL in Docker Compose on the hub machine (task H3), and every new database is created at the current head by the entrypoint (`alembic upgrade head` at start). So nothing has to be migrated before we deploy.
The existing Neon database (a teammate's, at 0008) is simply left alone. It is only needed if someone wants to keep its old data or run the old deployment against it; in that case, and only then: back it up (`BACKUP_RESTORE.md`) or create a Neon branch, run `alembic upgrade head` on the branch first and check `GET /api/health` shows `"migrations": "current"`, then upgrade the real one. Upgrade only: never downgrade, drop or reset it. Without 0009, console sign-in fails on it (it reads `p_user_profiles` and `p_session_meta`).

**2. Review and merge.** Reviewed. The login fix (`1573385`) is correct and closes a real hole: `/api/v1/session` now goes through `identity.login`, so the 5-failure lock, suspension and MFA apply to the console as well as the CLI, failure counters are committed even when sign-in fails, and a workspace-mismatch 403 rolls the new session back. The rest of the batch (R4, C1–C3, S3, H6, U2/U3/U5, schema check) is merged into this branch and its tests pass. Minor findings, none blocking:
* The budget webhook (`monitoring.notify`) fires inside the write transaction, so in a rare rollback it could announce an alert that was not saved. Fix later: send after commit.
* `inventory.gpu_claims` is recomputed every controller tick over all organisations. Fine at our scale (3 GPUs).
* Sybil detection across organisations is first-come: the first org to enrol a GPU UUID keeps it.
Merge plan: one pull request from this branch to `main` (it already includes `sasha/batch-1`). `sasha/batch-1` can be closed after that.

**3. Hardware.** We have real GPUs now:
* Owner: NVIDIA GeForce RTX 4050 Laptop GPU, 6 GB, driver 610.91, plus Docker Desktop (dev cluster built on 11 Dec).
* The two other teammates each bring one NVIDIA GPU (or we use one server with three GPUs, see section 3).
So R1, R2, G1–G3 can run on the real agent, and H3, H7, S1, S2 can run on Docker Desktop's dev cluster (`deploy/k8s/dev-cluster.ps1`). Installing CUDA PyTorch, starting Docker or pulling images is done by the person who owns the machine, on their own go.

**4. Hosting (H1, H2, H5).**
* H1: PostgreSQL 16 in Docker Compose on the hub (Teammate B builds the compose file in H3; the owner runs it). No outside account. Backups: nightly `pg_dump` to a second disk or cloud drive (H4, owner). A free Neon project is an **optional** alternative if we later want the data off the hub machine; then only `PACT_DATABASE_URL` and `PACT_DB_TLS=1` change.
* H2: the Tailscale tailnet (free, up to 3 users) is created and administered by **Teammate A**, whose PC is the interim shared server during batch 2. Permanent host = one always-on machine (the GPU server, or a spare PC) on that tailnet, set up by the owner. Fallback: an Oracle Cloud Always Free ARM VM for the API only, GPUs stay on our machines. No paid resources.
* H5: one GitHub OAuth app (free) owned by the repo owner, once OIDC sign-in is built. Until then: username + password + MFA.

**5. Design decisions.** U1 (the visual direction) is agreed and implemented on this branch: plan v3 section 4 — dark-first, one cool-blue accent, workspaces by role, live everywhere. U2, U3 and U5 are largely done on top of it (section 2). U4 (cluster builder) and U6 (Playwright + axe + help rewrite) build on the same kit (`frontend/src/ui/kit.tsx`), no further design round needed. R3 protocol decision: spot re-execution reuses the existing agent sync channel — the controller creates a normal workload of kind `verification` (same template, parameters and seed, `reexecution_of` = the original) that the scheduler must place on a *different* node and that the agent starts with the usual `start` command; the server compares the two results with a tolerance (float results differ across GPU models); a mismatch opens a dispute, lowers the node's reputation and raises an integrity finding. No new transport. Full design: `HANDOFF_TEAMMATE_A.md` section 5.

**6. Who does what.** Owner did U1/U2/U3/U5 on this branch and takes **R5, G4, H4**, plus the merge and hosting. Proposed split for the rest in section 5.

---

## 2. What is on this branch

### From `sasha/batch-1` (all kept)
Login parity fix · R4 sybil detection · C3 budget forecast + 50/80/100 % alerts + Discord-ready webhook · C2 live NESO carbon (`GET /api/v2/carbon`) · C1 live event stream (`GET /api/v2/stream`) · S3 carbon-aware twin · H6 Prometheus/Grafana assets · schema check (`/api/health` → `migrations`) · U2 metering lines · U3 per-person page · U5 connect-a-GPU status.

### New here
* **`POST /api/v2/workloads/estimate`** (`platform/allocation.py: estimate`): a read-only quote for a request — cost per hour (in-quota and borrowed), maximum cost, whether the project can afford it, how many suitable GPUs exist, how many requests are ahead, and an outlook: `now`, `queued` or `no_capacity` with a specific reason (too little memory, no MIG- or sharing-capable GPU, too few GPUs). Writes nothing. Tests: `tests/test_platform_estimate.py`; listed in `tests/v2_policy.py`.
* **Console redesign** (frontend only; old routes still work):
  * Four role workspaces (`frontend/src/workspaces.ts`): **Compute** (researchers), **Machines** (GPU owners), **Control** (admins/auditors), **Lab** (everyone). Each role lands on its home; `/overview` keeps the classic page.
  * `compute.tsx`: My compute (running/waiting work with progress rings, credits by project, spending now) and a 4-step **Request a GPU** wizard with the live quote.
  * `machines.tsx`: My GPUs (machine cards, per-GPU sparkline, trust, earnings, failing checks) and a copy-paste **Connect a GPU** guide.
  * `control.tsx`: **Control room** (fleet map coloured by load, waiting work, queue tree with quota/borrowing bars, alerts, budgets at risk) and **Allocation timeline** (6 h – 7 days).
  * `lab.tsx`: research area cards and **Energy and carbon**.
  * Live ticker in the header (from the SSE stream, `live.ts: onNotice`), new tokens in `style.css`, shared components in `ui/kit.tsx`, shared data layer in `v2.ts`.
  * Help text for every new page/panel (`help/content.ts`, enforced by the help coverage test).

### Still to do in the redesign
* Verification chips L1–L5 on job and GPU cards; an entity side drawer (click a GPU/job anywhere → details).
* U4 cluster builder; U6 Playwright + axe accessibility run and help rewrite.
* An error boundary around lazy pages: after a rebuild, an open tab can show a blank page ("Failed to fetch dynamically imported module") until reloaded.

### Tests (12 Dec 2026, isolated SQLite, Python 3.12)
* Frontend: `tsc` clean, build clean, **57 node tests pass** (53 → 57).
* Backend: **647 passed / 9 skipped** (batch-1 baseline: 642 passed / 10 skipped).
* Browser check on a scratch demo (12 simulated GPUs): Control room, Allocation timeline, Request wizard with live quote, live ticker, producer and researcher homes, light theme and 375 px mobile all render correctly.

---

## 3. Running with three teammates and three real GPUs

### Topology
```
                 Tailscale tailnet (private, 3 users)
  ┌──────────────────────────────────────────────────────────┐
  │  Server "pact-hub" (always on)                            │
  │   - PACT API + controller + worker (uvicorn / Docker)     │
  │   - optional Prometheus + Grafana                          │
  │   - PACT_URL = https://pact-hub.<tailnet>.ts.net           │
  └───────────────▲───────────────────────────▲───────────────┘
                  │ HTTPS (agent sync)         │ HTTPS (console, CLI)
   GPU node(s) running `pact-agent run`       3 teammates' browsers / CLI
                  │
   PostgreSQL 16 in Docker Compose on the hub (volume pact-pg; Neon optional)
```
Two shapes, pick one:
* **A. One server with three GPUs** — one node, one agent, three GPUs in one pool (the agent reports every GPU `nvidia-smi` lists). One enrolment token, one node key. The node's owner is whoever administers the box.
* **B. Three machines, one GPU each** — three nodes, three agents, three enrolment tokens, three node keys; each teammate is the producer (owner) of their own node and sees it under *My GPUs*.
The API can run on the GPU server itself (shape A) or on any always-on machine (shape B).

### Credentials: the complete list

Legend — **Who**: who creates it / who holds it. **Where**: where the real value lives.

#### a) Team accounts (outside PACT)
| What | Who | Where | Notes |
|---|---|---|---|
| GitHub repo access (`afkscoped/Pact-Compute`) | Owner invites the two others as collaborators | GitHub | Each uses their own account + 2FA. Feature branches only; `main` protected, PRs reviewed. |
| Tailscale tailnet | **Teammate A** creates it (own account, 2FA), invites the owner and Teammate B, makes the owner a second admin | Tailscale admin console | Each person signs in with their own identity. Tag the hub `tag:pact-hub` and GPU machines `tag:pact-gpu`; ACL: everyone → hub:443, hub ↔ GPU nodes. Device keys expire; re-auth when asked. |
| Hub PostgreSQL password (H1) | Owner generates it | Password manager → `deploy/compose.env` on the hub only | The compose `db` service creates the database with it; it is never exposed outside the hub (no published port). |
| Neon project (optional, only if we move the database off the hub) | Owner | Neon dashboard; connection string in password manager | Not needed now. The teammate's existing Neon database stays untouched. |
| Groq API key (LLM explanations) | One teammate creates it | Password manager → server `.env` only | Free tier. Optional; the app works without it. |
| GitHub OAuth app (H5, later) | Owner | GitHub developer settings; client secret in password manager | Callback `https://pact-hub.<tailnet>.ts.net/...` once OIDC is built. |
| Object storage (optional, artifacts) | Owner | Cloudflare R2 / S3 keys in password manager | Only if `PACT_ARTIFACT_BACKEND=s3`; otherwise artifacts stay on the hub's disk. |
| Discord webhook (budget alerts, optional) | Whoever owns the team Discord | Stored in PACT settings (Control → settings), not in git | Anyone with the URL can post to the channel; treat as a secret. |
| GHCR token (only if we publish images) | Owner | GitHub fine-grained token, `write:packages` | Not needed for the first deployment. |

#### b) Server secrets (`pact-compute/.env` on the hub only)
Generate each random value once with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`
and store it in the password manager. Never commit `.env` (it is gitignored); `.env.example` shows the names.

| Variable | Value | Purpose |
|---|---|---|
| `PACT_URL` | `https://pact-hub.<tailnet>.ts.net` | Public base URL (agents, links, cookies) |
| `PACT_DATABASE_URL` | `postgresql+pg8000://pact:<url-encoded-password>@db:5432/pact` (compose service `db`) | Runtime database |
| `PACT_DB_TLS` | `0` inside the compose network (`1` only with Neon or another remote database) | TLS to the database |
| `PACT_ADMIN_PASSWORD` | random | First admin account's password (change after first sign-in, then enable MFA) |
| `PACT_SIGNING_SECRET` | random | Signs sessions/tokens; rotating it signs everyone out |
| `PACT_RUNNER_TOKEN` | random | Shared secret for the classic GPU runner |
| `PACT_K8S_WEBHOOK_KEY` | random | Only for the Kubernetes backend (H3/H7/S1/S2) |
| `PACT_SECURE_COOKIE` | `1` | Cookies only over HTTPS (Tailscale gives HTTPS via `tailscale serve`) |
| `PACT_RUN_MIGRATIONS` | `1` | The entrypoint runs `alembic upgrade head` at start (safe: upgrade only). Take a `pg_dump` before pulling a new version |
| `PACT_LIVE_CARBON` | `1` (optional) | Fetch live NESO carbon |
| `GROQ_API_KEY`, `GROQ_MODEL` | from (a) | Optional LLM |
| `PACT_ARTIFACT_BACKEND`, `PACT_S3_BUCKET`, `PACT_S3_ENDPOINT_URL`, `PACT_S3_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | from (a) | Only with object storage |

With compose these go in `deploy/compose.env` on the hub (gitignored; `deploy/compose.env.example` lists the names), plus `POSTGRES_USER`, `POSTGRES_PASSWORD` for the `db` service.

#### c) Accounts inside PACT (one per person)
| Person | PACT role(s) | Holds |
|---|---|---|
| Owner | `admin` (org admin) | password + **MFA (TOTP)**; manages members, pools, quotas, budgets, enrolment tokens |
| Teammate A | `producer` + `researcher` (or `admin` if they run the server) | password + MFA; owns their GPU node (shape B) |
| Teammate B | `producer` + `researcher` (or `reviewer`) | password + MFA; owns their GPU node (shape B) |

* Turn on `security.admin_mfa_required` (Control → settings) once the owner has MFA set up: admins without MFA are then blocked at sign-in.
* Sign-in locks after 5 failures; an admin unlocks it. Sessions last `security.session_hours` (default 8).
* **CLI tokens:** each person runs `pact login` on their own machine; this creates a personal API token (`POST /api/v2/me/tokens`, prefix `pact_`) stored in their own `~/.pact-cli`. Revoke from *Profile → tokens* when a laptop is lost. Never share tokens.
* The first admin account comes from `PACT_ADMIN_PASSWORD`; create the other two accounts from the console (Control → people), give each a temporary password and have them change it and enrol MFA at first sign-in.

#### d) Per GPU node
| What | Who | Where |
|---|---|---|
| **Enrolment token** (`enroll_...`, single use) | Admin creates it in *Machines → Connect a GPU* (or `POST /api/v2/nodes/enrollments`) per node | Sent privately to the node owner; useless after enrolment |
| **Node key** (Ed25519, generated by the agent) | The agent creates it on `enroll` | `~/.pact-agent` on the GPU machine (or `PACT_AGENT_HOME`). Never copy it to another machine; back it up only if you want to keep the node's identity |
| Local OS account running the agent | Node owner | A normal user account, not Administrator/root |
| NVIDIA driver + CUDA PyTorch | Node owner installs | System driver; PyTorch in the agent's venv (`cu128` wheel) |

Agent steps on each GPU machine (from `pact-compute/`, Windows shown; `pact-agent.sh` on Linux):
```powershell
nvidia-smi
.\scripts\pact-agent.ps1 doctor
.\scripts\pact-agent.ps1 enroll --server https://pact-hub.<tailnet>.ts.net --token <enrollment-token>
.\scripts\pact-agent.ps1 benchmark
.\scripts\pact-agent.ps1 run
```
`reclaim on` gives the GPU back to its owner (running work is checkpointed or moved).

#### e) Kubernetes path (H3/H7/S1/S2, later)
* A kubeconfig per person for the dev cluster (Docker Desktop's is local to each machine; never commit it).
* `PACT_K8S_WEBHOOK_KEY` shared between the API and the cluster's webhook (from b).

#### f) Monitoring (H6, optional)
* Grafana admin password (random, password manager). Change the default `admin/admin` on first start.
* Prometheus scrapes `/metrics` with an **auditor** PACT API token (read-only role), stored in the Prometheus config on the hub only.

### Rules for all three of us
* One password manager vault (Bitwarden free org, or 1Password) shared by the three of us for: the hub's `compose.env` values (database password included), Groq key, OAuth secret, Grafana password. Personal PACT passwords, MFA seeds, CLI tokens and node keys are **personal** and never go in the shared vault.
* Never paste a secret into git, a PR, an issue, Discord, a screenshot or an AI chat. Use `<placeholder>` in docs.
* Rotate a shared secret when someone leaves or a laptop is lost: `PACT_SIGNING_SECRET` (signs everyone out), the database password, Groq key; revoke that person's PACT account, tokens and Tailscale device.
* The teammate's existing Neon database is not used by the new hub. Leave it alone: no drop, truncate, reset, downgrade or destructive tests; `alembic upgrade head` only after a backup and only if we decide to use it again.

---

## 4. Bring-up checklist (in order)
1. Teammate A: create the Tailscale tailnet and invite the owner and Teammate B (`HANDOFF_TEAMMATE_A.md` 2.4). Owner: invite both to GitHub, generate the hub secrets (section 3b) into the password manager.
2. Hub: install Docker Desktop (or Docker Engine on Linux), clone to a short path, run `powershell -ExecutionPolicy Bypass -File deploy\new-compose-env.ps1` (or copy `deploy/compose.env.example` and fill it from section 3b), then store the values in the password manager. See `deploy/COMPOSE.md`.
3. `docker compose up -d --build` (H3, on branch `sasha/batch-3-deploy-ui-sim` until merged; without it: venv + uvicorn as in `HANDOFF.md` §3.3 with a local PostgreSQL or SQLite). The entrypoint migrates; `GET /api/health` → `migrations: current`.
4. Expose over the tailnet with HTTPS (`tailscale serve`), set `PACT_URL` to that address.
5. Owner signs in, changes the admin password, enrols MFA, creates the two accounts and the pools/projects/quotas, turns on `admin_mfa_required`.
6. For each GPU node: create an enrolment token, send it privately, node owner runs the agent steps (section 3d). Node shows *ready* in the Control room fleet map.
7. Each person: `pact login` for a CLI token; submit a small `gemm-burn` request through *Request a GPU* and watch it run, meter and verify.

## 5. Task split and order (one teammate at a time)
> **Update 16 December 2026: order swapped.** Teammate A is unavailable for now, so **Teammate B goes next**
> ([TEAMMATE_B_START.md](TEAMMATE_B_START.md)). A's batch 2 code is already in `main`; A finishes the rest later
> ([TEAMMATE_A_FINISH.md](TEAMMATE_A_FINISH.md)). The two-node L6 check waits until both are available.

Each teammate has a full, self-contained handoff with GPU-linking steps, per-task designs, test plans and a master prompt for their coding agent:
* **Teammate A goes first — [HANDOFF_TEAMMATE_A.md](HANDOFF_TEAMMATE_A.md):** R1 (link GPU, real runs), TS (team Tailscale tailnet + interim shared server on their PC), G1 per-process accounting, G2 health checks, R3 L6 spot re-execution, R2 real measurements, G3 real fractions. Branch `<name>/batch-2-real-gpu` → PR → owner merges.
* **Teammate B goes second, after A's PR is merged — [HANDOFF_TEAMMATE_B.md](HANDOFF_TEAMMATE_B.md):** link their GPU + the two-node R3 check, H3 compose, H6 live monitoring, U4 cluster builder, U6 Playwright + axe + help, H7 Helm, S1, S2. Branch `<name>/batch-3-deploy-ui-sim` from the updated `main` → PR → owner merges.
* **Owner:** merge this branch first (both batches build on it), R5, G4, H4, hosting H1/H2 (hub + join tokens for both teammates), remaining redesign (verification chips, entity drawer, error boundary), and review/merge both PRs.

Why this order: A changes the agent, verification and templates; B's work (deployment, UI, tests) builds on those, and B's GPU is the second real node A's re-execution needs.

## 6. Open risks (carried over)
* The old Neon database stays at 0008 and must get 0009 if it is ever used again (answer 1).
* `/api/v2/stream` limits 3 streams per person per API process, not across replicas.
* Grants/settings/health-check changes publish no live notices yet; those pages still poll.
* The `events` table grows by one row per 10 s per running workload.
* R4 sybil detection does not cover Kubernetes pools; usage report carbon uses the fixed grid factor.
* The v1/v2 workspace-switch mismatch (HANDOFF.md known issues).
* H6 ran live on 16 Dec 2026 with simulated GPUs only; not yet with a real GPU.
