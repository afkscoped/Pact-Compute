# PACT-Compute 2.0: audit against the brief, and the plan for everything left

11 December 2026. This plan follows `PACT-Compute_Redesign_Plan.md` (the design) and the platform now in
`pact-compute/backend/pact/platform/`. It answers four questions:

1. Does the build do what the original brief asked?
2. What has to be created (accounts, credentials, infrastructure)?
3. How should the UI be rebuilt?
4. In what order should the rest be done, and by whom?

Status words used below:

* **Done**: works, with a test or a live run.
* **Partial**: works but is smaller than the brief, or is untested in its real setting.
* **Missing**: not built.

---

## 1. What was verified this round

### Live Kubernetes (Docker Desktop only, nothing installed)

`deploy/k8s/dev-cluster.ps1` builds a cluster in about 2 minutes. It runs k3s v1.35.11 in a container, with:

* KAI Scheduler v0.19.2;
* KWOK v0.7.0;
* run-ai fake-gpu-operator 0.2.1;
* the platform's RBAC.

The platform was pointed at the cluster in hybrid mode, and the demo organisation was submitted.

**What the cluster showed, now fixed:**

| Found on the live cluster | Fix |
|---|---|
| Gang jobs got two PodGroups. KAI's pod-grouper overwrote ours. | Jobs carry `kai.scheduler/batch-min-member`. KAI makes exactly one PodGroup. |
| Fractional pods stuck in `BindingError`. | fake-gpu-operator now fakes reservation pods in `kai-resource-reservation`. KAI also needs an empty `gpuFractionRuntimeClassName`. |
| A 4×H100 node appeared with 8 GPUs. | fake-gpu pools are now per node shape. A new `pact k8s gpu-values` command and `GET /api/v2/k8s/fake-gpu-values` regenerate them. |
| Jobs "succeeded" seconds after placement. | KWOK's `pod-complete` stage is removed. The platform ends simulated jobs at their modelled duration, then deletes the Job. |
| Every job was reported on GPU 0 of its node. | The platform numbers GPUs per pod. Fractions KAI packed together (`runai-gpu-group`) share a GPU. Stale conflicting placements are repaired. |
| A pod that was placed but not yet bound said only "waiting for KAI". | New reason `KAI_BINDING` names the nodes and points to `kubectl describe`. |
| `/k8s/status` said `embedded` in hybrid mode. | It now reports `mode: embedded / hybrid / kubernetes`. |

**Then re-verified live:**

* The queue tree was created with quotas, limits and weights.
* Whole, fractional (0.5 + 0.25 on one GPU) and gang jobs (2 and 4 pods) all scheduled.
* KAI reclaimed GPUs from an over-quota project when another project's in-quota job arrived.
* The evicted job went back to waiting.
* Placements are distinct per GPU.

Tests: 594 passed, 9 skipped. This includes four new Kubernetes tests that reproduce the bugs above.

---

## 2. What you need to create

| Item | Needed for | Cost | Who | Status |
|---|---|---|---|---|
| Nothing for local Kubernetes | The dev cluster | Free | — | **Done**: Docker Desktop is enough. Leave Docker Desktop's built-in Kubernetes off. |
| **Tailscale** account (one tailnet; invite the 3 teammates) | Teammates' GPUs reach the hosted server privately, with no port forwarding | Free Personal plan (check its current user limit; if the team is over it, share your server node to the others' tailnets instead) | You | Create when we do Phase D |
| **A fresh PostgreSQL database** (a new Neon project or branch) | Migration 0009 and the v2 tables. **Do not** point it at the teammate's existing DB until we have agreed a migration. | Free tier | You | Create before Phase E |
| **Where the server runs** (pick one) | Hosting | — | Team | Decide in Phase E |
| ↳ option A: an always-on team PC + Tailscale | | Free | | |
| ↳ option B: Oracle Cloud Always Free ARM VM | | Free; card needed to verify | | |
| **CUDA PyTorch** on each GPU owner's machine (`.venv-agent`, about 3 GB) | Real workloads and verification on real GPUs | Free | Each teammate with an NVIDIA GPU | Phase D |
| GitHub Container Registry (your GitHub account; a token with `write:packages`) | Publishing the workload and server images | Free for public images | You | Optional, Phase E |
| Google or GitHub OAuth app (client id + secret) | "Sign in with…" (OIDC) instead of only passwords | Free | You | Optional, Phase E |
| Domain name | A nice HTTPS URL. Tailscale's `*.ts.net` HTTPS names are free and enough. | ~₹800/yr | — | Not needed |
| `PACT_K8S_WEBHOOK_KEY`, `PACT_SECRET_KEY` | Server secrets | Free | Generated locally | Phase E; never committed |

