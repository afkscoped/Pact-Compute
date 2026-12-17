# PACT evaluation · 18 December 2026

## Prepare before entering the room

Use a short, separate checkout of sasha/el-integration-1217. Leave any active host checkout alone. Each presenter uses their own local accounts. Never transfer .env, keys, databases or .local. With Python 3.12 and Node 24 installed, run pact-demo.cmd option 8 once online in the new checkout. Stop only your own demo profiles before any rebuild. Sohan's el18 checkout already has the build and environment.

Double-click **present.cmd**. It starts or reuses the independent demo on loopback port 8771. Choose 1, select admin in the browser's Demo account menu, paste into Password and sign in. Press Enter back in the console after pasting to clear the current clipboard. Use a private desktop with clipboard sync and history disabled. The helper never displays the password. Leave this terminal available for role changes. The next role selection signs out the previous browser session. Use separate browser profiles if comparing ports because cookies can be shared across ports.

For replay run `present.cmd -ProfileName replay` from the repository root in Command Prompt. For preflight add `-CheckOnly` to either invocation. Test offline on each laptop before presenting. Do not disconnect the shared host to test offline. Stop an isolated demo with pact-demo.cmd option 6, selecting only your profile. Closing the menu leaves the server running.

**If the app is unavailable**, double-click [the offline evidence brief](reports/sohan/2026-12-18/brief.html). It needs no server or internet. Present it as a recorded study.

## Lead with real inference · same controls for every presenter

1. In Demo walkthrough, choose **Classify sample clock**. Wait for the first model load. Repeat once so the next request uses the warm model. The CPU path is live even in the replay profile. It uses no GPU or metered credits. If setup reports missing weights, run option 8 while online after stopping your own isolated profiles.
2. Choose a permitted JPEG, PNG or WebP and select **Classify my photo**. The browser crops to a square, encodes JPEG and sends the crop to the displayed PACT host. The server normalizes it, then scores the central 224 × 224 pixels. Avoid sensitive images. Clear the result when finished.
3. Read the top five and the gap to the runner-up. Click a coloured region. “We mask each of sixteen patches separately and run the model again. The displayed difference is the original winner's score minus its score after masking. The colour shows sensitivity to that region. This is a local explanation, and masking can introduce artifacts.” Hide the map to show the exact scored crop.
4. Separate model batch latency, server latency and browser time. All seventeen variants run in one CPU batch. The request is synchronous. A busy host can ask the next presenter to retry. A failed load never substitutes a simulated answer.
5. For the offline results and negative controls, open [the inference brief](reports/sohan/2026-12-18/cpu-demo.html). The circle control scored only 9.09% for its top choice. A high rank alone does not guarantee correctness.

All five practice identities use the same authenticated classifier. Roles still govern platform administration, allocation and access to other people's data. Localhost means this laptop computes. A shared HTTPS host running this revision would compute on its own CPU, with the host able to see the crop. The existing central app has not been upgraded. Do not claim a Tailscale or GPU measurement for a localhost request.

Leave **Plain English** on. For placement, show the matched constraint and what would change it. For billing, show the accepted count and refund. For verification, show the sample count and age. In the twin, identify simulated capacity and incomplete jobs. For collusion, compare the active result with the simpler baseline. Only the image map is a neural model attribution. The remaining explanations use rules, observed events, studies or static guidance.

## 9:30 · Three minutes

1. **0:00 · Admin → Demo walkthrough** in the banner. “We allocate GPU capacity by policy. This is an isolated simulated fleet.” Point to the operations wall, heartbeat age and health. A blank sensor means unknown. Use Back after each step.
2. **0:25 · Submit work**. Preview a simulated workload and show why a candidate is eligible. Use a seeded job on the wall if the queue is slow. For the private GPU path, show placement requirements only. Run the separate CPU classifier above for live predictions. No native runner is required for this script.
3. **0:50 · Verify a decision**. In Checks and studies open Rules, step by step. Follow one clause from its matching words to the guard, event, resulting state and evidence. Change one input and compare the reason. Open a job and distinguish a failed check from a missing sample. A signature authenticates the reporter. It cannot certify that the reported work is correct.
4. **1:25 · Billing sandbox**. Start at Partial delivery. Explain 12 held, 3 released, 0.50 reversed, 8.50 charged, 6.80 to producer and 1.70 to platform. Click All rejected, then Full refund. Both net to zero for different reasons. The calculator has no posting side effects. The job's Work journal sandbox is the separate persisted demonstration. The 21-job register is archived time billing.
5. **2:00 · Cluster and slicing**. The three virtual cards admitted 300 versus 382 of 800 requests. Explain excess reservation and show the tie at 24 completions in the separate 80-request replay. These are logical allocations. No physical partition or GPU speedup was measured.
6. **2:35 · Replay the evidence → Play**. Close on the five questions in the brief. “We detected 814 of 1,200 modelled cases. The simple price-drop baseline tied active probing. We still need physical validation.” Distinguish deterministic local explanations from generative AI.

