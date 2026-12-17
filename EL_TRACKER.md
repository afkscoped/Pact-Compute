# Tracker for the 93 open roadmap items

Written 18 December 2026 on branch `sasha/el-integration-1217`. The full requirement is always the line in [EL_VALIDATION_ROADMAP.md](EL_VALIDATION_ROADMAP.md). The text here is shortened. A box in the roadmap is ticked only when the whole line is met, so all 93 are still open.

18 December, Sohan. [Evaluation script](EVALUATION.md) and [offline study](reports/sohan/2026-12-18/brief.html). R3.2 calculator, R4.3 producer links, R9 wall and command search, and R10.2 comparisons are partial. No new KWOK/KAI run or physical clearance. R0-1 remains open pending separate presenter checks.

18 December, CPU follow-up. All five local identities can run a real, unmetered, host CPU classifier from the walkthrough. [Class scores, occlusion controls and timings](reports/sohan/2026-12-18/cpu-demo.html). Tailscale, GPU validation and multi-laptop checks remain separate. No new roadmap box closed.

Status of T01 to T27: [EL_INTEGRATION_STATUS.md](EL_INTEGRATION_STATUS.md).

| Status | Items |
|---|---|
| Implemented and validated offline | 14 |
| Partially implemented | 69 |
| Awaiting physical validation | 6 |
| Awaiting external authorization | 3 |
| Missing | 1 |

### Mandatory three-laptop demo gate

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R0-1 | Each presenter verifies admin, producer, consumer and reviewer paths, GPU slicing and clustering, billing, verification, research replay and ... (line 8) | Awaiting physical validation | The three demo modes and the demo guide | Each person runs the guide on their own laptop and records it |
| R0-2 | Rehearse host transfer with a single writer and original device identities (line 9) | Awaiting external authorization | Written procedure in the demo guide | A rehearsal agreed with Sohan, and a cleared RTX laptop for file inference |

### 1.1 Freeze the reference before changes

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R1.1-1 | Turn host extraction into a reproducible, allowlisted exporter with schema versions and a synthetic fixture (line 68) | Implemented and validated offline | `platform/export.py`, `scripts/export_el.py`, `tests/test_export_el.py` | Run it on the central host, with Sohan |
| R1.1-2 | Capture fresh paired baseline and candidate on the same code except the studied switch (line 69) | Partially implemented | Paired simulated studies with fixed seeds in `platform/studies.py` | Five physical sessions per condition, then a power calculation |
| R1.1-3 | Freeze device, session, workload and time splits before tuning (line 70) | Partially implemented | Intervals and counts in the studies | Frozen splits and device data for physical claims |

### 1.3 Physical safety and evidence

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R1.3-1 | Check owner availability, agent version, power mode, free storage, readiness, last heartbeat, telemetry coverage and model cache (line 101) | Awaiting physical validation | Device capabilities route `/api/v2/lab/capabilities` | Check each laptop with its owner. Clear the GTX 1650 storage warning |
| R1.3-2 | Use independent local agent guards and host cancellation (line 102) | Awaiting physical validation | Owner guard with fake readings, `tests/test_el_guard.py` | Measured stop time on each cleared laptop |
| R1.3-3 | Run fake leases first (line 103) | Partially implemented | Fenced leases, pins and atomic groups are tested | One scripted failure on the third submission with the release records |
| R1.3-4 | Three devices require separate pinned requests (line 104) | Partially implemented | Probe duration 1 to 60 s is validated | Stop test and three cleared devices |
| R1.3-5 | For five GPUs use distinct compute, memory, training, bursty inference and idle assignments (line 105) | Awaiting physical validation | Timing logic in `scripts/check_t20.py` | Five real devices and an approved schedule. The two-GPU project limit stays |