No paid cloud GPU is needed. Secrets stay in `.env` or Tailscale, never in git.

---

## 3. Audit: the brief, item by item

| # | The brief asked for | Status | Evidence today | What's missing / what to do |
|---|---|---|---|---|
| 1 | **Admins see full user authentication details** | Done | People page: role, MFA, last login and IP/UA, sessions, API tokens, login events. Admin-only API, authz matrix tests. | The UI shows this in a table. The redesign gives each person a page with a login timeline (§4). |
| 2 | **Allocate set amounts of GPU for set times** | Done | Grants: units, start and end, queue per grant, KAI queue on the cluster. Quota, limit and over-quota weight. | A "who has what, when" timeline (Gantt) is missing. Add it (§4, Phase B). |
| 3 | **Track usage: how much work, at what rate, for how long** | Done | 10 s metering intervals. GPU-seconds, energy (J), utilisation, rate card in millicents. Per-interval verification status. | Shown as tables. Add live charts per job and per GPU, pushed rather than polled (Phase C). |
| 4 | **Credit limits set and tracked dynamically** | Done | Project funding, budget stop, grant caps, ledger, burn-down. | Add a forecast of when a project runs out, and alerts at 50/80/100 % (Phase C). |
| 5 | **Larger, realistic workloads** | Partial | 8 templates: ResNet-50, BERT fine-tune, LoRA, distributed train, LLM inference, embeddings, GEMM burn, workspace. They have real code paths, but real-GPU runs are untested outside dev. | Run each on a teammate's GPU and record throughput (Phase D). Add Stable Diffusion inference and a real dataset download (CIFAR/ImageNette, small). |
| 6 | **CLI to verify work is really done** | Done | `pact verify <job>`: L1 passport, L2 Merkle GEMM challenge, L3 physics (per GPU), L4 fingerprint, L5 signed receipts. | L6 spot re-execution is only a setting: implement it (Phase D). The CLI output needs a human-readable "why this is believable" summary. |
| 7 | **Slice GPUs, construct clusters** | Partial | MIG profiles, fractions (KAI `gpu-fraction`), pools, gangs. Live: 0.5 + 0.25 packed on one GPU. Cluster = pool of nodes. | No UI to build a cluster (pick nodes → pool → slicing layout → quotas). Real MIG needs A100/H100 (teammates have consumer GPUs). On real consumer GPUs use time-slicing/MPS limits (Phase G). |
| 8 | **Simulation on real or real-time datasets** | Partial | Digital twin replays the Alibaba openb trace. Carbon uses a **cached** 4-week NESO file. KWOK cluster runs simulated nodes. | "Real-time": (a) fetch live carbon from the free NESO API; (b) replay the trace in real time into the KWOK cluster at hundreds of nodes; (c) live teammate telemetry (Phases C, F). |
| 9 | **Learn from servers.com, Nagios, Run:ai; emulate Run:ai** | Partial → Done for Run:ai core | Run:ai: KAI queues, fractions, reclaim, gangs, priorities (the real KAI on a live cluster). Nagios: checks, soft/hard states, acknowledge, downtime, handlers. servers.com: catalogue and node lifecycle (burn-in → ready → drain). | Run:ai's UI ideas (projects, departments, quota bars, workload view) feed the redesign. servers.com-style self-service ordering of a node is UI-only work. Nagios-style notification channels: a webhook exists; add email/Discord (Phase C). |
| 10 | **Real novelty** | Done (needs writing up) | Verified compute L1–L6 tied to billing (only verified intervals are charged). Automata-learned challenge-gaming detection. Collusion rings in money flows. Twin-tested policies. | Measure it: a short evaluation (false-positive and false-negative rates of the verifier on honest vs. faked agents) is what makes it a paper claim (Phase D). |
| 11 | **Teammates' GPUs via a hosted server, tested** | Partial | Agent with Ed25519 identity, heartbeat sync, executor sandbox. Tested locally with simulated GPUs. | **Not yet done for real**: needs the hosted server + Tailscale + each teammate running the agent (Phases D, E). |
| 12 | **Keep the research: automata, collusion, energy** | Done | `shield.py` (automata rules), `integrity.py` (collusion rings, self-dealing, challenge gaming via learned automata), energy metering + carbon-aware twin. | Surface them in one "Lab" area of the UI instead of scattered pages (§4). |
| 13 | **Use the latest research papers and GitHub repos** | Done | KAI Scheduler, KWOK, fake-gpu-operator, Proof-of-Sampling, Freivalds checks, DCGM metric names. The plan cites papers. | Keep the reference list in the plan current; add a related-work section to the report. |
| 14 | **Answer the questions a designer would ask** | Partial | Redesign plan §§1–4. | §4 below answers them for the UI (who, what first, what is live, what is a click away). |
| 15 | **Deeper on GPU drivers and CUDA** | Partial | NVML telemetry, CUDA Driver API version (ctypes), kernel-timed challenge, DCGM-compatible metrics, MIG profile maths. | Phase G: NVML process accounting per PID; driver/CUDA compatibility matrix; real MPS limits for fractions; ECC/XID error checks in Nagios; CUPTI only if time allows. |
| 16 | **Real-time integration, down to the finest detail; "the dashboard alone isn't saying much"** | Missing (the biggest gap) | The console polls every few seconds. There are no live charts per GPU, and no event stream. | Server push (SSE) for events, telemetry and job state; live per-GPU and per-job views; every number links to its evidence (Phases B, C). |
| 17 | **Plans for all user types (admin, consumer, producer)** | Partial | Roles and permissions exist; navigation filters by role. | The UI does not yet have a home per role. That is the core of the redesign (§4). |
| 18 | **Production grade** | Partial | 594 tests, an authz matrix, audit hash chain, MFA, rate limits, migrations, a Docker file. | Not yet hosted. To do: backups, a Helm chart or compose file, OIDC, Prometheus/Grafana and a runbook (Phase E). |
| 19 | **Use Kubernetes if it's free** | Done | Hybrid backend verified on a live cluster (§1). | Twin at scale on KWOK; a real-GPU node joining k3s (Phase F, optional). |