## 13:30 · Role changes and research questions

Use menu 2 for priya (manually select Consumer and type priya), the funded platform student. Use 3 for demo-producer → My GPUs → Exchange bookings, 4 for demo-consumer → Bookings and 5 for demo-reviewer → Checks and studies. Different organisations may have different jobs. Do not imply that all five identities own the same booking. Return to 1 for the operations wall and CLI search. In Collusion watch show the sample count before the verdict. In the brief expand the intervals under each question. RQ5 uses archived KAI on simulated capacity and archived physical power evidence. None of those measurements were taken today.

## Feature comparison for discussion

| Reference | PACT demonstration | Boundary |
|---|---|---|
| [Run:ai settings](https://docs.nvidia.com/run-ai/self-hosted/documentation/platform-management/settings/general-settings) · project quotas and borrowing | Control → allocations and scheduler, researcher half-share browser test | Simulated PACT shares. Cross-product reclaim behaviour and quota equivalence untested. |
| [Nagios Core 3 state types](https://assets.nagios.com/downloads/nagioscore/docs/nagioscore/3/en/statetypes.html) · soft and hard states | Health → problems and checks, operator stale-heartbeat browser scenario | A stale host alone cannot establish device failure. Notification and retry parity untested. |
| [NVML device queries](https://docs.nvidia.com/deploy/nvml-api/group__nvmlDeviceQueries.html) | Operations wall shows last reported temperature, power and memory | Missing readings stay blank. No per-driver sensor coverage claim. |

See the brief for Gavel, Pollux and Clockwork. Command syntax comes from the CLI parser. Search is read-only and confers no permissions. Do not run load-mix on three GPUs.

## Separate shared-host change plan · blocked pending Sohan's approval

1. The observed existing server uses port 8767 in the old checkout at bb510cf. The active database engine and revision remain unverified. The faculty launcher normally selects SQLite. Do not assume that a configured PostgreSQL URL identifies this process. With permission, identify its actual target, migration table, host commit and process inventory read-only. If missing or ambiguous, stop.
2. Schedule a maintenance window with owners. Record queued and running jobs, leases, unresolved disputes, holds, balances and journal totals. Pause admission with approval, drain in-flight work and reconcile. Do not cancel work or release holds to force the upgrade.
3. Back up the actual target privately. For PostgreSQL use a consistent custom-format dump and a roles inventory, for SQLite use its backup API. Preserve private artifact storage and deployment configuration separately. Record checksums. Test restore to a fresh isolated database with no runners or outbound services. Compare revision, row counts, active holds, wallet totals and journal conservation. Rehearse the upgrade there and time recovery before scheduling a cutover.
4. After explicit permission and a final consistent backup, use a pinned release in a separate directory. Confirm a supported migration chain through 0013 to 0014. Run Alembic upgrade to 0014 only on the approved target. Verify current revision, schema, health, role access, balances, job states, artifact access controls and matching agent commits before reopening. Keep real useful-work billing off. Do not run the test suite on the shared database.
5. On mismatch keep admission closed, preserve failed state, restore the backup into a fresh target, reconnect the previous pinned release and recheck totals before enabling writes. Reconcile any intervening writes separately. No in-place downgrade. No automatic deployment.

Shared hosting is a separate exercise. Only one team host at a time. Options 2 and 3 in pact-demo.cmd are for an approved Tailscale host and browser join. Each host needs its own setup and individual users. Switching hosts does not replicate state. Sashank clears his RTX 3060 separately. GTX 1650 remains monitor-only. T07, T10 and T25 remain with Nithesh.

## Deferred private image run

Before each run obtain Sohan's explicit approval and stop temperature. First exercise the stop and missing-reading guards with injected sensor inputs. Confirm server and existing agent versions, consent for three files, expiry and deletion. The simulated launcher intentionally strips private file access. With a separate approved maintenance window, use the existing agent's own launch environment with PACT_OWNER_TEMP_C and PACT_ALLOW_PRIVATE_FILES=1 for that session only. No re-enrolment or second agent. Observe temperature throughout and halt on loss of readings or threshold. Remove the opt-in after the run. No such run is part of this demo.
