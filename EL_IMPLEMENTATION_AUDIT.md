# EL implementation audit • 17 December 2026

This audit records the pre-integration snapshot of main at f2b121b and the GPU work at f2b4ba7. The demo login edits, copy helper and guide joined the repository after the audit. Unpublished teammate work and deployment on the owner's laptop are unknown.

**Verdict — incomplete.** “Open” means the requested deliverable was not established in this checkout. “Partial” means there is some implementation or evidence, with a remaining acceptance condition. This is a section-level review, not a full browser, hardware or paper review.

## Teammate A • TEAM_EL_HANDOFF §3

| Item | Evidence and outstanding acceptance |
|---|---|
| 1. Join demo | Previously enrolled. Latest local log shows retry errors. No fresh owner-server check during this audit. Reconfirm sync and ready status when the host returns. |
| 2. Physical L6 | Branch implements node_id, admin verify_on, separate replay placement and l6-report. Unit tests use fixtures. No pair of signed physical results is on file. Check both original and replay IDs, node identities, driver versions, receipts and template before claiming agreement. |
| 3. Measured load mix | Agent CSV export and five-node submission code exist. The test validates the plan, not five concurrent placements. Requires five distinct ready real nodes and verifies no actual overlap itself. Even both laptops together supply only two nodes. Use the GTX only for GEMM or embeddings. |
| 4. OpenB check | 20 short, paced FP32 GEMM proxies on GTX 1650, driver 592.00. The trace supplies the target duration. The experiment prescribes 80% idle and uses a prior throughput measurement. It does not run original jobs or a calibrated twin. No paired RTX validation. See reports/real-gpu/EL-GTX1650.md. |
| 5. Remaining GPU tasks | FP32 fallback and thermal retest logic have policy tests. The real GTX ResNet regression is unverified. No new measured L4 centroid refit. Two NVML read errors are counted and generic errors rate limited. The RTX failure source and updated thermal false-positive rate are unconfirmed. |

## All 23 upgrade sections

Paths below are relative to pact-compute unless the path begins with reports or paper.

| § | Status | Evidence and gap |
|---|---|---|
| 1 | Open | No shared calibration.py / calibration.json path, labelled refit or leave-one-device-out validation found. platform/verification.py still has fixed centroids. |
| 2 | Open | Existing slides do not establish the requested revisions to slides 5, 28 and 31–32. Verify the pooled versus per-seed statistic separately. |
| 3 | Partial | scripts/demo.py adds default scenarios. Missing comprehensive Lab presets and seeded nithesh producer ownership. |
| 4 | Partial | frontend/src/help/xai.tsx exists. Coverage of every decision, counterfactual, chart caption and reproduce block remains unverified. |
| 5 | Open | Campus simulation and audit exist. No live three-baseline watch with intervention controls found. |
| 6 | Partial | Reputation updates exist in reexecution.py. Missing dedicated per-GPU demonstration with controlled honest and cheating examples. |
| 7 | Partial | Queue tree, placement and S1 evidence exist. Cycle-by-cycle explanation and measured S2 comparison remain open. |
| 8 | Partial | Energy and carbon view and twin alternatives exist. No verified live scheduler deferral with savings and deadline accounting. |
| 9 | Partial | Campus examples exist. Missing sourced IIT node models integrated into the fleet and complete SDG analysis. |
| 10 | Partial | Admin CLI login and token restrictions tested. Read-only tokens remain supported. Full web parity and documentation still need review. |
| 11 | Partial | Existing fleet, health and quota tools. Missing complete feature parity matrix and requested unified admin wall. |
| 12 | Open | No dedicated comparison page with linked evidence and matched-seed baseline intervals found. |
| 13 | Partial | Branch-only node pinning, workload probes, CSVs and replay tools. See the five acceptance checks above. |
| 14 | Partial | Dynamic evidence registry and tests exist. No complete reproduction checker. backend/pact/campus/study.py still uses Python hash for the RQ4 seed. Multi-seed and waiting-cost studies remain open. |
| 15 | Partial | Four objectives and results page exists. Registry tests do not cover four end-to-end acceptance flows. |
| 16 | Open | No verified setting for work-based charging, dual bill display and corresponding settlement tests found. Existing verified-time accounting is a different implementation. |
| 17 | Partial | Policy compiler and monitor examples exist. Full sentence-to-automaton pipeline, added patterns and robustness evidence remain open. |
| 18 | Open | Verified SDG 9 impact ledger and evidence not found. |
| 19 | Partial | S1 results exist. No matching S2 runs or physical CPU-impostor result confirmed. |
| 20 | Partial | Extra-origin guard and tests exist. Per-node path panel, measured network analysis and complete access review remain open. |
| 21 | Partial | Older accessibility audits exist. No current route-complete axe, keyboard, projector and mobile signoff found. |
| 22 | Partial | Paper draft exists. Final FGCS deliverables and aligned claims remain unverified. |
| 23 | Partial | Existing 2D twin and GTX proxy data. No twin3d route, full validation report, paired KAI comparison or calibrated dual-GPU validation found. |

## Verification performed

Fresh isolated SQLite run on this branch — **45 passed**, one Starlette deprecation warning. Test modules under pact-compute/tests were test_agent_metrics, test_platform_reexecution, test_platform_estimate, test_results_registry, test_cli_admin_only and test_extra_origins. No hardware workload was started and no remote server was required.

## Suggested order

1. Keep the owner's server and agents on compatible versions after integration.
2. In parallel with owner availability, fix the RQ4 seed, test the experiment CLI against a local fixture server, add consistent defaults and record the missing P0 pages. Coordinate with other contributors before duplicating in-flight work.
3. Restore the owner API and confirm agent sync. Execute both physical replay directions under the thermal restrictions. Obtain additional nodes or explicitly label a smaller sequential experiment as a different test.
4. Refit and validate on real labelled data, then update claims, slides and the registry. Keep the paced proxy data separate from real application measurements.
