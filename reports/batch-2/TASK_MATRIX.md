# Teammate A — Batch 2 task matrix

**13 December update.** The matrix below records the initial gap analysis. Current acceptance is in [PROGRESS.md](PROGRESS.md). Setup is complete, R1 has a verified physical GEMM, and the shared API is running locally. G1/G2 and signed L6 are implemented. R2 physical benchmarks are running and G3 has direct allocator evidence. Remote access, the second GPU and final handover remain open.

Date: 2026-12-12 (Asia/Calcutta). Source: `HANDOFF_TEAMMATE_A.md`, read in full, with its START HERE documents and code. The current handoff supersedes historical Neon, transport and ownership descriptions.

Baseline revision: `2d22e55dbee1751bf241279280e428979c8e3c7e` (local main equals fetched origin/main).
Feature branch: `nit-hesh-b-s/batch-2-real-gpu`. Initial working tree: clean; no contributor changes to preserve.

| Task ID | Source requirement | Existing implementation | Missing behavior | Files involved | Dependencies | Required tests | Completion evidence | Status |
|---|---|---|---|---|---|---|---|---|
| Setup | §1; pasted brief phases 0–1 | Python 3.12 and npm lock files; SQLite fixtures | Local environments and measured baseline | requirements manifests, tests, frontend | Python installation; package downloads | Full backend on explicit disposable SQLite; frontend build + tests | Baseline logs, commands and versions | IN PROGRESS |
| R1 | §2.1–2.3, §2.5 | Native agent, enrollment, passport, challenge, executor, metering | Real local enrollment, GEMM/training, reclaim and receipts proof | agent, allocation, inventory, workloads; local ignored state | CUDA package approval and baseline | Doctor, passport, real approved jobs, reclaim/resume, L1–L5 | Real GPU/API evidence, never simulated numbers | BLOCKED: CUDA environment not installed |
| TS | §2.4 | Loopback API; outbound agent HTTPS | User-owned tailnet, private HTTPS shared instance, invited team and remote access | deploy/agent/README.md; local setup commands | Tailscale installation/sign-in, private invitations, teammate devices | HTTPS from another network, MFA, second node ready, ACL boundaries | Private verification with sanitized progress log | BLOCKED: Tailscale absent; human sign-in and teammates needed |
| G1 | §3: NVML per-process accounting | Compute process list with used_mib; device-level telemetry | Nullable mem_mib/util; unsupported flag; PID/child ownership; per-GPU process verification and console | agent/gpu.py, agent/executor.py, agent/__main__.py, verification.py, metering.py, allocation.py, frontend Verification | Baseline, R1; supported NVML counters | ok/absent/shared/unknown; unsupported NVML; agent_sync interval; ownership and sampling edge cases | New tests + real GEMM/shared-process checks | NOT STARTED |
| G2 | §4: XID/ECC/thermal/PCIe passive checks | Disk passive check; existing Sentinel SOFT/HARD state machine | Four per-GPU passive checks; window-based thermal; PCIe under load; UNKNOWN unsupported counters | agent/gpu.py, agent/__main__.py, monitoring.py | Baseline, G1; hardware counter support | Fake NVML state cases; UNKNOWN; idle PCIe; sync SOFT→HARD and recovery | Tests + real node check output | NOT STARTED |
| R3 | §5: L6 spot re-execution | Sampling rate setting, normal start/stop protocol, signed receipts | Deterministic signed result summaries; sampled finished GEMM/embeddings rerun on different node; zero researcher charges; timeout; comparison; mismatch dispute and third-node tie-break; CLI/UI | workloads/sdk.py, gemm_burn.py, embeddings.py, agent/executor.py, verification.py, allocation.py, scheduler.py, metering.py, API/CLI/console | G1/G2; two physical nodes for acceptance, third for tie-break | Comparison cases; deterministic sampling; two fake agents over HTTP; excluded original node; free billing; timeout; stale fences/duplicate reports/cancellation; tenant authorization | Automated tests and separately gated two-GPU measured comparison | NOT STARTED; two-GPU acceptance BLOCKED |
| R2 | §6: measure supported templates | Eight templates and estimated catalogue/fingerprint centroids | API benchmark driver, three default runs per compatible template, fixed seed, raw measurements, held-out centroid evaluation; measured-only catalogue updates | scripts/measure_templates.py, workloads, campus/data/gpu_catalog.json, reports/real-gpu | R3; CUDA; idle hardware and VRAM compatibility | API submit/wait/detail/metrics; honest provenance; output validation; held-out classification | Machine-readable real runs with throughput/energy/VRAM and L3/L4 | NOT STARTED |
| G3 | §7: consumer fractions | Fraction admission and allocator memory fraction | Memory over-allocation proof/clear job error; OS/MPS detection; honest inventory label; native Linux MPS only | agent/gpu.py, agent/executor.py, workloads/sdk.py, gemm_burn.py, inventory/console | R2; native Linux for physical MPS acceptance | Env selection; visible device zero; OOM remains inside job; unsupported OS; labels; real fraction concurrency | Tests and physical memory-limit evidence; Windows compute time-slicing limitation | NOT STARTED; native Linux MPS NOT APPLICABLE on this host |
| Final | §8 and pasted brief phases 9–11 | Existing regression suites and checklist | Full final verification, secret/diff review, cohesive commits, requested branch push and one draft PR | HANDOFF.md, agent guide, help if affected, reports | Above; GitHub authorization; hardware/network gates | Full SQLite suite, frontend checks, migrations only if schema changes | Completion report, one PR, private handoff draft | NOT STARTED |

