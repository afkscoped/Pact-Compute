# PACT-Compute 2.0: redesign plan

Prepared 11 December 2026. Revision 2 (same day): **rebuilt around Kubernetes** (k3s + NVIDIA's open-source KAI Scheduler + KWOK and the fake GPU operator), all free and open source. Status: **proposal awaiting approval**. Nothing in this document has been built yet. Research sources are linked inline and listed in section 15.

PACT-Compute 2.0 turns the current research prototype into a GPU allocation and operations platform that an administrator could run for a lab, department or small company. It keeps the project's research ideas (policy automata, collusion detection, energy awareness), but makes them serve the operator's real problems.

> **Implementation status (11 December 2026, branch `claude/gpu-allocation-platform-b27b86`).** Against §13:
> - **Phase 0: code done, spikes not run.** Migration 0009 and `deploy/k8s/dev-cluster.sh` exist; the script is
>   bash for WSL, not PowerShell. The live-cluster and arm64 spikes need Docker and downloads.
> - **Phase 1: done.** Google OIDC is not done. Queues are synced by the platform controller rather than kopf.
> - **Phase 2: done.** KAI Jobs and PodGroups, grants with extensions and expiry, and pending reasons. There is no
>   Gantt view yet.
> - **Phase 3: bridge agent done.** It runs workloads in a venv. Hosted k3s and native-node joins are not done, and
>   no real-GPU run happened in this session.
> - **Phase 4: done** except Stable Diffusion. Checkpoints are local files, not MinIO.
> - **Phase 5: done.**
> - **Phase 6: done** using agent-reported checks. There are no Prometheus/Grafana checks.
> - **Phase 7: layers L1-L6 done.** Sampled re-execution is only a setting so far, and the adversarial
>   real-laptop demo was not run.
> - **Phase 8: partly done.** It is an in-process discrete-event twin on Alibaba openb and synthetic load, not KWOK
>   at scale.
> - **Phase 9: partly done.** Hoarding, self-dealing, credit-ring, duties and challenge-gaming detectors exist, and
>   the webhook checks rules at binding. There are no sybil signals yet.
> - **Phase 10: partly done.** Console pages, CLI and docs exist. The Helm chart, hosting and RQ runs are not done.
>
> See HANDOFF.md for what was verified and the suggested next tasks.
---

## 0. Summary

**What mentors asked for, and where it is answered**

| Request | Answer in this plan |
| --- | --- |
| Admin sees full user identity and auth details | §5.1 Identity and access: user directory, MFA, API tokens, sessions, login audit |
| Allocate a set amount of GPU to a user for a set time | §5.3 Allocations and reservations, §5.4 Quotas |
| Track work done, at what rate and for how long | §5.7 Metering and work tracking |
| Credit limits, tracked live | §5.6 Credits, budgets and limits |
| Larger, realistic workloads | §5.5 Workload catalogue |
| CLI to verify work is really being done | §7 `pact` CLI, §6.1 Verified compute |
| GPU slicing and clusters | §5.2 Inventory, slicing and virtual clusters |
| Simulation from real datasets, real-time where possible | §8 Digital twin |
| Look at servers.com, Nagios and Run:ai | §2 What we learned from each |
| Novelty | §6 The three novel pillars |
| Use teammates' GPUs remotely through a hosted server | §9 Hybrid federation and deployment |
| Keep automata, collusion and energy research | §6.2, §6.3, §6.4, §10 Research questions |
| GPU drivers, CUDA, low-level telemetry | §5.8 The node agent and GPU layer |
| Think like a platform designer | §11 Designer questions and answers |
| Use Kubernetes if it is free | §4 Kubernetes-based architecture (k3s, KAI, KWOK, fake GPU operator) |
| Implementation plan | §13 Phases, team split, milestones |

**One-sentence pitch.** Run:ai decides who gets GPUs and Nagios tells you when machines break, but neither proves the GPU time you paid for did real work. PACT-Compute 2.0 is a GPU allocation platform where every allocation is checked against formally compiled policy, every credit charged is backed by verified work evidence, and the credit economy is watched for gaming and collusion. It is demonstrated on a hybrid cluster of real team GPUs and a trace-driven digital twin.

**Built on Kubernetes (revision 2).** The platform runs on a real Kubernetes cluster (k3s) whose scheduler is [KAI Scheduler](https://github.com/kai-scheduler/KAI-Scheduler), the same engine inside NVIDIA Run:ai, released as Apache-2.0. So queues, quotas, over-quota borrowing, reclaim, gang scheduling, bin-packing and GPU fractions come from Run:ai's own open code rather than a home-made copy. PACT adds what Run:ai's open part does not have: the operator control plane (identity, projects, time-bound grants, credits, CLI, console), Nagios-style monitoring, and the three novel pillars. Simulated GPUs are real Kubernetes nodes created by [KWOK](https://kwok.sigs.k8s.io/) and Run:ai's [fake GPU operator](https://github.com/run-ai/fake-gpu-operator), so KAI schedules real and simulated GPUs side by side. See §4.

---

## 1. Where the project is today

What exists on `main` (commit `aa897c2`) and is worth keeping:

| Keep | Why |
| --- | --- |
| FastAPI backend, SQLAlchemy 2, Alembic (8 migrations), PostgreSQL/SQLite | Solid base. 265 backend tests. |
| Pull-model runner with leases, fence tokens, heartbeats, reconcile (`runner.py`, `Attempt.fence`, `lease_until`) | This is the same pattern production schedulers use for safe dispatch. It becomes the base of the new node agent. |
| CUDA Driver API through ctypes (`cuda_driver.py`, `mobilenet.ptx`) | Real low-level GPU code. It grows into the hardware passport and challenge kernels (§6.1). |
| Double-entry credit wallet and ledger (`credits.py`, migration 0008) | Becomes the credit engine. Needs rates, holds, limits and live metering. |
| HMAC-signed evidence and `pact.cli verify` | Becomes the verified-work receipt chain. |
| Campus automata work (`campus/`: LTLf pattern compiler, AALpy Mealy learning, conformance, LLM agents) | Becomes the policy shield (§6.2) and the integrity lab (§6.3). |
| Alibaba GPU trace and NESO carbon import with SHA-256 manifest | Becomes one input to the digital twin. |
| Incidents, outbox, rate limits, memberships, invitations | Reused with small changes. |
| React + TypeScript console with Tailwind and Radix | Kept as the toolkit. Pages are reorganised around operator tasks. |

What is missing or too generic for an operator:

- No per-user identity profile, MFA, API tokens, login history or account suspension.
- A runner is one whole GPU. There is no concept of a node with several GPUs, slices, node pools or clusters.
- No quotas, over-quota borrowing, preemption or priority. The scheduler places one job on one runner.
- Credits are a weekly grant and a hold per booking. No rate card, burn rate, budget period or hard limit enforced while a job runs.
- Telemetry is one `nvidia-smi` power reading. No utilisation, memory, clocks, temperature, throttle reasons, ECC or XID.
- No monitoring with checks, alert states, downtime or escalation.
- Workloads are short (a MobileNet embedding of up to 16 images).
- No way for a user or admin to check from a terminal that a job is really running on a GPU.
- The dashboard shows research results, not the live state of a cluster.

---

## 2. What we learned from each reference platform

### 2.1 NVIDIA Run:ai (and its open-source scheduler, KAI)

Run:ai is a Kubernetes-based GPU orchestration layer. Its scheduler was open-sourced as [KAI Scheduler](https://github.com/NVIDIA/KAI-Scheduler) (Apache 2.0, now a CNCF sandbox project). The features below come from the [scheduler concepts](https://run-ai-docs.nvidia.com/saas/platform-management/runai-scheduler/scheduling/concepts-and-principles), [how the scheduler works](https://run-ai-docs.nvidia.com/self-hosted/platform-management/runai-scheduler/scheduling/how-the-scheduler-works), [projects](https://run-ai-docs.nvidia.com/self-hosted/platform-management/aiinitiatives/organization/projects) and [over-quota](https://run-ai-docs.nvidia.com/self-hosted/2.21/platform-management/runai-scheduler/scheduling/quick-starts/over-quota) documentation.

| Run:ai concept | What it does | PACT 2.0 equivalent |
| --- | --- | --- |
| Departments → projects | Two-level organisation tree. Each level has a queue. | Organisation → department → project tree (§5.1) |
| Node pools | Groups of nodes with the same hardware. Quotas are set per pool. | Node pools (§5.2) |
| Deserved quota | Guaranteed GPUs per project per pool. In-quota requests are served first. | Guaranteed quota (§5.4) |
| Over-quota weight | Idle GPUs are lent out in proportion to a weight. Only preemptible workloads may use them. | Borrowing with weights, preemptible-only (§5.4) |
| Reclaim and preemption | A project over its fair share loses preemptible work when another project needs its guarantee. | Reclaim with checkpoint-then-preempt (§5.4) |
| GPU fractions | Request part of a GPU by fraction or by memory. Run:ai has also released a GPU fractioning operator. | Slices: MIG, MPS share, time slice, memory-capped fraction (§5.2) |
| Workload types | Workspaces (interactive), training, distributed training, inference | Same four types (§5.5) |
| Gang scheduling, topology awareness, bin-pack or spread | All pods start together. Placement respects topology. | Gang admission with timeout, topology score (§5.4) |
| Pending reasons, CLI `runai submit/list/describe/logs` | Users see why a job waits | `pact` CLI with machine-checkable reasons (§7) |
| Idle GPU timeouts, policies on workload fields | Admin limits misuse | Hoarding detection and reclaim (§6.3), workload policies (§6.2) |

In revision 2 the scheduling rows of this table are provided by KAI itself (mapping in §4.4); PACT supplies the rest.

**What Run:ai does not do (our gap):** it trusts the cluster. It assumes the GPUs are what they claim and that the metrics are honest, because the operator owns the hardware. It does not verify work, does not treat policies as formally checked artefacts, and does not watch a credit economy for gaming. Those gaps matter as soon as GPUs come from more than one owner, which is our case with teammates' machines.

### 2.2 Nagios

From the [Nagios Core 4 docs](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/4/en/statetypes.html) on [service checks](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/4/en/servicechecks.html) and [active checks](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/4/en/activechecks.html):

- Monitoring objects are **hosts** and **services**. A **plugin** runs a check and returns OK, WARNING, CRITICAL or UNKNOWN plus **performance data** (`label=value;warn;crit;min;max`).
- **Active checks** are scheduled by the server (remotely through the NRPE agent). **Passive checks** are pushed in by outside agents.
- A non-OK result is first a **SOFT** state and is retried at `retry_interval` up to `max_check_attempts`. Then it becomes **HARD**. Event handlers run on soft changes; notifications go out on hard changes.
- **Flapping detection** suppresses notifications when a service changes state too often.
- Also: host dependencies (a child host is UNREACHABLE when its parent is down), acknowledgements, scheduled downtime and notification escalation.

**PACT 2.0 takes the whole state model** into a module called **Sentinel** (§5.9), with GPU-specific checks. Agents report passive checks every few seconds. The server runs active checks (heartbeat age, API reachability). Checks use the Nagios plugin output format, so existing Nagios plugins can also run on an agent.

### 2.3 servers.com (bare metal)

servers.com sells [bare-metal GPU servers (AI Compute)](https://servers.com/products/ai-compute) that can be provisioned through a [REST API](https://www.servers.com/docs/api-reference/), CLI or Terraform, with bearer-token auth, key/value tags, private networks and iPXE custom boot.

**What we take:** the **node lifecycle** and the **declarative, API-first** way of managing hardware. In PACT 2.0 every node moves through `requested → provisioning → burn-in → ready → allocated → draining → maintenance → retired`, has tags, a hardware SKU, and simulated out-of-band actions (power cycle, reimage, BIOS/driver update). An admin can describe a cluster in a YAML file and run `pact apply -f cluster.yaml`, similar to Terraform.

### 2.4 Other projects we combine ideas from

| Project | Idea we borrow |
| --- | --- |
| [Kueue](https://docs.together.ai/docs/kueue-on-gpu-clusters) | Admission is separate from placement. Cluster queues with quota borrowing and fair sharing. |
| [Volcano](https://docs.together.ai/docs/volcano-on-gpu-clusters) | Gang scheduling: admit only when `minAvailable` members can all be placed. |
| [HAMi](https://raw.githubusercontent.com/project-hami/hami/master/README.md) | Virtual GPU with a hard memory cap (for example "3000 MB" or "50%") seen inside the container |
| Slurm | Accounting with trackable resources, `sacct`-style usage history, fair-share decay, QoS limits on GPU-minutes |
| [DCGM exporter](https://docs.nvidia.com/datacenter/dcgm/latest/reference/dcgm-exporter-metrics.html) and [nvidia_gpu_exporter](https://raw.githubusercontent.com/utkuozdemir/nvidia_gpu_exporter/main/docs/METRICS.md) | The metric names and units our agent reports (SM active, tensor active, energy counter in mJ, XID errors) |
| [Zeus / Perseus](https://pytorch.org/blog/zeus/) | GPU power-limit tuning that saves energy with little slowdown |
| [Alibaba clusterdata](https://github.com/alibaba/clusterdata), [Helios](https://github.com/S-Lab-System-Group/HeliosData), Philly | Real job traces for the digital twin |
| [Proof of Sampling](https://arxiv.org/html/2405.00295), [Verde](https://arxiv.org/html/2502.19405v1), io.net hourly proof-of-work | Ways to verify untrusted GPU providers |
| [AALpy](https://github.com/emuskardin/AALpy/wiki) | Learning Mealy machines from agent behaviour (already used in `campus/`) |
| [Tailscale](https://tailscale.com/docs/use-cases/ai-infrastructure-access), [SCUDA](https://github.com/kevmo314/scuda) | Private networking to remote GPUs; GPU-over-IP as an experimental option |

---

## 3. Users and roles

| Role | Who | Main jobs |
| --- | --- | --- |
| **Platform admin** | Owner of the whole installation | Users and identity, organisation tree, node pools, global policies, rate card, emergency stop |
| **Department admin** | Head of a lab or department | Projects, quotas and budgets inside the department, approve extensions |
| **Project lead** | PI or team lead | Members, project budget, workload approvals |
| **Consumer** | Researcher, student, engineer | Submit workloads, open interactive sessions, watch usage and credits, verify their jobs |
| **Producer (node owner)** | A teammate or lab that contributes a GPU machine | Enroll nodes, set availability windows and limits, reclaim their own GPU, see earnings and health |
| **Operator (on-call)** | NOC or sysadmin role | Monitoring, alerts, drain and repair nodes, incidents |
| **Auditor** | Mentor, finance, compliance | Read-only access to ledger, audit chain, verification evidence |
| **Researcher** | Project team | Integrity lab, twin experiments, studies |
| **Machine identities** | Node agents, CI service accounts | Scoped tokens, no console login |

Roles are **scoped**: a person can be a department admin in one department and a consumer in another. Permissions are checked as `(role, scope, action)`, for example `(project_lead, project:vision-lab, quota.request)`.

---

## 4. Architecture (Kubernetes-based)

### 4.1 Does Kubernetes fit? Yes, with one adaptation

We checked whether a free Kubernetes stack can run on what the team has (personal PCs, mostly Windows, behind home or college NAT, plus one free hosted server).

| Question | Finding | Consequence |
| --- | --- | --- |
| Is there a free, small Kubernetes for this? | **k3s** (CNCF, single binary, about 1–2 GB RAM for the server) | Use k3s |
| Can nodes behind NAT join a cluster on a hosted server? | k3s has a [Tailscale integration](https://docs.k3s.io/networking/distributed-multicloud) (`--vpn-auth`), documented as **experimental**. Tailscale works through NAT with no port forwarding. | Use it. Fallback: plain Tailscale on each machine and point agents at the server's Tailscale IP. |
| Can Run:ai-style scheduling run on it for free? | [KAI Scheduler](https://github.com/kai-scheduler/KAI-Scheduler): Apache-2.0, hierarchical queues with quota, over-quota weight and limit, DRF fairness and reclaim, gang scheduling (PodGroups), bin-pack and spread, topology-aware placement, GPU sharing, explanations as Kubernetes Events | Use KAI as the scheduler |
| Can we simulate hundreds of GPUs with MIG? | [KWOK](https://kwok.sigs.k8s.io/) creates fake nodes with no kubelet; Run:ai's [fake GPU operator](https://github.com/run-ai/fake-gpu-operator) gives them `nvidia.com/gpu` capacity, basic MIG resources, Prometheus GPU metrics driven by pod annotations, and an NVML mock. It is documented to coexist with real GPU nodes. | The twin is real Kubernetes nodes, scheduled by the real KAI |
| Do real Linux GPU nodes work? | Yes: NVIDIA GPU Operator or device plugin + container toolkit + dcgm-exporter | Native nodes for any teammate who can boot Linux |
| Do Windows GPU nodes work? | Only partly. Under WSL2, NVIDIA added CDI support (container toolkit 1.13, device plugin 0.14), but [open issues](https://github.com/NVIDIA/k8s-device-plugin/issues/332) remain with k3s containerd and node feature discovery on WSL2. | **Adaptation:** a "bridge node" (below) so Windows GPUs join without the GPU Operator |
| Is the hosted server free? | Oracle Always Free still offers a free basic OKE control plane and Arm (A1) VMs, but reports say the A1 allowance was [halved in 2026](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/) (likely 2 OCPU / 12 GB). | Enough for k3s server + PACT + KAI + a small Prometheus. Arm images must be checked in Phase 0; an x86 student-credit VM or a teammate's always-on PC are the fallbacks. |

**Verdict:** Kubernetes fits and makes the project more credible ("we run Run:ai's own scheduler and NVIDIA's simulator, and add what they lack"). The price is a steeper learning curve and one adaptation for Windows GPUs.

### 4.2 Three kinds of GPU node in one cluster

| Node kind | Who | How it joins | GPU exposure | Isolation |
| --- | --- | --- | --- | --- |
| **Native** | A teammate on Linux (native or dual boot) | `k3s agent` over Tailscale | NVIDIA GPU Operator (driver on host, container toolkit, device plugin, dcgm-exporter) | Containers; real GPU fractions through KAI (HAMi-core or NVIDIA fractions mode) |
| **Bridge** | A teammate on Windows (or anyone who cannot run k3s) | `pact-agent` registers a Kubernetes **Node object** through the API and acts as its kubelet, in the style of the CNCF [Virtual Kubelet](https://virtual-kubelet.io/) project: it watches pods bound to its node, runs them (Docker Desktop with WSL2, or a venv for signed catalogue templates), and writes pod status, node heartbeat (Lease) and GPU capacity back | Agent reads NVML directly and exposes the same metric names as dcgm-exporter | Agent enforces per-process memory caps; whole GPU or time-slice only (KAI fractions are not relied on here) |
| **Simulated** | The digital twin | KWOK fake nodes, labelled `run.ai/simulated-gpu-node-pool=<pool>` | Fake GPU operator: `nvidia.com/gpu`, MIG resources, fake metrics; PACT's twin sets utilisation annotations and injects failures | Modelled |

KAI schedules all three the same way. Every node carries `pact.io/provenance=real|simulated` and the console never mixes their totals.

### 4.3 Component diagram

```mermaid
flowchart TB
  subgraph Hosted[Hosted server: k3s server node]
    API[PACT API + WebSocket<br/>identity, projects, grants, credits, CLI backend]
    CTRL[PACT controllers kopf:<br/>queue sync, time-bound grants, metering,<br/>budget enforcement, Sentinel, verifier]
    HOOK[PACT admission webhook<br/>policy-automata shield]
    KAI[KAI Scheduler]
    KWOK[KWOK + fake GPU operator]
    TWIN[Twin driver: traces, failures,<br/>adversaries, live feeds]
    PROM[Prometheus + Alertmanager + Grafana]
    PG[(PostgreSQL: Neon or in-cluster)]
    MINIO[(MinIO: datasets, checkpoints, logs)]
  end
  subgraph Native[Teammate on Linux]
    K3A[k3s agent + GPU Operator + dcgm-exporter]
  end
  subgraph Bridge[Teammate on Windows]
    PA[pact-agent as virtual kubelet<br/>NVML + CUDA + Docker or venv]
  end
  UI[Web console] --> API
  CLI[pact CLI / kubectl] --> API
  API -->|creates Queues, PodGroups, Jobs| K8S[(Kubernetes API server)]
  HOOK --- K8S
  KAI --- K8S
  CTRL --- K8S
  KWOK --- K8S
  K3A ---|Tailscale| K8S
  PA ---|Tailscale or HTTPS| K8S
  PROM --> CTRL
  TWIN --> KWOK
```

### 4.4 How PACT concepts map to Kubernetes and KAI

| PACT concept | Kubernetes / KAI object |
| --- | --- |
| Organisation, department | KAI parent `Queue` (`scheduling.run.ai/v2`, `spec.parentQueue`) |
| Project | Leaf `Queue` + a `Namespace` with `ResourceQuota` for CPU and memory, a `NetworkPolicy` and a `LimitRange` |
| Guaranteed quota, borrowing weight, hard limit | Queue `spec.resources.gpu.quota`, `overQuotaWeight`, `limit` (fractions count by their share; MIG `mig-3g.40gb` counts as 3/7) |
| **Time-bound grant** ("2 slices for asha, 12–19 Dec") | A dedicated leaf queue per grant whose quota a PACT controller raises at the start time and removes at the end, plus a non-preemptible priority class. Run:ai has no time-bound quota; this is ours. |
| Workload (training, batch) | `Job` (or Indexed Job for distributed training with `torchrun`) with label `kai.scheduler/queue`, `schedulerName: kai-scheduler` |
| Gang | KAI `PodGroup` with `minMember` |
| Interactive workspace | `StatefulSet` running JupyterLab or SSH, exposed through the PACT gateway |
| Inference service | `Deployment` + `Service`, non-preemptible priority |
| GPU fraction | Annotations `gpu-fraction: "0.5"` or `gpu-memory: "4096"` (MiB). Memory is only enforced in KAI's HAMi-core or NVIDIA-fractions modes; the default mode schedules without enforcing. |
| MIG slice | `nvidia.com/mig-3g.40gb` resource (simulated nodes) |
| Node pool | Node labels + KAI queue/node-pool affinity |
| Drain, maintenance | `cordon`, taints, PACT lifecycle annotation |
| Pending reason | KAI scheduling Events + PACT shield reason, merged by the API |
| User identity | PACT database (Kubernetes has no user directory). Advanced users can get a short-lived, namespace-scoped kubeconfig from `pact kubeconfig`. |

### 4.5 Where the PACT logic plugs in

- **Admission webhook (policy shield).** A `ValidatingAdmissionWebhook` served by the PACT API checks every Job, Pod and PodGroup created in project namespaces against the compiled policy automata, the budget hold and the grant. To shield **placement** as well as admission, the webhook also intercepts `pods/binding` (the call that binds a pod to a node), so a KAI decision that would break an approved rule (for example "no work on nodes above 85 °C" or "project `med` only on site `campus`") is refused with the automaton's counterexample. Whether KAI's binder tolerates a refused binding gracefully must be tested in Phase 3; the fallback is to express those rules as node affinities and taints that the webhook injects at admission.
- **Controllers** (Python, [kopf](https://github.com/nolar/kopf)): sync the organisation tree to KAI queues; open and close time-bound grants; meter usage from pod lifecycle and Prometheus every 10 s; enforce budgets (warn, then send a checkpoint signal, then suspend the Job); run Sentinel checks; schedule verification challenges; cordon and drain sick nodes.
- **Monitoring:** kube-prometheus-stack (Prometheus, Alertmanager, Grafana), dcgm-exporter on native nodes, the fake GPU operator's exporter on simulated nodes, the bridge agent's exporter. Sentinel (§5.9) adds Nagios state semantics on top.

### 4.6 Components

| Component | Technology | Notes |
| --- | --- | --- |
| Cluster | k3s (server on the hosted VM, agents on Linux teammates), Tailscale | Development: k3d or kind on Docker Desktop with KWOK, so nobody needs a GPU to develop |
| Scheduler | KAI Scheduler (Helm) | Default sharing mode `NonMemoryEnforced`; HAMi-core mode on native Linux nodes if it installs cleanly |
| Simulator | KWOK + fake GPU operator (Helm) + PACT twin driver | Twin driver writes utilisation annotations, creates trace workloads, injects failures |
| API and console | FastAPI (existing), React + TypeScript (existing) | API uses the official `kubernetes` Python client |
| Controllers and webhook | Python (kopf), served next to the API | Same codebase, same tests |
| Database | PostgreSQL (Neon `pact-campus` or in-cluster), SQLite for unit tests | Identity, ledger, audit, telemetry rollups |
| Object store | MinIO (Helm), existing `storage.py` S3 support | Datasets, checkpoints, logs |
| Metrics | kube-prometheus-stack, dcgm-exporter | Grafana dashboards shipped in the repo |
| CLI | `pact` (Typer + Rich) against the PACT API; `kubectl` for admins and advanced users | |
| Bridge agent | Python, `nvidia-ml-py`, existing ctypes CUDA code, `kubernetes` client | Replaces `runner.py` |

**Why not plain Kubernetes without PACT?** Kubernetes and KAI give scheduling and placement. They do not give a user directory with MFA and login history, time-bound grants, credits and budgets, verified-work billing, Nagios-style state, policy automata, collusion detection, or a console an administrator can use without `kubectl`. That is PACT's job, exactly as Run:ai's commercial control plane sits on top of KAI.

---

## 5. Platform features (the operator product)

### 5.1 Identity, organisations and access

**User directory (admin view)** shows, per user:

- Profile: full name, username, email (verified or not), phone (optional), department, project memberships and roles, employee or student ID (optional field), account created, created by, status (`invited`, `active`, `suspended`, `locked`, `deactivated`).
- Authentication: sign-in methods (password, Google/college OIDC), **MFA enrolled** (TOTP authenticator, recovery codes remaining), password last changed, failed attempts and lockout, last sign-in time, IP and user agent.
- Active sessions (device, IP, last seen) with **revoke**.
- **API tokens** (name, scopes, created, last used, expiry) and **SSH public keys** for interactive sessions, each revocable.
- Login history and a security event timeline (MFA reset, token created, role changed).
- Usage summary: GPU-hours, credits, open allocations, verification score.

Passwords are only stored as hashes (the existing `password_digest`). Admins **never see secrets**. "Full authentication details" means the methods, status and history above, which is what Okta, Azure AD and Run:ai's own user pages show.

**Actions:** invite (single or CSV bulk), approve self-signups by email domain, suspend or reactivate, force password reset, reset MFA, revoke all sessions, change roles, impersonate in **read-only** mode with an audit entry.

**Organisation tree:** organisation → departments → projects. Quotas, budgets and policies attach at any level and inherit downwards.

**Security baseline:** argon2 or the existing digest scheme, TOTP MFA required for admins, session cookies `HttpOnly` and `SameSite`, CSRF token, rate limits (existing `ratelimit.py`), API tokens shown once and stored hashed, every admin action in the hash-chained audit log (§5.10).

### 5.2 Inventory, slicing and virtual clusters

**Data model**

```
Site ─┬─ Rack ─┬─ Node ─┬─ GPU (physical, UUID, PCI bus id)
      │        │        │    └─ Slice (MIG instance | MPS share | time slice | memory-capped fraction)
      │        │        └─ NIC, CPU, RAM, disk
Node pool (label selector: e.g. gpu=A100-80GB, site=lab-2)
Virtual cluster (named group of nodes or slices assigned to a project for a time window)
```

**Node record:** hostname, owner (producer), site, SKU, OS, driver version, CUDA version, GPU count, CPU and RAM, network latency to the control plane, lifecycle state, tags, provenance (`real` or `simulated`), availability windows, owner limits (max power, max temperature, max hours per day).

**GPU record:** model, UUID, VRAM, compute capability, SM count, TDP and power limit, MIG capable, ECC capable, **hardware passport** (measured benchmark fingerprint, §6.1), health score, reputation.

**Slicing modes**

| Mode | Isolation | Where it works | How PACT implements it |
| --- | --- | --- | --- |
| **MIG** (hardware partition) | Strong: own memory, cache, SMs | A100, H100, H200, some Blackwell, Linux only | Simulated KWOK nodes expose `nvidia.com/mig-*` resources through the fake GPU operator, with real profile tables (for example A100-80GB: `1g.10gb ×7`, `2g.20gb ×3`, `3g.40gb ×2`, `4g.40gb`, `7g.80gb`) with placement slot rules, so fragmentation is realistic. Admin can repartition a drained GPU. |
| **MPS share** | Weak: shared context, a fault can affect other clients ([NVIDIA](https://developer.nvidia.com/blog/maximize-ai-infrastructure-throughput-by-consolidating-underutilized-gpu-workloads/)) | Linux, Volta+ | Real on Linux agents via `CUDA_MPS_ACTIVE_THREAD_PERCENTAGE` and `CUDA_MPS_PINNED_DEVICE_MEM_LIMIT`. Simulated elsewhere. Only allowed for trusted projects. |
| **Time slice** | None: shared memory and fault domain | Any CUDA GPU | Real: KAI `gpu-fraction` in its default (non-memory-enforced) mode, or the bridge agent rotating workloads. Flagged "no SLA". |
| **Memory-capped fraction** (HAMi-style) | Memory only | Any GPU, including Windows | Native Linux nodes: KAI `gpu-memory` annotation, enforced in HAMi-core mode. Bridge nodes: the agent sets `torch.cuda.set_per_process_memory_fraction` for catalogue workloads and watches per-process memory through NVML; exceeding the cap kills the process and raises an alert. |
| **Whole GPU, multi-GPU, multi-node** | Full | Any | Gang allocation across GPUs or nodes |

A slice's **weight** (used for credits and quota) is its share of SMs and memory: `weight = max(SM share, memory share)`. A `3g.40gb` slice of an A100-80GB has weight `max(3/7, 40/80) = 0.5`.

**Virtual clusters:** an admin (or a department admin within their quota) can carve a named cluster, for example "vision-lab-cluster = 2×A100-80GB in `3g.40gb` + 1 real RTX 4060", for a project and a time window. It behaves like a private pool: it has its own queue and its members see only it. This answers "construct clusters". It is how Run:ai node pools and servers.com private networks feel to the user.

**Topology:** the agent measures latency and bandwidth to the control plane and, with Tailscale, to other agents. The scheduler uses this matrix so a multi-node gang is not split across slow home links unless the user allows it.

### 5.3 Allocations and reservations

Three ways a user gets GPU time:

1. **Admin grant (reservation).** "Give user `asha` 2× `3g.40gb` in pool `A100` from 12 Dec 09:00 to 19 Dec 18:00, non-preemptible, budget 400 credits." The scheduler books the capacity in advance (calendar with conflict detection). The user may run any number of workloads inside it.
2. **Quota-backed on-demand.** A project has a guaranteed quota (§5.4). Workloads start as soon as capacity under the quota is free.
3. **Borrowed (over-quota).** Idle capacity beyond quota, preemptible only, charged at a discount.

In Kubernetes terms (§4.4) a grant is a dedicated KAI leaf queue whose quota a PACT controller opens and closes on schedule; workloads inside it are Jobs, StatefulSets or Deployments. Every allocation is a **lease**: start, end, slice set, fence token, preemptible flag, max credits, state machine `requested → approved → scheduled → active → (extended | expiring | preempted | revoked) → closed`. Ten minutes before expiry the user is warned (UI, CLI and email hook). On expiry the agent sends `SIGTERM` with a grace period for checkpointing, then kills the workload. Users can request an **extension**; it is auto-approved if capacity and budget allow, otherwise it goes to the project lead.

Admin views: a **Gantt timeline** of all allocations per GPU (like a hotel booking chart), with drag to move a future reservation, and a capacity forecast for the next 14 days.

### 5.4 Quotas, fairness and the scheduler

Per project per node pool:

- `guaranteed` GPUs (weighted by slice weight),
- `limit` (hard cap including borrowing),
- `over_quota_weight` (share of idle capacity),
- `priority class` per workload: `interactive` (non-preemptible, small), `train` (preemptible when over quota), `inference` (non-preemptible, latency SLO), `batch` (lowest).

**Who does what in a scheduling decision**

| Step | Done by | Detail |
| --- | --- | --- |
| 1. **Admit** | PACT admission webhook | Grant and quota check, budget hold, policy shield (§6.2). Rejection returns a machine-readable reason. |
| 2. **Order** | KAI | In-quota before over-quota; queue priority; DRF fairness across queues; time-based fair share so recent heavy users drop behind |
| 3. **Place** | KAI, steered by PACT | Bin-pack or spread, topology, GPU fractions and MIG resources. PACT steers it through node labels (reputation tier, energy and carbon class, owner limits) and affinities injected at admission. Gangs are placed all-or-nothing through PodGroups. |
| 4. **Bind check** | PACT webhook on `pods/binding` | Refuses a placement that would break an approved rule (fallback in §4.5) |
| 5. **Reclaim** | KAI, with a PACT pre-stop hook | Preempt borrowers to restore guarantees; PACT's pre-stop hook sends the checkpoint signal and the grace period is set per priority class. KAI's min-guaranteed-runtime protects new jobs from immediate preemption. |
| 6. **Defragment** | KAI consolidation (optional) | Move preemptible work to free whole GPUs or MIG profiles |

**Pending reasons** are explicit and shown in the UI and CLI, for example `QUOTA_EXCEEDED(project=vision, pool=A100, need=0.5, free=0.0)`, `GANG_WAIT(3/4 placed, timeout 4m)`, `POLICY_BLOCKED(clause=C3 "no jobs after 22:00")` or `BUDGET(insufficient: hold 120, available 80)`.

**Baselines** kept for comparison (`scheduler_baselines.py` grows): FIFO, first-fit, Gavel-like throughput-normalised allocation, and KAI without the PACT shield.

### 5.5 Workload catalogue (larger, realistic)

Users choose a template or (if trusted) bring a container. Each template declares resource needs, expected runtime range, checkpoint support, progress metric and a verification recipe.

| Template | Real on team GPUs | Size | Progress metric |
| --- | --- | --- | --- |
| **ResNet-50 training** on CIFAR-100 or an ImageNet subset (Imagenette) | Yes | 20–90 min, 6–12 GB | images/s, epoch, loss, accuracy |
| **BERT-base / DistilBERT fine-tuning** (SST-2, AG News) | Yes | 20–60 min | samples/s, loss |
| **LLM inference server** (Qwen2.5-0.5B or 1.5B, TinyLlama, via `llama.cpp` or HF) with a load generator | Yes | Hours (service) | tokens/s, p50/p95 latency |
| **LoRA fine-tune** of a 0.5B–1.5B model | Yes (8 GB+) | 30–120 min | tokens/s, loss |
| **Stable Diffusion batch** (SD 1.5 or SD-Turbo) | Yes (6 GB+) | 10–60 min | images/min |
| **GEMM burn / HPL-style benchmark** | Yes | 5–30 min | achieved TFLOPS |
| **Image embeddings** (the existing MobileNet job, now 10k+ images) | Yes | 5–20 min | images/s |
| **Distributed data-parallel training** across 2–4 team machines (gloo over Tailscale) | Yes, demo | 30+ min | step time, all-reduce time |
| **Trace workloads** (multi-GPU, multi-day jobs from Helios, Philly and Alibaba) | Simulated | Hours to days, time-compressed | modelled |
| **Interactive workspace** (JupyterLab or SSH) | Yes | Lease length | idle detection |

All real templates write a checkpoint every N minutes into the object store, so preemption, lease expiry and node failure lose at most N minutes.

### 5.6 Credits, budgets and limits

**Unit.** 1 credit = 1 hour of a **reference GPU**. Each GPU model has a **performance factor** measured by our own benchmark (§6.1), not taken from a marketing sheet. Example: if RTX 3060 = 1.0, then an A100-80GB might be about 4–6 (measured on the twin's model, labelled `estimated`).

**Charge rate per second:**

```
rate = slice_weight × performance_factor × class_multiplier × verification_factor
       (+ optional energy surcharge per kWh, + optional congestion multiplier)
```

- `class_multiplier`: borrowed preemptible 0.6, batch 0.8, train 1.0, interactive 1.2, inference 1.3 (admin-editable rate card).
- `verification_factor`: 1.0 for verified intervals. Intervals that fail verification are **not charged** and are held in dispute (§6.1). This is "pay for verified work".

**Holds and settlement.** At admission, hold `rate × requested duration`. Every 10 s the meter posts the real cost of the last interval (ledger entry with interval id). At the end the remaining hold is released. Producers are credited the same amount minus an optional platform fee. The existing double-entry ledger guarantees credits are never created or lost: every debit has a matching credit.

**Limits (all live):**

- Budget per project and per user per period (week, month, semester), with roll-over policy.
- **Burn-rate limit** (credits per hour) to stop one user draining a project in one night.
- Concurrent GPU-weight limit per user.
- Soft limit (warn at 50%, 80%, 95%) and hard limit. At the hard limit running workloads get a checkpoint signal and are suspended, not killed, with a grace period set by the admin.
- Overdraft allowance (optional, per project, approval needed).

**Live tracking:** each project and user has a live burn rate, projected exhaustion time ("at the current rate, `vision-lab` runs out on 15 Dec at 14:20"), and a chart of allocated vs used vs verified credits.

### 5.7 Metering and work tracking ("how much work, at what rate, for how long")

For every workload, attempt and slice, the platform records and shows live:

| Level | Metrics |
| --- | --- |
| Hardware (1 Hz from NVML, DCGM-compatible names) | GPU util, SM active (where available), memory used and bandwidth util, power (W), energy counter (J), temperature, SM and memory clocks, throttle reasons, PCIe TX/RX, ECC counts, XID events, per-process GPU memory |
| Workload (reported by the template through a small progress SDK) | step, epoch, samples/s or tokens/s, loss, achieved TFLOPS, checkpoint times |
| Derived | **Useful-work ratio** = verified active GPU-seconds / allocated GPU-seconds; idle time; energy per sample; credits per sample; ETA |

Reports (UI, CSV and CLI): per user, project and department, per period. Allocated GPU-hours, used GPU-hours, idle (wasted) GPU-hours, verified GPU-hours, energy kWh, estimated CO₂, credits charged. Same columns as Slurm `sacct` plus verification and energy.

### 5.8 The node agent and GPU layer (drivers, NVML, CUDA)

This answers the second mentor's suggestion. On **bridge nodes** this code is the `pact-agent` (which also acts as the node's virtual kubelet, §4.2). On **native nodes** the NVIDIA GPU Operator handles drivers and the device plugin, and the same code runs as a small DaemonSet (`pact-node`) plus short challenge pods, next to dcgm-exporter.

**On enrolment** the agent:

1. Reads the driver and CUDA versions (`nvmlSystemGetDriverVersion`, `cuDriverGetVersion`), each GPU's name, UUID, PCI bus id, VRAM, compute capability (`cuDeviceGetAttribute`), SM count, power limits, MIG and ECC mode.
2. Runs a **burn-in and benchmark** with our own PTX kernels through the existing ctypes driver code: host↔device bandwidth, device memory bandwidth, FP32 and FP16 GEMM throughput, and a memory-hard hashing kernel. The result is the GPU's **hardware passport**, signed and stored.
3. Compares the passport with the spec catalogue (`campus/data/gpu_catalog.json` grows). A GPU that claims to be an RTX 4090 but benchmarks like an RTX 3050 is flagged.

**While running** it:

- Samples NVML at 1 Hz and sends batches over the WebSocket. It listens for XID events (Linux NVML event API; on Windows it polls the driver log where possible and marks XID coverage as partial).
- Enforces slices: MIG device selection through `CUDA_VISIBLE_DEVICES=MIG-<uuid>`, MPS limits, memory fractions, per-process memory watch.
- Enforces owner limits: power cap through `nvmlDeviceSetPowerManagementLimit` where permitted (admin rights needed; otherwise advisory), stops work above the temperature limit, and supports **owner reclaim** (the teammate presses one button and their GPU is checkpointed and released within the grace period).
- Answers **verification challenges** (§6.1) and signs every report with its node key (rotated on enrolment; the existing HMAC signing is upgraded to Ed25519 per node).
- Runs Nagios-format check plugins and pushes the results as passive checks (§5.9).

**XID codes the platform understands** (used by Sentinel and by the twin's failure model): 13 (graphics engine exception), 31 (GPU memory page fault), 43 (GPU stopped processing), 48 (double-bit ECC), 63/64 (row remapping), 74 (NVLink), 79 (fell off the bus), 92/94/95 (ECC), 119/120 (GSP). The [Delta resilience study](https://arxiv.org/html/2503.11901v4) found that apart from MMU and NVLink errors, GPU errors almost always kill the job, and that H100 memory had a shorter mean time between errors than A100. We use its rates to drive failure injection in the twin.

### 5.9 Sentinel: Nagios-style monitoring built in

- **Hosts** = nodes. **Services** = checks per node and per GPU: `gpu_temp`, `gpu_ecc`, `gpu_xid`, `gpu_throttle`, `gpu_power_vs_limit`, `agent_heartbeat`, `disk_free`, `driver_version_policy`, `allocated_but_idle`, `telemetry_physics` (§6.1), `passport_drift`.
- States OK, WARNING, CRITICAL, UNKNOWN, with **SOFT and HARD** states, `check_interval`, `retry_interval`, `max_check_attempts`, as in Nagios.
- **Flapping detection**: the percentage of state changes over the last 21 results, with high and low thresholds (Nagios default method).
- **Dependencies**: if a node's agent is down, its GPU checks become UNREACHABLE instead of raising dozens of alerts.
- **Acknowledgement**, **scheduled downtime** (linked to the node's `maintenance` state), **notification escalation** (in-app, email hook, Discord or Slack webhook).
- **Event handlers**: a HARD CRITICAL `gpu_xid=79` automatically drains the node, requeues its workloads from their last checkpoint and opens an incident (the existing `incidents.py`).
- A classic Nagios-like **service grid** page and a `pact status` CLI view.
- **Built on the Kubernetes stack:** check inputs come from Prometheus (dcgm-exporter and the fake GPU operator's exporter), node conditions and Leases. Alertmanager is used for delivery, its silences mirror downtime and its inhibition rules mirror dependencies. Sentinel adds what Alertmanager lacks: SOFT and HARD states with retries, flapping detection and event handlers that cordon and drain nodes through the Kubernetes API.

### 5.10 Audit, evidence and admin safety

- **Hash-chained audit log**: each entry stores the hash of the previous one, so any edit or deletion is detectable. `pact audit verify` checks the chain.
- Every allocation, grant, quota change, role change and ledger entry is in it.
- **Admin safety rails**: two-person approval for global policy and rate-card changes (optional), "dry run" of a quota change against the twin before applying it (§8), emergency stop per pool.

---

## 6. The three novel pillars

Individually, many parts exist elsewhere. The contribution is putting the following three together in one platform and evaluating them as one system. Each pillar is grounded in the team's earlier research ideas.

### 6.1 Pillar 1: Verified compute accounting ("pay for proven work")

**Problem.** As soon as GPUs come from more than one owner (teammates' PCs, partner labs, a marketplace), the platform cannot trust that (a) the GPU is the model claimed, (b) the allocated time was spent on the user's workload, (c) the reported metrics are honest. Run:ai and Slurm do not address this because they assume one trusted operator. Decentralised GPU networks address it, but with heavy machinery (redundant execution, cryptographic proofs) aimed at blockchains.

**Our approach: a layered, cost-aware verification stack** whose output is a per-interval verification score that directly gates billing and scheduling.

| Layer | What it checks | Cost | Grounding |
| --- | --- | --- | --- |
| L1 **Hardware passport** | The GPU is the claimed class | Once, then on drift | Our PTX benchmark kernels through the CUDA Driver API |
| L2 **Timed challenge** ("proof of GPU possession") | A real GPU of that class is present now | Milliseconds, random times | The control plane sends a random seed. The agent must return the result of a memory-hard kernel within a deadline that a CPU or a lower-class GPU cannot meet. |
| L3 **Telemetry physics check** | Metrics are consistent with physics | Free | Power, clocks, SM activity, memory traffic and temperature must agree. Reported high utilisation with idle power, or the reverse, is suspicious. A [2026 preprint](https://arxiv.org/pdf/2611.01150) found a miner that showed 0% SM utilisation while power stayed about double idle. |
| L4 **Workload fingerprint** | The running work matches the declared template | Free | A classifier on the telemetry time series. Recent work reports [98% accuracy separating training from non-training](https://arxiv.org/html/2606.19262) from telemetry alone. |
| L5 **Progress receipts** | Work advanced | Small | The template signs a hash chain of (step, loss, checkpoint hash). Loss curves and checkpoint hashes must be consistent and checkable. |
| L6 **Spot re-execution** | Results are correct | Expensive, so sampled | Re-run a random small slice (one batch or one inference request) on another node and compare within tolerance. Sampling rate follows **reputation**, as in [Proof of Sampling](https://arxiv.org/html/2405.00295): new or low-reputation nodes are checked more often. |

**Outputs**

- Each 10 s interval gets a score and a status: `verified`, `unverified` (missing data), `suspect`, `failed`.
- **Billing** charges only `verified` intervals. Others are held for review (an operator resolves the dispute in the incident queue).
- **Reputation** per node is updated with a Bayesian (Beta) model from challenge results. The scheduler prefers high-reputation nodes for sensitive work.
- **`pact verify`** (§7) shows any user, from a terminal, the evidence for their job: passport, challenge results with timings, physics checks, the progress receipt chain, re-execution results, and a signed summary they can check offline.

**Why this is new for this setting:** we found no allocation platform that ties a layered verification score directly to the scheduler and the credit ledger. This is our main differentiator. It must be shown with an adversarial evaluation (RQ1, §10), not just claimed.

**Honest limits:** software on a machine controlled by a dishonest owner can, in principle, fake telemetry. L2 and L6 do not depend on trusting telemetry, which is why they are in the stack. Real hardware attestation (NVIDIA Confidential Computing on H100) is the production answer and is out of reach for our hardware; we document it as the upgrade path.

### 6.2 Pillar 2: Policy automata and a scheduler shield (from the automata research)

**Problem.** Platforms let admins write policies (quotas, time windows, allowed GPU types, data rules), but they are checked by scattered `if` statements. Nobody can prove that the scheduler never breaks them, and users get vague "pending" messages.

**Our approach** reuses the existing `campus/` compiler:

1. An admin writes rules in plain English or picks a pattern: "Students may not hold more than 2 GPU slices after 22:00", "Inference workloads in project `med` must run only on nodes in site `campus`", "No project may borrow more than 50% of its guarantee for longer than 6 hours", "A node above 85 °C must receive no new work".
2. Each rule becomes an **LTLf formula** and a **monitor automaton** (already implemented for campus rules), and is shown with its source text for review (existing source-span approval).
3. **Shield** ([Alshiekh et al., AAAI 2018](https://ojs.aaai.org/index.php/AAAI/article/view/11797)): before the scheduler commits any action (admit, place, preempt, extend), the action is stepped through all monitors. If any monitor would reach a violating state, the action is blocked and the **counterexample trace** becomes the pending reason. This gives a guarantee that the scheduler, including learned or LLM-assisted policies, never violates an approved rule, with minimal interference.
4. **Runtime verification** of the real system: the event stream (allocations, telemetry, ledger) is replayed through the same monitors by an independent process, which catches violations caused by agents or bugs, not just by the scheduler.
5. **Rule repair** (existing campus idea): when a rule keeps blocking legitimate work, the platform suggests the smallest rule change, tested in the twin.

### 6.3 Pillar 3: Integrity lab, collusion and gaming detection (from the collusion research)

A credit economy with many owners invites gaming. We detect four kinds:

| Behaviour | Example | Detection |
| --- | --- | --- |
| **Price collusion** among producers (marketplace mode) | Producer pricing agents learn to keep prices high and punish undercutting | Learn each agent's strategy as a Mealy machine (AALpy L*, RPNI, Alergia; already in `campus/automata.py`). Search the learned automata for reward-punishment cycles. Recent work shows that [Q-learning pricing can sustain supra-competitive prices through punishment](https://eprints.soton.ac.uk/510359/1/MS20230748-main-20251027.pdf) and studies [mitigating retaliatory collusion](https://arxiv.org/pdf/2609.20548). Using learned automata to detect it in a compute market is our angle. |
| **Wash trading / credit minting** | A consumer and a producer collude: fake jobs on the producer's GPU move project credits to the producer | Graph analysis of the ledger: cycles and unusually dense pairs. Combined with Pillar 1: wash jobs tend to fail fingerprint and progress checks. |
| **Hoarding** | A user keeps an allocated GPU idle "just in case" | `allocated_but_idle` check, then a warning, then reclaim after an admin-set timeout. Run:ai offers idle timeouts too; we add the evidence trail and credit consequences. |
| **Sybil quota gaming** | One person makes several accounts to get more fair share | Identity verification, device and IP correlation in the directory, fair share per verified person |

The Integrity page shows each detection with evidence and a review workflow. Researchers can run the same detectors on synthetic markets in the twin.

### 6.4 Supporting pillar: energy and carbon awareness (from the energy research)

- **Measured energy** per workload from the NVML energy counter (not estimated from TDP). Shown as kWh, energy per sample and estimated CO₂.
- **Power-capping advisor** in the spirit of [Zeus](https://pytorch.org/blog/zeus/): on recurring templates, the agent tries a few power limits during the first minutes and recommends the one with the best energy-time trade-off. The user can accept it for a credit discount.
- **Carbon-aware deferral** for `batch` workloads with a deadline: start when grid intensity is low. Grid signals: [Electricity Maps free API](https://electricitymaps.com/free-tier) (non-commercial, latest values and 24 h history; zone coverage for India must be checked), the existing NESO Great Britain connector, and WattTime historical data.
- **Energy budget** as an optional extra limit per project.

---

## 7. The `pact` command-line interface

Two CLIs: `pact` for people and `pact-agent` for node owners. Both use API tokens. All output is human-readable by default and `--json` for scripts.

```text
# sign in and identity
pact login                         # browser or device-code flow, stores a scoped token
pact whoami
pact token create ci-bot --scope workloads:submit --expires 30d

# capacity
pact nodes ls [--pool A100] [--state ready]
pact gpus ls --free
pact slices ls --node lab-a100-01
pact pools ls

# allocations
pact alloc request --gpus 2 --profile 3g.40gb --pool A100 --for 6h --reason "thesis run"
pact alloc ls
pact alloc extend <id> --by 2h
pact alloc release <id>

# workloads
pact run resnet50-train --dataset imagenette --epochs 20 --alloc <id>
pact submit -f job.yaml
pact ps                            # like docker ps / runai list
pact describe <job>                # including pending reason and shield counterexample
pact logs -f <job>
pact top <job>                     # live nvidia-smi-like view: util, mem, power, temp, samples/s, credits/s
pact cancel <job>
pact connect <workspace>           # SSH or Jupyter through the agent tunnel

# verification ("is my work really being done?")
pact verify <job>                  # passport, challenges, physics checks, receipts, re-execution, score
pact verify <job> --challenge-now  # ask the control plane to send a fresh timed challenge
pact verify --evidence evidence.json --offline   # check signatures and the receipt chain without the server
pact receipts <job>                # the progress hash chain

# credits and usage
pact credits                       # balance, holds, burn rate, projected exhaustion
pact usage --project vision --since 7d [--csv]

# monitoring
pact status                        # Sentinel service grid
pact alerts [--ack <id>]

# admin
pact admin users ls | show <user> | suspend <user> | reset-mfa <user>
pact admin quota set vision --pool A100 --guaranteed 2 --limit 4 --weight 2
pact admin budget set vision --monthly 2000 --burn-limit 60/h
pact admin grant asha --gpus 2 --profile 3g.40gb --from "2026-12-12 09:00" --to "2026-12-19 18:00"
pact admin node drain <node> --reason "fan noise"
pact admin mig set <gpu> --profiles 3g.40gb,3g.40gb
pact apply -f cluster.yaml         # declarative nodes, pools, quotas
pact audit verify                  # check the hash chain

# twin
pact twin start --trace helios --scale 64 --speed 60x
pact twin whatif --quota-file new-quotas.yaml --days 7
```

Because everything runs on Kubernetes, admins and advanced users can cross-check PACT with standard tools:

```text
pact kubeconfig --project vision --ttl 8h    # short-lived, namespace-scoped kubeconfig
kubectl get nodes -L pact.io/provenance,nvidia.com/gpu.product
kubectl get queues                            # KAI queues = departments and projects
kubectl -n vision get pods,podgroups
kubectl -n vision describe pod <pod>          # KAI scheduling events and PACT shield reasons
kubectl top pod -n vision
```

`pact-agent enroll --token ...`, `pact-agent run`, `pact-agent doctor` (driver, CUDA, Docker and NVML checks), `pact-agent reclaim` (owner takes their GPU back), `pact-agent benchmark`.

---

## 8. Digital twin: simulation from real data

**Purpose:** show a realistic, large, live cluster (hundreds of GPUs, MIG, failures, many users) that we cannot own, and test policies before applying them.

**Inputs**

| Input | Use | Real-time? |
| --- | --- | --- |
| [Alibaba GPU traces](https://github.com/alibaba/clusterdata) (v2020 PAI: two months, about 6,500 GPUs; the existing v2023 import) | Job arrivals, sizes, durations, GPU requests | Replayed |
| [Helios traces](https://github.com/S-Lab-System-Group/HeliosData) (SenseTime, 4 clusters, 6 months, about 3.36 M jobs) | Large multi-GPU training jobs, queueing behaviour | Replayed |
| Microsoft Philly trace (per-minute GPU utilisation, Oct 2017) | Realistic utilisation curves, including idle allocated GPUs | Replayed |
| [Delta GPU resilience study](https://arxiv.org/html/2503.11901v4) | Error rates by XID class, A100 vs H100, job-kill probability | Parameters |
| NVIDIA spec sheets + our team-GPU measurements | Power, clocks, throughput per workload class | Calibration |
| [Electricity Maps](https://electricitymaps.com/free-tier), NESO GB | Grid carbon intensity | **Live** |
| [Vast.ai offer search](https://docs.vast.ai/api-reference/search/search-offers) and its hourly public pricing feed | Market price index for GPU models, used to set and sanity-check the rate card and marketplace prices | **Live / hourly** |
| Real team agents | Real telemetry joins the same dashboards | **Live** |

**Engine**

- Discrete-event simulation with a **speed factor** (1× = real time, for demos with real nodes; 60× or more for studies).
- Each simulated node is a **KWOK node** with GPUs from the fake GPU operator, so it is a real Kubernetes node to KAI, `kubectl`, the CLI and the UI, labelled `simulated`. The **twin driver** turns trace jobs into real Jobs on these pools and sets the fake operator's utilisation annotations from the telemetry models. The fake operator does not yet export MIG metrics, so the twin driver fills those.
- Telemetry generator per (GPU model, workload class): power, utilisation, clocks and temperature come from calibrated models plus noise, calibrated against the team's real GPUs (RQ5 measures the error).
- **Failure injection** from the Delta rates: XID events, nodes falling off the bus, thermal throttling, network partitions.
- **Adversarial producers** (for RQ1): nodes that lie about their GPU, idle while billing, replay old telemetry, run a cheaper workload, or run on CPU.
- **What-if mode:** start a throwaway KWOK cluster (k3d) with a copy of the real queues, policies and node inventory, apply a proposed quota, policy or rate change, and run a week in minutes. The result (wait times, utilisation, violations, credit flows) is shown before the admin applies the change.

**Honesty rules:** simulated values carry `provenance=simulated` everywhere; reports separate real and simulated; each twin run records its seed, inputs and data hashes (the existing manifest approach).

---

## 9. Hybrid federation: using teammates' GPUs through a hosted Kubernetes cluster

**Can a hosted server use GPUs at other locations?** Yes. The server does not touch the GPU directly. It runs the Kubernetes control plane and schedules pods; the node next to each GPU (a k3s agent or the PACT bridge agent) runs them. This is how Run:ai, Slurm and decentralised GPU networks work. GPU-over-IP (rCUDA, [SCUDA](https://github.com/kevmo314/scuda)) sends every CUDA call over the network, so it is slow over the internet and experimental; it stays an optional experiment.

**Topology**

```
                         Internet
 ┌──────────────────────────────────────────────────┐
 │ Hosted VM: k3s server                            │  public: HTTPS 443 only (Caddy or Traefik + Let's Encrypt)
 │ PACT API/console, controllers, webhook, KAI,     │  private: Kubernetes API 6443 on the Tailscale network only
 │ KWOK + fake GPU operator (simulated pools),      │
 │ Prometheus, MinIO;  DB on Neon                   │
 └───────────────▲───────────────────▲──────────────┘
                 │ Tailscale mesh    │ outbound HTTPS/WSS (bridge mode can also use Tailscale)
   ┌─────────────┴──────┐   ┌────────┴──────────────┐
   │ Teammate on Linux  │   │ Teammate on Windows   │
   │ k3s agent          │   │ pact-agent            │
   │ GPU Operator       │   │ (virtual kubelet)     │
   │ = native node      │   │ = bridge node         │
   └────────────────────┘   └───────────────────────┘
```

**Hosting options (all free; any paid step needs your approval)**

| Option | Notes |
| --- | --- |
| Oracle Cloud Always Free Arm VM running k3s server | Free; reported 2026 allowance about 2 OCPU / 12 GB. Check that KAI, KWOK and the fake GPU operator publish arm64 images (Phase 0). Sign-up asks for a card for verification. |
| Oracle free basic OKE cluster | Free managed control plane; but joining home machines to OKE is harder than to k3s. Not recommended. |
| GitHub Student Developer Pack credits (DigitalOcean or Azure for Students), x86 VM | Avoids Arm image problems |
| A teammate's always-on Linux PC as k3s server + Cloudflare Tunnel or Tailscale Funnel for the public console | Free, easiest to start, good for the first weeks |
| Tailscale Personal (free) or self-hosted Headscale | Mesh network for k3s; one tailnet with reusable, tagged auth keys for the four machines |

**End-to-end test plan on the team's machines**

1. Phase 0 smoke test on a laptop: k3d cluster + KAI + KWOK + fake GPU operator; submit a fractional and a gang workload to simulated A100s; read KAI's events.
2. Bring up the hosted k3s server. Each Linux teammate joins with `k3s agent --vpn-auth ...` and installs the GPU Operator; each Windows teammate runs `pact-agent doctor` then `pact-agent enroll`. The passport benchmark runs and every node appears in `kubectl get nodes` and in the console.
3. Admin creates departments, projects and quotas in the console; check that KAI queues match (`kubectl get queues`).
4. Run each catalogue template on each GPU kind. Check live telemetry latency (target under 2 s from GPU to browser), metering, credits and checkpoints.
5. **Failure drills:** cut a node's network mid-job (node NotReady, pods evicted after a short toleration, Job recreated from checkpoint elsewhere), owner reclaim, grant expiry, budget hard limit, laptop sleep, KAI reclaim of borrowed GPUs.
6. **Verification drills:** run adversarial agent modes on a bridge node (fake GPU name, replayed telemetry, idle while billing) and confirm the score drops and billing stops.
7. **Distributed training** across two or three native nodes over Tailscale with a PodGroup gang; record all-reduce time to show why topology-aware placement matters.
8. Mixed demo: four real GPUs and a 256-GPU simulated cluster (KWOK) in one console and one `kubectl get nodes`, scheduled by one KAI.

**Security for running other people's code on personal machines:** catalogue templates only by default (signed images with pinned dependencies). Custom images only for projects the owner trusts. Pods run with Pod Security "restricted" (no privileged containers, no host paths, read-only root, non-root user), a `NetworkPolicy` allow-list, and resource limits. Node owners can taint their node to stop new work and see and kill anything on it. Teammates' nodes carry a taint that only PACT-admitted workloads tolerate.

---

## 10. Research questions (what we will measure)

| RQ | Question | Method | Baselines | Metric |
| --- | --- | --- | --- | --- |
| RQ1 | Can layered verification catch dishonest providers at low cost? | Twin plus real nodes with 6 adversary types | Telemetry-only checks; fixed-rate re-execution | Detection rate, false positives, time to detect, verification overhead (% GPU time), credits wrongly paid |
| RQ2 | Does the policy shield remove violations at an acceptable cost? | Twin with trace workloads and 10–20 compiled rules | Unshielded heuristic, unshielded RL or LLM scheduler | Violations (target 0 with shield), utilisation, wait time, number of blocked actions |
| RQ3 | Can learned automata detect collusion and wash trading earlier than price screens? | Synthetic markets with Q-learning, rule-based and LLM agents; injected wash-trading rings | Price-level screens, the [clustering approach](https://ps.stat.gov.pl/ps/OnlineFirst/PS_3_2026_Siegieda_www.pdf), graph-only detection | Precision, recall, rounds to detection |
| RQ4 | What do measured-energy power caps and carbon deferral save? | Real templates on team GPUs; twin at scale | Default power limit, no deferral | kWh, gCO₂, job completion time, credits |
| RQ5 | How faithful is the twin? | Same templates real and simulated | — | Error in power, utilisation, runtime distributions |

All research numbers are reported only after they are reproduced from a fixed seed and saved inputs (existing project rule).

---

## 11. Designer questions and answers

Thinking as the person who has to run this platform, these are the questions that come up and how the design answers them.

**Identity and access**

1. *How does an admin know a new user is a real student or staff member?* Sign-in with the college Google domain (OIDC) or email verification against an allowed domain, plus optional admin approval. Unverified accounts get no GPU quota.
2. *A user lost their phone with the MFA app.* Recovery codes, or admin MFA reset with an audit entry and forced re-enrolment.
3. *A leaked API token is being used.* Tokens are scoped and have expiry. The directory shows last-used time and IP. One click revokes the token and all sessions.
4. *A student leaves the course.* Deactivate: running workloads get a checkpoint signal and end; data is kept for the retention period; credits return to the project.

**Allocation and scheduling**

5. *Two admins grant the same GPU for the same hours.* Reservations are checked in one database transaction with row locks on the slice calendar (the existing contention tests are extended). The second grant fails with the conflict shown.
6. *A user requests 4 GPUs as a gang but only 3 are free.* Gang waits with a timeout and holds nothing, so it cannot deadlock other jobs. Pending reason shows `GANG_WAIT(3/4)`.
7. *A project with guaranteed quota is blocked by borrowers.* Reclaim preempts borrowers after a checkpoint grace period, newest and lowest priority first.
8. *Preemption loses hours of training.* Templates checkpoint every N minutes, and preemption sends a checkpoint signal first. Lost work is bounded by N and reported.
9. *MIG fragmentation: free capacity exists but no profile fits.* Bin-pack placement, MIG-aware slot rules and optional defragmentation of preemptible slices. The UI shows fragmentation.
10. *Someone books a GPU and leaves it idle.* `allocated_but_idle` check, warning, then reclaim after the admin's timeout. Idle hours appear in their usage report.
11. *Why is my job pending?* Every pending job has a structured reason. For policy blocks, the automaton counterexample is shown in plain words.
12. *Interactive vs batch fairness?* Separate priority classes with their own limits. Interactive is small and non-preemptible; batch fills the gaps.
13. *Clock differences between agents and server?* Server time is the source of truth for leases. Agents report their offset; large drift raises a check.
14. *Network partition: the agent keeps running but the server thinks it is dead.* Fence tokens (already implemented): after the lease expires, the old attempt's reports are rejected, so a job is never double-charged or double-counted. The agent stops work when it cannot renew its lease.

**Credits**

15. *A job runs past the user's budget.* Holds are taken at admission. The live meter stops at the hard limit with a checkpoint and suspend.
16. *Credits for a half GPU on a slow laptop vs a big A100?* Slice weight × measured performance factor.
17. *Can credits be created or lost by a bug?* Double-entry ledger with idempotency keys; a nightly reconciliation job checks that the sum is zero and that meter intervals match ledger entries.
18. *Disputes: the job failed because the node failed.* Failed or unverified intervals are not charged. Node-caused failures refund the last interval automatically.
19. *Should prices move with demand?* Optional congestion multiplier, capped, shown up front in the quote. Off by default for a college.

**Monitoring and operations**

20. *A node goes down at 2 a.m.* Sentinel moves it to HARD CRITICAL after retries, the event handler drains it and requeues workloads, the on-call gets a notification, and an incident is opened.
21. *Alert storms.* Host dependencies, flapping detection, acknowledgements and downtime windows.
22. *Planned driver update.* Schedule downtime, drain (no new work, running work finishes or checkpoints), update, burn-in benchmark, return to service.
23. *A GPU is silently slower (thermal or a failing fan).* Passport drift check: periodic benchmark compared with the stored passport; also throttle-reason checks.
24. *How much telemetry can we store?* 1 Hz raw kept 48 h, 10 s for 30 days, 1 min for a year. About 4 KB per GPU per second batched; fine for hundreds of simulated GPUs on PostgreSQL with partitions. Load-tested in Phase 8.

**Trust and security**

25. *The node owner lies about the GPU.* Passport plus timed challenges.
26. *The node owner bills for idle time.* Physics checks, fingerprint, receipts, sampled re-execution, so unverified time is not paid.
27. *A user's code tries to read the owner's files.* Containers with no host mounts and a read-only root; catalogue-only by default on personal machines.
28. *A user tries to mine crypto on an allocation.* Workload fingerprint and physics checks flag it; the policy shield can stop it.
29. *The control plane is compromised.* Agents only accept signed instructions, node keys are per node, and the audit chain shows tampering. Backups follow `BACKUP_RESTORE.md`.

**Simulation honesty**

30. *Will evaluators think simulated data is real?* Everything simulated is labelled, kept in separate totals and exported with its seed and inputs.
31. *How do we know the twin is realistic?* RQ5 measures error against real team GPUs, and trace inputs are hashed.

**Product**

32. *How does a new user get started in 5 minutes?* Guided first run: `pip install`, `pact login`, `pact run gemm-burn --for 10m`, `pact top`, `pact verify`.
33. *What if a department wants its own cluster?* Virtual cluster with its own queue and quota, inside the global limits.
34. *Can this run on a company's existing Kubernetes cluster?* Yes. PACT installs with a Helm chart next to KAI; nodes with the GPU Operator are native nodes.

**Kubernetes-specific**

35. *A teammate's laptop drops off the network: how fast is work moved?* The node goes NotReady when its Lease stops; PACT workloads carry a short `not-ready` toleration (for example 60 s instead of the default 300 s), so pods are evicted and their Jobs restart from checkpoint on another node. Fence tokens stop the old pod's reports being counted if it comes back.
36. *Do users need to learn `kubectl`?* No. The console and `pact` CLI cover everything; `kubectl` is optional for verification and for advanced users with a scoped kubeconfig.
37. *Can a user bypass PACT and create pods directly?* Project namespaces only accept workloads that pass the admission webhook, RBAC gives users no rights outside their namespace, and teammates' nodes are tainted so only PACT-admitted pods tolerate them.
38. *What if KAI and PACT disagree about quota?* KAI queues are generated from PACT's database by a controller and re-synced every minute; manual edits to queues are reverted and logged in the audit chain.
39. *What if the control-plane VM dies?* Running pods keep running on their nodes; the k3s datastore and PostgreSQL are backed up (k3s etcd snapshots, Neon point-in-time restore), and metering resumes from pod state after restart.

---

## 12. Console redesign

Organised by role. Every page answers "what is happening now and what do I need to do".

**Admin and operator**

- **Fleet overview:** a live heat-map of every GPU (colour = utilisation, outline = health, badge = real or simulated), totals (allocated, used, idle, verified), active alerts, credit burn across the organisation, grid carbon now.
- **Nodes and GPUs:** inventory table, node detail with live charts, slices diagram (MIG layout drawn as blocks), passport and reputation, lifecycle actions.
- **Allocations:** Gantt timeline per GPU, pending queue with reasons, grant wizard.
- **Projects and quotas:** organisation tree, quota and borrowing bars per pool, fair-share standings.
- **Users and identity:** directory and the user detail page from §5.1.
- **Credits and billing:** budgets, burn rates, projected exhaustion, ledger, reconciliation status, rate card editor.
- **Monitoring (Sentinel):** service grid, alert list, downtime calendar, incident queue.
- **Trust and verification:** per-node reputation, challenge history, disputes.
- **Integrity lab:** collusion, wash trading, hoarding detections with evidence.
- **Policies:** rules with their automata, shield statistics, counterexamples, rule-repair suggestions.
- **Energy and carbon:** kWh, CO₂, power-cap savings.
- **Twin:** start and stop scenarios, speed, what-if results.
- **Audit log:** searchable, with chain verification status.

**Consumer:** my allocations and workloads, submit wizard (template, slice, duration, quote, policy preview), live job view (the `pact top` data plus logs, checkpoints, verification badge), credits and usage, tokens and SSH keys, CLI quick start.

**Producer:** my nodes (health, passport, reputation), availability calendar and owner limits, **Reclaim my GPU** button, earnings, what is running on my machine right now.

The existing research pages move under a **Research** section, so nothing is lost.

---

## 13. Implementation plan

Assumptions: 4 team members, about 10 weeks of part-time work. Each phase ends in a demo. Kubernetes comes first so that the Run:ai-level basics (queues, quotas, fractions, gangs) work early on simulated GPUs, and every later feature is built on that base. Dates are placeholders until you confirm the deadline.

### Phase 0: Kubernetes foundations (week 1)

- Everyone installs Docker Desktop and k3d (or kind). A `make dev-cluster` (PowerShell script `scripts/dev-cluster.ps1`) creates a local cluster with KAI, KWOK, the fake GPU operator (two simulated pools: 8×A100-80GB with MIG, 8×H100), Prometheus and MinIO.
- **Spike tests (go/no-go):** arm64 images for KAI, KWOK and the fake GPU operator (for the Oracle Arm VM); a fractional (`gpu-fraction`) and a gang (PodGroup) workload on simulated GPUs; reading KAI's scheduling Events; a validating webhook on `pods/binding` with KAI's binder; the WSL2 GPU path on one Windows laptop (if it works, that teammate can be a native node).
- New branch; `pact/v2/` package next to the existing code; `/api/v1` keeps working.
- Migrations 0009+: organisation tree, users profile fields, MFA, API tokens, SSH keys, session history; node registry mirror (lifecycle, passport, provenance); grants; budgets and rate card; telemetry rollups; checks, alerts, downtime; verification challenges, results, reputation; hash-chained audit.
- **Demo:** a laptop running a 16-GPU simulated cluster scheduled by KAI; spike results written up.

### Phase 1: Identity, organisation tree and queue sync (weeks 1–2)

- User directory, MFA (TOTP via `pyotp`), API tokens with scopes, sessions and revoke, login history, suspend, invite and bulk CSV, scoped RBAC, hash-chained audit.
- Organisation → department → project in PACT, synced by a kopf controller to KAI parent and leaf queues, namespaces, ResourceQuotas and NetworkPolicies.
- Optional Google OIDC (needs a Google Cloud OAuth client; your approval).
- **Demo:** admin creates a department and project in the console and sees the KAI queues appear in `kubectl get queues`; `pact login`, `pact whoami`.

### Phase 2: Workloads through KAI, grants and quotas (weeks 2–4)

- API creates Jobs, Indexed Jobs + PodGroups, StatefulSets (workspaces) and Deployments (inference) with KAI labels and annotations.
- Time-bound grants controller (raise and drop leaf-queue quota on schedule), extensions, expiry warnings and checkpoint signal.
- Pending reasons: merge KAI Events with PACT reasons; `pact describe`.
- Allocation Gantt and quota bars in the console.
- **Demo:** admin grants "2× `3g.40gb` for 3 hours"; borrowing and reclaim between two projects on simulated A100s; `pact describe` explains a pending gang.

### Phase 3: Real nodes (weeks 3–5)

- Hosted k3s server with Tailscale; native Linux teammates join with GPU Operator and dcgm-exporter.
- **Bridge agent** (`pact-agent`): Node object and Lease heartbeat, pod watch and execution (Docker or venv), pod status, NVML telemetry exporter with dcgm-compatible names, passport benchmark with PTX kernels, owner limits and reclaim (taint plus checkpoint), memory caps.
- Policy shield webhook, first version: admission checks for budget, grant and simple rules; test the `pods/binding` path.
- **Demo:** all four team GPUs in `kubectl get nodes` and in the live fleet heat-map next to simulated pools.

### Phase 4: Workload catalogue (weeks 4–6)

- Container images and venv templates: ResNet-50, DistilBERT, LLM inference, LoRA, Stable Diffusion, GEMM burn, embeddings, `torchrun` DDP, JupyterLab; progress SDK; checkpoints to MinIO; logs streaming.
- **Demo:** 30–90 minute real jobs with live throughput; preemption by KAI reclaim and resume from checkpoint.

### Phase 5: Credits and metering (weeks 5–6)

- Rate card, performance factors from passports, holds at admission (webhook), 10 s metering from pod lifecycle and Prometheus, producer payouts, budgets, burn-rate and hard limits (suspend Job after checkpoint), projections, nightly reconciliation, usage reports and CSV.
- **Demo:** live burn rate; hard limit suspends a job; ledger reconciles to zero.

### Phase 6: Sentinel monitoring (weeks 6–7)

- Checks over Prometheus data and node conditions; SOFT/HARD, flapping, dependencies, acknowledgements, downtime; notifications (in-app plus webhook); event handlers (cordon and drain, requeue, incident); Grafana dashboards in the repo.
- **Demo:** disconnect a teammate's node; watch SOFT → HARD, cordon, pods rescheduled by KAI, incident opened.

### Phase 7: Verified compute (weeks 6–8)

- Timed challenge kernel as a short high-priority pod (native and bridge nodes); physics consistency rules; fingerprint classifier; progress receipt chain; sampled re-execution on another node; Beta reputation (exported as a node label that placement can prefer); billing gate and disputes; `pact verify`, offline verification.
- **Demo:** an adversarial bridge agent on a real laptop is caught and stops being paid.

### Phase 8: Digital twin at scale (weeks 5–8, in parallel)

- Twin driver: trace loaders (Alibaba v2020, Helios, Philly) turned into Jobs on KWOK pools; utilisation annotations from calibrated models; Delta-rate failure injection (node conditions, taints, XID events in the fake exporter); adversary modes; live carbon and GPU-price feeds; time compression; what-if mode (a second, throwaway KWOK cluster with a copy of queues and policies).
- Load test: 256–1024 simulated GPUs against the hosted control plane.
- **Demo:** 4 real + 256 simulated GPUs in one console; what-if of a quota change.

### Phase 9: Policy shield and integrity lab (weeks 7–9)

- Full shield: campus compiler automata in the webhook and as an independent runtime monitor on the event stream; counterexample reasons; rule-repair suggestions tested in the twin.
- Integrity detectors: automata-based collusion (extend existing), ledger graph wash-trading, hoarding (idle GPU from metrics), sybil signals.
- **Demo:** a rule blocks a placement with a readable counterexample; a wash-trading ring is flagged.

### Phase 10: Console, CLI polish, research runs, deployment (weeks 8–10)

- Role-based console pages (§12), full `pact` CLI, Helm chart for PACT itself, docs (`DEPLOYMENT.md`, `HANDOFF.md`, demo guide), hosted deployment with TLS, team drills (§9), RQ1–RQ5 runs with saved evidence, report.

### Stretch

Real MIG and HAMi-core on a rented A100 for one day (paid; only with approval), Kueue as an alternative admission layer for comparison, SCUDA GPU-over-IP experiment, NVIDIA confidential-computing attestation write-up, federation between two clusters.

### Team split (suggested)

| Member | Area |
| --- | --- |
| A | Backend core: identity, RBAC, queue sync and grants controllers, credits |
| B | Bridge agent, NVML and CUDA kernels, native-node setup, workloads, verification layers |
| C | Console (all pages), CLI UX, docs and demo |
| D | Cluster ops (k3s, KAI, KWOK, Prometheus, Helm), digital twin, Sentinel, policy shield and integrity lab, research runs |

### Testing

- Unit and integration tests with pytest (keeping the existing 265 passing); a fake Kubernetes API for controller unit tests.
- **Cluster tests in CI** on GitHub Actions (free for this repo) with kind + KAI + KWOK + fake GPU operator: submit workloads and assert queue, placement and admission outcomes.
- Property tests for the ledger (sum always zero) and for the shield (no admitted or bound pod ever violates an approved rule).
- Bridge-agent tests with a fake NVML.
- Twin determinism tests (same seed, same output).
- End-to-end drills on real team GPUs (§9).

### What gets rewritten vs kept

| Area | Plan |
| --- | --- |
| `runner.py`, `gpu_task.py` | Replaced by the bridge agent (reuses lease, fence and journal ideas) and container images |
| `cuda_driver.py` | Extended with benchmark and challenge kernels; used by the bridge agent and a challenge image |
| Placement in `api.py`, `market.py` | Placement moves to KAI. Existing code stays as baselines for the scheduler study. |
| `scheduler_baselines.py` | Kept; RQ2 compares KAI + shield against these and KAI without shield |
| `credits.py` | Extended (rates, metering, limits) |
| `campus/` | Kept; becomes the webhook's automata engine and the integrity lab |
| `api.py` v1 routes | Kept until the new console replaces each page, then retired |
| Frontend | New page structure; existing components and research pages reused |

---

## 14. Risks and open decisions

**Risks**

| Risk | Mitigation |
| --- | --- |
| Scope is very large for one semester | Phases deliver a working demo each; KAI removes the need to write a scheduler; pillars 1 and 2 are the priority; integrity lab and stretch goals can shrink |
| Kubernetes learning curve for the team | Phase 0 gives everyone the same local cluster script; member D owns cluster ops; the console and `pact` CLI hide Kubernetes from ordinary users |
| Windows GPUs and the GPU Operator (WSL2 support is partial) | Bridge nodes; any teammate who can dual-boot Linux becomes a native node; spike-test WSL2 in Phase 0 |
| KAI GPU fractions on bridge nodes | Bridge nodes offer whole GPU or time-slice only; real fractions on native Linux nodes; fractions and MIG at scale on simulated nodes |
| KAI memory isolation off by default (`NonMemoryEnforced`) | HAMi-core mode on native nodes if it installs; memory watch in metering; label the isolation level of every slice in the UI |
| `pods/binding` webhook may not suit KAI's binder | Fallback: inject node affinities and taints at admission so KAI cannot pick a forbidden node |
| k3s Tailscale integration is experimental | Fallback: Tailscale installed separately on each machine, k3s pointed at Tailscale IPs |
| Free Arm VM: small allowance, possible missing arm64 images | x86 student-credit VM or a teammate's always-on PC as server |
| Laptops sleep, overheat or are needed by their owners | Short node-NotReady toleration, checkpoints, owner reclaim; the twin carries the scale |
| Telemetry can be faked by a dishonest owner | L2 challenges and L6 re-execution do not trust telemetry; hardware attestation documented as the production path |
| Live data APIs change or limit access | Cached snapshots with timestamps; fall back to replay |

**Decisions needed from you**

1. **Deadline** for the final evaluation, so the 10-week phases can be dated or compressed.
2. **Teammates' machines:** GPU models and OS, and whether anyone can dual-boot Linux (native node) or only run Windows (bridge node). Can everyone install Docker Desktop?
3. **Hosting:** Oracle free Arm VM, student-credit x86 VM, or a teammate's always-on PC with a tunnel to start.
4. **Tailscale:** free Personal plan under one team account, or self-hosted Headscale.
5. **Sign-in:** add Google sign-in for the college domain, or keep username, password and TOTP.
6. **Marketplace:** keep producer pricing (needed for the collusion research) as an optional "federation mode", with admin-managed allocation as the main mode. This plan assumes yes.
7. **Scope priority** if time runs short: verified compute, then the shield, then the integrity lab.

---

## 15. Sources

Platforms and tools
- NVIDIA Run:ai: [scheduler concepts](https://run-ai-docs.nvidia.com/saas/platform-management/runai-scheduler/scheduling/concepts-and-principles), [how the scheduler works](https://run-ai-docs.nvidia.com/self-hosted/platform-management/runai-scheduler/scheduling/how-the-scheduler-works), [projects](https://run-ai-docs.nvidia.com/self-hosted/platform-management/aiinitiatives/organization/projects), [over-quota](https://run-ai-docs.nvidia.com/self-hosted/2.21/platform-management/runai-scheduler/scheduling/quick-starts/over-quota), [architecture](https://docs.nvidia.com/run-ai/self-hosted/documentation/getting-started/architecture), [GPU profiling metrics](https://run-ai-docs.nvidia.com/self-hosted/platform-management/monitor-performance/gpu-profiling-metrics), [Run:ai open source release](https://developer.nvidia.com/blog/nvidia-runai-is-now-open-source-as-part-of-nvidia-dsx-ai-factory-platform/)
- [KAI Scheduler on GitHub](https://github.com/NVIDIA/KAI-Scheduler), [KAI at CNCF](https://www.cncf.io/projects/kai-scheduler/)
- Nagios Core 4: [state types](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/4/en/statetypes.html), [service checks](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/4/en/servicechecks.html), [active checks](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/4/en/activechecks.html)
- servers.com: [AI Compute](https://servers.com/products/ai-compute), [API reference](https://www.servers.com/docs/api-reference/)
- GPU sharing: [AKS GPU partitioning](https://learn.microsoft.com/azure/aks/concepts-gpu-partitioning), [GKE GPU sharing](https://docs.cloud.google.com/kubernetes-engine/docs/concepts/timesharing-gpus?hl=en), [NVIDIA on consolidating GPU workloads](https://developer.nvidia.com/blog/maximize-ai-infrastructure-throughput-by-consolidating-underutilized-gpu-workloads/), [HAMi](https://raw.githubusercontent.com/project-hami/hami/master/README.md)
- Kueue and Volcano: [Kueue on GPU clusters](https://docs.together.ai/docs/kueue-on-gpu-clusters), [Volcano on GPU clusters](https://docs.together.ai/docs/volcano-on-gpu-clusters), [Kueue with DRA](https://developers.redhat.com/articles/2026/10/02/smarter-gpu-sharing-how-red-hat-build-of-kueue-works-with-dynamic-resource-allocation)
- Telemetry: [DCGM exporter metrics](https://docs.nvidia.com/datacenter/dcgm/latest/reference/dcgm-exporter-metrics.html), [DCGM field IDs](https://docs.nvidia.com/datacenter/dcgm/latest/dcgm-api/dcgm-api-field-ids.html), [DCGM profiling](https://docs.nvidia.com/datacenter/dcgm/latest/learn/modules/profiling.html), [nvidia_gpu_exporter metrics](https://raw.githubusercontent.com/utkuozdemir/nvidia_gpu_exporter/main/docs/METRICS.md)
- Kubernetes: [k3s distributed and Tailscale networking](https://docs.k3s.io/networking/distributed-multicloud), [KAI queues](https://github.com/kai-scheduler/KAI-Scheduler/blob/main/docs/queues/README.md), [KAI GPU sharing](https://github.com/kai-scheduler/KAI-Scheduler/blob/main/docs/gpu-sharing/README.md), [KAI quickstart](https://github.com/kai-scheduler/KAI-Scheduler/blob/main/docs/quickstart/README.md), [fake GPU operator](https://github.com/run-ai/fake-gpu-operator), [NVIDIA fake GPU operator guide](https://docs.nvidia.com/nvcf/compute-plane/fake-gpu-operator), [KWOK](https://kwok.sigs.k8s.io/), [Virtual Kubelet](https://virtual-kubelet.io/), [kopf](https://github.com/nolar/kopf), [device plugin on WSL2 issue](https://github.com/NVIDIA/k8s-device-plugin/issues/332), [Oracle Always Free resources](https://docs.oracle.com/iaas/Content/FreeTier/resourceref.htm), [Oracle free tier cut report](https://infoq.com/news/2026/07/oracle-cloud-free-tier-limits/)
- Remote GPUs: [Tailscale AI infrastructure access](https://tailscale.com/docs/use-cases/ai-infrastructure-access), [SCUDA](https://github.com/kevmo314/scuda), [rCUDA](https://en.wikipedia.org/wiki/RCUDA)

Data
- [Alibaba clusterdata](https://github.com/alibaba/clusterdata), [HeliosData](https://github.com/S-Lab-System-Group/HeliosData), [Helios paper](https://arxiv.org/pdf/2109.01313)
- [Characterizing GPU Resilience (Delta)](https://arxiv.org/html/2503.11901v4), [Ampere GPU memory errors](https://arxiv.org/html/2508.03513v2)
- [Electricity Maps free tier](https://electricitymaps.com/free-tier), [WattTime data plans](https://watttime.org/docs-dev/data-plans/)
- [Vast.ai search offers API](https://docs.vast.ai/api-reference/search/search-offers), [Vast.ai pricing](https://docs.vast.ai/guides/instances/pricing.md)

Research
- Verification: [Verde](https://arxiv.org/html/2502.19405v1), [Proof of Sampling](https://arxiv.org/html/2405.00295), [VeriLLM](https://arxiv.org/html/2509.24257v1), [Hyperbolic PoSP overview](https://hyperbolic.ai/blog/deep-dive-into-hyperbolic-proof-of-sampling)
- Workload detection: [Detecting hidden ML training with zero-overhead telemetry](https://arxiv.org/html/2606.19262), [edge AI anomaly detection (miner signature)](https://arxiv.org/pdf/2611.01150), [stealthy mining detection](https://arxiv.org/abs/2508.01995), [PNNL anomalous computation fingerprinting](https://www.pnnl.gov/publications/fingerprinting-anomalous-computation-rnn-gpu-accelerated-hpc-machines), [hardware-centric inefficiency detection](https://arxiv.org/pdf/2510.26008)
- Scheduling: [Gao et al. survey](https://arxiv.org/abs/2205.11913), [Tesserae](https://arxiv.org/pdf/2508.04953), [resource allocation survey](https://arxiv.org/html/2406.08115v1), [KACE](https://www3.cs.stonybrook.edu/~anshul/socc24_kace.pdf), [GPU interference one level deeper](https://arxiv.org/html/2501.16909v3), [MISO](https://arxiv.org/pdf/2207.11428), [Mosaic](https://arxiv.org/pdf/2610.07504)
- Safe scheduling: [Safe RL via shielding](https://ojs.aaai.org/index.php/AAAI/article/view/11797), [shielded RL for edge DL scheduling](https://arxiv.org/pdf/2206.00774)
- Collusion: [Q-learning collusion (Southampton)](https://eprints.soton.ac.uk/510359/1/MS20230748-main-20251027.pdf), [collusion under demand shocks](https://export.arxiv.org/pdf/2502.15084), [collusion depends on the algorithm](https://export.arxiv.org/pdf/2503.11270), [test-time collusion](https://arxiv.org/html/2602.17203v2), [mitigating retaliatory collusion](https://arxiv.org/pdf/2609.20548), [bounds of algorithmic collusion](https://arxiv.org/pdf/2411.12725), [pricing-regime clustering](https://ps.stat.gov.pl/ps/OnlineFirst/PS_3_2026_Siegieda_www.pdf)
- Energy: [Zeus](https://pytorch.org/blog/zeus/), [Perseus](https://arxiv.org/html/2312.06902v3)
- Automata learning: [AALpy](https://github.com/emuskardin/AALpy/wiki)

Some figures above come from preprints or vendor pages and are marked as such where they matter. They must be re-checked before being quoted in the report.