### 3.1 Show the current truth

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R3.1-1 | Add a job drawer with five synchronized views: agreement and tariff, reservation, evidence windows, journal and review (line 130) | Partially implemented | Field register, bill trace and six verification cards on the job page | One drawer with five views. Rows 15 and 16 side by side |
| R3.1-2 | In backend/pact/platform/metering.py trace the rate source, normalized GPU units, agreed price, queue borrowing, producer share and implementation ... (line 131) | Partially implemented | Contract terms are frozen in `platform/work_ledger.py` | Old metering does not store all of these terms |
| R3.1-3 | Distinguish zero output, missing data, pending evaluation and manual waiver (line 132) | Partially implemented | Missing, unknown and stale are separate in the verification cards | The same in billing, with a clear mark for operator overrides |

### 3.2 Proposed ledger contract

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R3.2-1 | Keep legacy verified time as a labelled tariff (line 136) | Partially implemented | Signed contracts in a sandbox, `/api/v2/work` | A page for both parties. Legacy and work price shown apart |
| R3.2-2 | Hold ceiling = bounded quantity × agreed unit price plus disclosed maximum fees (line 137) | Partially implemented | Holds with a ceiling in the sandbox | The page that shows before, held, used and released |
| R3.2-3 | Each evidence record stores organization, project, job, attempt, lease fence, node pseudonym, tariff hash, ordered progress sequence, unit range, ... (line 138) | Implemented and validated offline | Evidence records in `platform/work_ledger.py`, `tests/test_work_ledger.py` | Physical evidence |
| R3.2-4 | Accepted delta = validated non-overlapping units beyond the last accepted checkpoint (line 139) | Implemented and validated offline | Accepted ranges, duplicates and rejections are tested | Physical evidence |
| R3.2-5 | Journal the customer debit and all provider and platform credits atomically under one transaction ID. Require signed deltas to sum to zero per ... (line 140) | Implemented and validated offline | Balanced postings with integer remainders are tested in the sandbox | Finance approval before any real wallet |
| R3.2-6 | Worked proposal (line 141) | Partially implemented | Interactive 120-row sandbox and archived rounding comparison | Bind the image example to an actual signed proposal |
| R3.2-7 | Report old versus new bills on identical evidence, including the 7,239 billable millicents and four cents actually posted in the 21-job register (line 142) | Partially implemented | Field register and shadow comparison | A report of old against new bills with false charges |
| R3.2-8 | Add new migrations after the actual Alembic head (line 143) | Partially implemented | Migrations 0013 and 0014, tested on PostgreSQL 16 | A trial on one sandbox project, then reconciliation by Sohan |

### 4.1 What can be used today

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R4.1-1 | Validate end to end with three licensed images and one duplicate filename (line 160) | Partially implemented | Upload to result passed on a processor, `reports/private-files/`. Page `#/compute/images` | A run on a cleared GPU with three licensed images |
| R4.1-2 | Show two paths side by side: a real uploaded file through the native runner and a pinned v2 synthetic benchmark (line 161) | Partially implemented | Images page and cluster page are separate and labelled | Both paths on one page with price and transfer time |

### 4.3 Catalogue backlog

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R4.3-1 | Show capability badges by exact device and task (line 185) | Partially implemented | `platform/sharing.py` admission and capability checks | Badges per device and task on the page, with measured peaks |
| R4.3-2 | On the producer page show bookings, accepted and rejected units, attributable earnings, estimated energy, unresolved holds, drain and grace period (line 186) | Partially implemented | Image page covers retention, stop, result and deletion | Bookings links, sharing and earnings visible. Still need attributable energy, holds, grace and reviewer workflow |