**Summary.** The engine is real: scheduling, metering, verification, Kubernetes, integrity. What is missing is:

* **live** feedback (real-time UI and real teammate GPUs);
* **one coherent UI per user type**;
* **hosting**.

That is what the plan below is for.

---

## 4. UI redesign (proposal, needs your OK before the rewrite)

### What is wrong now

* About 30 menu items mix the old exchange and research pages with the new platform.
* Every page is a table refreshed by polling.
* Nothing shows *where* a job is running or *how* a GPU is being shared, and nothing changes live.
* A consumer, a GPU owner and an admin all see the same shell.

### Designer questions, answered

| Question | Answer |
|---|---|
| Who uses it? | **Consumers** (students and researchers who need GPUs), **producers** (teammates who lend GPUs), **admins/operators** (run the fleet and the money), **auditors**. |
| What does each one do first? | Consumer: "get me a GPU and show me it's working". Producer: "is my machine connected, busy, and what did it earn?". Admin: "is anything broken, who is waiting, who is over budget?". |
| What must be live? | Job state, GPU telemetry, queue positions, verification verdicts, alerts, credit burn. |
| What is one click away? | The evidence behind every number: interval → samples → verification layers → receipt. |
| What is the brand? | A calm "control room": dense, legible, dark-first with a light mode. One accent colour, and status colours used only for status. |

### New structure: one shell with four workspaces, chosen by role

1. **My compute** (consumer)
   * Request-GPU wizard. Steps: template → size (whole, fraction or MIG slice, number of GPUs) → duration → **live price and wait estimate** from the scheduler → submit.
   * My jobs, each a live job page: a progress ring, a streaming utilisation/power chart, verification chips L1–L6 lighting up as evidence arrives, a log tail, and metering lines appearing every 10 s.
   * Budget: burn-down and a forecast of the empty date.
   * CLI and API tokens.
2. **My machines** (producer)
   * "Connect a GPU": a copy-paste agent command with a live "waiting for your machine…" status.
   * Per-GPU live cards: utilisation, power, temperature, the job running and its owner.
   * Challenges passed, reputation, earnings, downtime scheduling.
3. **Control room** (admin/operator)
   * **Fleet map**: nodes → GPUs → slices as tiles coloured by occupant; click to drill down.
   * **Allocation timeline**: a Gantt chart per GPU, with grants and jobs, past and next 24 h.
   * **Queues**: the KAI department → project → grant tree, with quota/used/borrowed bars and reclaim events.
   * **People**: a per-person page with an auth timeline, grants, spend and tokens.
   * **Credits & limits.**
   * **Alerts** (Nagios board).
   * **Cluster builder**: pick nodes → pool → slicing layout (MIG/fractions) → quotas → "apply to Kubernetes", with a YAML preview.