## Hardware observed

`nvidia-smi --query-gpu=name,driver_version,memory.total,uuid,compute_cap --format=csv,noheader`:

- NVIDIA GeForce GTX 1650; 4096 MiB; driver 592.00; compute capability 7.5.
- GPU UUID discovered locally. Device inventory alone is not proof of CUDA execution.
- Windows native host; Node v24.11.1. Python was not on PATH except the unusable Windows Store alias. Tailscale was not on PATH or at its standard Program Files location.
- No `.env` exists in this checkout. `config.py` uses non-overriding dotenv loading and selects `PACT_DATABASE_URL`; `db.py` constructs its engine at import, and API startup connects. Every test/start command must therefore set and verify SQLite **before** imports.
- PostgreSQL test fixtures are opt-in. Both `PACT_TEST_POSTGRES_URL` and `PACT_CONTENTION_POSTGRES_URL` must be cleared for local validation. Do not run PostgreSQL validation scripts.

## Decisions and gates

- R3 means sampled verification of a completed job, not a new spot market or generic retry scheduler. Follow the explicit §5 protocol.
- The §5.2 tie-break rule takes precedence over the abbreviated §5.3 “reputation down” case: with two disagreeing nodes and no majority, dispute without assigning blame to either producer.
- Preserve original scheduling, grant and policy controls. Verification must exclude the original nodes and cannot charge or reserve extra credits from the researcher.
- CUDA download approved by the user under §10; installation is running in `pact-compute/.local/venv-agent`.
- No production database, public listener, driver, firewall or global networking configuration has been modified.
- Do not mark task checkboxes complete until their actual acceptance evidence exists.

## Setup evidence so far

- Project-local Python 3.12.16 installed with standalone uv. Exact `requirements-win-py312.lock.txt` installed (62 packages); no global Python or PATH change.
- `npm.cmd ci --ignore-scripts --cache ../../.local/npm-cache`: 145 packages installed, audit reports zero vulnerabilities.
- From `pact-compute/frontend`, `npm.cmd run build` and `npm.cmd test`: exit 0; 57 passed, 0 failed. Node v24.11.1, npm 11.6.2.
- Isolated agent dependencies installed from `deploy/agent/requirements-agent.txt`: numpy 2.5.5, cryptography 49.0.0, nvidia-ml-py 13.620.70, psutil 7.2.2. The backend lock uses cryptography 50.0.2 while the agent manifest requires `<50`; separate environments preserve both supplied manifests.
- Pre-CUDA `python -m pact.platform.agent doctor`: NVML; GTX 1650 matched `gtx-1650`; CUDA driver API 13.1; expected exit 1 because PyTorch was not yet installed.
- Direct NVML inspection found five compute PIDs with `usedGpuMemory is None` for all five. Existing `Probe.sample` converted these unknowns to `used_mib: 0.0`; preserve unknowns in G1. This is idle telemetry, not workload acceptance evidence.
- Two sandbox baseline attempts were stopped after stalling. The third uses explicit SQLite, disabled dotenv, cleared PostgreSQL opt-ins, project-local TEMP/TMP and permitted loopback access. Only its completed results will establish the baseline.