### 5.1 A trace the evaluator can follow

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R5.1-1 | Build the diagram from the same transition function and parameters used by enforcement (line 203) | Partially implemented | State table from the enforcing automaton on `#/lab/checks` | Current event ID and pending obligations on a live job |
| R5.1-2 | Demonstrate pool_only with valid and invalid pools, max_units_window with partial units and timezone boundaries, max_runtime with a delayed end and ... (line 204) | Implemented and validated offline | `platform/policy_trace.py`, `tests/test_policy_trace.py` | Nothing further offline |
| R5.1-3 | Compare planning checks with RuntimeMonitor on identical committed events (line 205) | Partially implemented | Independent monitor in `/api/v2/lab/rules/runtime` | A page that shows the shortest failing sequence for real events |
| R5.1-4 | Separate normative policy monitors from learned pricing behaviour (line 206) | Partially implemented | Extracted and unsupported words on `#/lab/checks` | The behaviour view with probes and observation table |
| R5.1-5 | Ground explanations in stored facts (line 207) | Partially implemented | Deterministic rule reading | Comparison of the local rules with a language model |

### 5.2 Explainable platform contract

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R5.2-1 | Request wizard defaults to an allowed project, small task and preview (line 213) | Partially implemented | Request wizard with a live quote | Why a pin fits, why another offer lost, and price expiry |
| R5.2-2 | Scheduling view orders events by server time with source offsets (line 214) | Partially implemented | Scheduler internals page | One ordered event view with rejected alternatives |
| R5.2-3 | Verification view exposes six evidence cards, sample counts, missingness, threshold units, status, applicable scope and next action (line 215) | Implemented and validated offline | Six cards on every job page, `platform/layers.py`, `tests/test_layers.py` | Physical evidence |
| R5.2-4 | Billing view links each interval to receipt sequence, unit delta, journal transaction and hold history (line 216) | Partially implemented | Bill trace, carbon, reputation and collusion pages exist | Link each interval to its receipt and posting |
| R5.2-5 | Preserve deterministic explanations when the language model is offline (line 217) | Partially implemented | Help text, tables, accessibility and prediction masking | Extend the CPU score-to-text browser check to scheduling and ledger events |

### 6. Six-layer evidence contract

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R6-1 | Use the actual layer schedule (line 230) | Implemented and validated offline | Age of evidence per layer on the job page | Physical evidence |
| R6-2 | For each layer run the same labelled events with that signal withheld in an isolated evaluator (line 231) | Partially implemented | Each layer alone and left out, on modelled cases | Delay, network bytes and lost GPU time |
| R6-3 | Show an appeal example (line 232) | Implemented and validated offline | Appeal example on `#/lab/checks` | A physical conflict |

### 7.2 Reproducible replay ladder

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R7.2-1 | Smoke (line 245) | Partially implemented | Archived KWOK and KAI runs in `reports/s1` | A new run. Needs a local cluster |
| R7.2-2 | Repeat (line 246) | Partially implemented | `scripts/replay_openb_k8s.py` | New repeats with the same plan |
| R7.2-3 | Controlled changes (line 247) | Missing | None | One change per pair of runs |
| R7.2-4 | Scale (line 248) | Partially implemented | Archived 100-node run | Control plane CPU, memory and dropped events |
| R7.2-5 | Conservation (line 249) | Partially implemented | Checks in `scripts/compare_s2.py` | Cleanup delay from a new run |
| R7.2-6 | S2 (line 250) | Partially implemented | `reports/s2` | Join by attempt in a new run |
| R7.2-7 | Twin (line 251) | Partially implemented | Held-out power error of 16% reported for RQ5 | Temperature, duration and coverage errors |
| R7.2-8 | Spatial view (line 252) | Partially implemented | 2D table and 3D page share one run | Out-of-order replay test |