4. **Lab** (research)
   * Digital twin runs.
   * Automata rules (shield).
   * Integrity: collusion graph and challenge gaming.
   * Energy & carbon: live NESO intensity, and the carbon-aware schedule.
   * The old exchange, market and research pages move here, or are archived behind a flag.

**On every workspace:**

* A command palette (Ctrl+K, `cmdk` is already a dependency).
* A global live-event ticker.
* Entity drawers: click any job, GPU or person anywhere to open its detail page without losing your place.

### Technical approach

* Keep React 19, Tailwind 4, Radix, recharts, `lucide`, `sonner`; no new heavy dependencies.
* Split `platform.tsx` and the older pages into `src/workspaces/{compute,machines,control,lab}/`.
* Add a small `src/ui/` kit: Stat, Meter, StatusDot, LiveChart, EntityDrawer, DataTable with sorting/filtering.
* **Server push**: `GET /api/v2/stream` (Server-Sent Events: job events, telemetry ticks, alerts), with polling as a fallback.
* Keep the plain-English help system (`help/content.ts`); rewrite it per workspace.
* Accessibility: keyboard navigation, the axe checks already in Playwright, and colour-blind-safe status colours.
* Tests:
  * existing node tests stay;
  * add Playwright flows per role: request GPU → see live job; connect a machine; grant credits; build a cluster.

---

## 5. The work plan

| Phase | What | Owner (suggested) | Done when |
|---|---|---|---|
| **A** (done) | Kubernetes live fixes, Windows Docker-only cluster script, `pact k8s` | — | §1 |
| **B** | UI redesign (§4): shell + 4 workspaces, fleet map, Gantt, live job page, request wizard, cluster builder | Claude + 1 teammate (frontend) | Playwright flows per role pass; old pages archived or moved to Lab |
| **C** | Real-time | Claude | Console updates without polling; live carbon on the energy page |
| | ↳ SSE stream | | |
| | ↳ live NESO carbon API (free, no key, with the cached file as fallback) | | |
| | ↳ budget forecast and alerts at 50/80/100 % | | |
| | ↳ email/Discord alert channels | | |
| **D** | Real GPUs and the novelty evaluation | Each GPU owner + Claude | Each template runs on a real GPU through the hosted server; evaluation table written |
| | ↳ each GPU teammate installs the agent with CUDA torch | | |
| | ↳ join Tailscale; run all templates on a real GPU; record throughput | | |
| | ↳ implement L6 spot re-execution | | |
| | ↳ sybil check: one physical GPU UUID/board serial claimed by two nodes or accounts → flagged | | |
| | ↳ verifier evaluation: honest vs. faked agent (replayed telemetry, CPU-only, wrong GPU model), measuring detection and false-alarm rates | | |
| **E** | Hosting, production grade | You (accounts, §2) + Claude | Teammates use it from their own machines; a restore drill passes |
| | ↳ fresh Postgres; server image | | |
| | ↳ compose file (API + Postgres + optional MinIO for checkpoints) or Helm chart | | |
| | ↳ HTTPS via Tailscale | | |
| | ↳ OIDC sign-in | | |
| | ↳ nightly backups + restore drill | | |
| | ↳ Prometheus/Grafana | | |
| | ↳ runbook | | |
| **F** | Simulation at scale | 1 teammate (research) + Claude | Plots for the report from a live-cluster replay, not only the embedded twin |
| | ↳ replay the Alibaba openb trace in real time into KWOK with 100–500 fake nodes | | |
| | ↳ compare embedded twin vs. real KAI decisions | | |
| | ↳ carbon-aware policy on live NESO data | | |
| **G** | GPU driver and CUDA depth | 1 teammate (systems) + Claude | Fractions on real consumer GPUs are actually limited, not only accounted |
| | ↳ NVML per-process accounting (which PID used which GPU, how much) | | |
| | ↳ XID/ECC error checks in Nagios | | |
| | ↳ MPS active-thread % and memory limit for fractions on real GPUs | | |
| | ↳ driver/CUDA/compute-capability compatibility check at admission | | |

**Suggested order:** B and C together (they share the stream), then E, then D on the hosted server, with F and G alongside.

## 6. Local resources created during testing

These can be removed at any time:

* the `pact-k3s` container and the `pact-k3s-data` and `pact-helm-cache` Docker volumes: `.\deploy\k8s\dev-cluster.ps1 -Delete`, then `docker volume rm pact-helm-cache`;
* the kubeconfig in `~\.pact\`;
* the images `rancher/k3s` and `alpine/helm`.

Your other containers (`cc_*`) were not touched.