### 7.3 Grid intensity and SDG 9

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R7.3-1 | Ingest NESO Great Britain half-hourly JSON as UTC half-open windows (line 256) | Partially implemented | NESO data handling in `campus` and the carbon study | Forecast publication time where it exists |
| R7.3-2 | Join measured board samples to a stated scenario clock (line 257) | Partially implemented | `studies.integrate` splits intervals at grid boundaries | Physical power samples on a stated scenario clock |
| R7.3-3 | Reproduce the field report example with 796.8 J and the minimum and maximum GB actual readings (line 258) | Implemented and validated offline | `studies.energy_example` and `studies.schedules` | Nothing further offline |
| R7.3-4 | Enforce release time, user deadline, maximum delay, power constraints and a fairness cap (line 259) | Partially implemented | Deadlines, delay limit and oracle in `studies.schedules` | Original and shifted rectangles on a page |
| R7.3-5 | Validate the five stored twin seeds independently of the twenty-seed presentation statement (line 260) | Partially implemented | Seeded studies | Test two separate interpreter processes |
| R7.3-6 | SDG 9 access ledger (line 261) | Partially implemented | `studies.live_access`, `/api/v2/lab/access` | Real users and dates |
| R7.3-7 | Use cited IIT hardware inventories to construct a central-only, distributed-only and combined campus scenario (line 262) | Partially implemented | `studies.institutions` | Check the cited inventories again and vary transfer time |

### 8. Research questions and the four claims

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R8-1 | Fair scheduling (line 278) | Partially implemented | `studies.fairness`, Jain index 0.9 | State kept after reclaim, shown live |
| R8-2 | Rules checked (line 279) | Implemented and validated offline | Rules on `#/lab/checks` | Practise the demo |
| R8-3 | Billing verified (line 280) | Partially implemented | Bill trace and sandbox ledger | The 231-millicent walk on one page |
| R8-4 | Misuse detected (line 281) | Implemented and validated offline | Seven labelled examples on `#/lab/checks` | Practise the demo |

### Collusion and reputation lab

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R8C-1 | Preload baseline competition, demand surge and coordinated-response scenarios with identical timestamps and resettable seeds (line 285) | Partially implemented | Live collusion watch | Three scenarios with the same timestamps side by side |
| R8C-2 | Reconstruct active L* and passive learned automata, show transitions after a controlled deviation, duration of the response and recovery (line 286) | Partially implemented | Pricing study and live watch | Show the one-step strategy and the probe count together |
| R8C-3 | Separate training, calibration and blind evaluation by strategy family and seed (line 287) | Partially implemented | One decision per agent in `studies.pricing` | Blind evaluation set |
| R8C-4 | Display alpha, beta, event weight, evidence count and sampling probability using platform/verification.py (line 288) | Partially implemented | Reputation page and reputation entries on `#/lab/checks` | The weight used by each caller |

### 9. Product and deployment gates

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R9-1 | Defaults (line 292) | Partially implemented | Seeded demo accounts and jobs | All listed fixtures in one resettable demo |
| R9-2 | Full command reference (line 294) | Partially implemented | Searchable parser usage in Demo walkthrough | Bind role permissions and examples |
| R9-3 | Role parity (line 295) | Partially implemented | Server-side role tests for every route | Producer and reviewer pages |
| R9-4 | Operations wall (line 296) | Partially implemented | Walkthrough wall with heartbeat age, health, memory, power and temperature | Individual check timestamps and multi-host verification |
| R9-5 | Network (line 297) | Awaiting external authorization | None | Network tests from each laptop, with Sohan |
| R9-6 | Feature matrix (line 298) | Partially implemented | EVALUATION.md compares quota, checks and sensors | Pin versions and verify each capability on each OS |
| R9-7 | Release (line 299) | Partially implemented | SQLite, PostgreSQL 16 and browser tests | Backup and restore into a fresh target |

### 10.2 External comparison design

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R10.2-1 | Maintain a bibliography with source URL, DOI when available, revision, exact comparison table, metric denominator and replication status (line 338) | Partially implemented | Roadmap bibliography | Offline brief compares Gavel, Pollux and Clockwork. Complete DOI and replication register for remaining sources |
| R10.2-2 | Publish failed and negative outcomes with uncertainty (line 339) | Partially implemented | Limits are listed with each study | The report section on failures and funding |

### Definition of done

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R11D-1 | Every change has a named owner, failing example where appropriate, tests, reviewed diff and dated handoff (line 369) | Partially implemented | Tests and this tracker | An owner for each remaining item |
| R11D-2 | Each paper figure links a claim ID to code revision, source hashes, transformation, population, units, denominator and limitations (line 370) | Partially implemented | Results registry with source hashes | Clean rerun on another computer |
| R11D-3 | Every demo action works via its intended role (line 371) | Partially implemented | Role tests | A walk through every demo action by each role |
| R11D-4 | Gate automatic work-priced settlement, v2 uploads and enforcement changes separately (line 372) | Awaiting external authorization | Separate switches. Work pricing is off | Decision and release by Sohan |

### 12.2 Existing code and capability boundary

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R12.2-1 | Record capabilities per device and agent version (line 398) | Partially implemented | Device capabilities with agent version | Measured enforcement |
| R12.2-2 | Resolve the physical parent GPU behind every alias (line 399) | Implemented and validated offline | `sharing.duplicates` and its tests | Nothing further offline |
| R12.2-3 | Treat RTX 4050, RTX 3060 and GTX 1650 as ineligible for MIG. Start with software scheduling and virtual partitions (line 400) | Implemented and validated offline | The admission check refuses MIG on these cards | Nothing further offline |
| R12.2-4 | Explain that time slicing shares access without MIG's memory and fault isolation (line 401) | Partially implemented | Explained in the sharing study | The same text on the producer page |

### 12.3 Builder, owner control and telemetry

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R12.3-1 | Producer (line 405) | Partially implemented | Read-only sharing limits and bookings on My GPUs | Editable owner limits with warnings |
| R12.3-2 | Consumer (line 406) | Partially implemented | Cluster page with preview | Exclusions, predicted delay and deadline |
| R12.3-3 | Admin (line 407) | Partially implemented | Control room | One parent card with its shares, requested against granted |
| R12.3-4 | Live telemetry (line 408) | Partially implemented | Live event stream | Versioned events and scoped snapshots |
| R12.3-5 | Per sample (line 409) | Partially implemented | Sequence checks in `sharing.reduce_stream` | The agent does not send sequence numbers yet |
| R12.3-6 | Graphs (line 410) | Partially implemented | Simulated timelines | Node timeline aligned with power, memory and temperature |
| R12.3-7 | Freshness (line 411) | Partially implemented | 30-second stale rule | Measure the delay from reading to display |
| R12.3-8 | Actions (line 412) | Partially implemented | Redacted job CSV route | Replay banner, side-by-side control and manifest download |

### 12.7 Additional acceptance checks

| ID | Requirement (roadmap line) | Status | In place | Still needed |
|---|---|---|---|---|
| R12.7-1 | T21 · Placement and fragmentation (line 487) | Partially implemented | `tests/test_slice_study.py` | More held-out periods with real memory sizes |
| R12.7-2 | T22 · Sharing and isolation (line 488) | Awaiting physical validation | `sharing.modes` in simulation | One cleared RTX laptop |
| R12.7-3 | T23 · Real sharding (line 489) | Awaiting physical validation | Image batch contract and row checks | Two cleared RTX laptops with public images |
| R12.7-4 | T24 · Hybrid provenance (line 490) | Partially implemented | `sharing.hybrid` in simulation | Mirror real arrivals, then drop a worker |
| R12.7-5 | T25 · Streaming and recovery (line 491) | Partially implemented | `sharing.reduce_stream`, `tests/test_sharing_lab.py` | Browser refresh and disconnect test. Nithesh owns it |
| R12.7-6 | T26 · Shared billing (line 492) | Implemented and validated offline | `sharing.shared_bill` on fixtures | One physical interval |
| R12.7-7 | T27 · Explain and roll back (line 493) | Partially implemented | `sharing.admit` and `sharing.rollback` in simulation | The same on a real node after it is drained |

18 December 2026 · Sohan checkpoint — [host steps and remaining work](SOHAN_HOST_HANDOFF.md). R7.2-3 now has a controlled embedded reclaim pair. R5.2-4 adds receipt arrivals, reported steps, carry and journal groups. Physical and deployment gates remain open.
