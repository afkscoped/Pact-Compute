# Integration checkpoint | 17 December 2026

Updated through 5a8f5a8 on 18 December 2026. A test below exercises part of a requirement. No row grants a physical signoff. Commands use the project environment from pact-compute. Keep the data preflight directory beside it. Use a disposable checkout without .env or private state for pytest. Never point these tests at a running hub.

| Protocol | Existing implementation or reproduction path | Remaining acceptance evidence |
|---|---|---|
| T01 | tests/test_platform_process_accounting.py | Matched idle, decoder, active copy and unknown controls |
| T02 | tests/test_work_tariff.py checks repeated ranges and partitioning within a quote | Independent job split and settlement comparison |
| T03 | Tariff replay rejects discontinuous evidence | Terminal-state matrix at each billing boundary |
| T04 | Duplicate event and reversal tests in test_work_tariff.py | Signed agreements and production recovery. Sandbox concurrent close and rollback covered in test_platform_estimate.py |
| T05 | tests/test_policy_automata.py | Mutated fixtures matched to independent runtime events |
| T06 | tests/test_platform_reexecution.py and test_el_guard.py | Full row-level reference comparison across cleared workers |
| T07 | tests/test_verifier_eval.py supports offline analysis | Nithesh owns workload and device confusion matrices |
| T08 | tests/test_platform_estimate.py covers atomic grouped requests | Synchronized exclusive booking experiment |
| T09 | tests/test_platform_scheduler.py | Paired arrival swaps, checkpoint and service recovery |
| T10 | tests/test_el_guard.py exercises missing and stale readings | Nithesh owns sensor outage and recovery trials |
| T11 | tests/test_twin_carbon_aware.py and test_calibration_carbon.py | Matched forecast-only decisions with realized emissions and deadlines |
| T12 | Local file inference path in independent mode | Authorized batch-size sweeps with phase timings |
| T13 | No new decoder execution evidence | Controlled arrival stream and token latency matrix |
| T14 | tests/test_collusion_watch.py | Matched decision units, honest shocks and reviewer costs |
| T15 | tests/test_platform_reputation_explain.py | Longitudinal recovery and retest demonstration |
| T16 | No new checkpoint experiment | Kill and resume with optimizer and lineage checks |
| T17 | Existing KWOK assets and archived runs | Fresh KAI bindings, scale repeats, cleanup and conservation |
| T18 | python scripts/compare_s2.py and tests/test_twin_validation.py | Time-aligned three-way replay with audited outcomes |
| T19 | python scripts/e2e.py exercises role navigation and denials | Each presenter and scoped artifact walkthrough |
| T20 | scripts/check_t20.py and tests/test_mixed_protocol.py verify timing logic offline | Separate three- and five-device cohorts with common verified interval |
| T21 | tests/test_slice_study.py and Results | Additional held-out windows and calibrated memory |
| T22 | frontend/test/sharing.test.ts and Cluster and slicing | Cooperative execution on cleared hardware, isolation and quarter shares |
| T23 | tests/test_shard_files.py checks coordinated admission, ordered assembly, signed fixtures and access controls | Synchronized starts, physical transfer validation and row verification on public inputs |
| T24 | Manifest generation excludes simulated output | Live mirror, worker failure and virtual continuation experiment |
| T25 | Browser reload and batch reopening checks | Nithesh owns gap injection, recovery, scoped export and clock drift |
| T26 | Shadow journal and original workload totals displayed separately | Shared interval accounting with one parent energy measurement |
| T27 | Preview refusals and explanations | Tested drain, whole-device rollback and subsequent exclusive allocation |

## Release gates

1. Keep shadow pricing separate from time-based settlement. Require sandbox reconciliation, migration testing and owner review before switching any contract.
2. Keep mixed-device training, physical sharing and automatic file movement disabled until authorization and isolation are tested. The physical dispatch gate waits for all admitted workers. Exact output digest agreement permits delivery of bounded generated arrays. A complete receipt manifest does not certify vector accuracy.
3. Each presenter rehearses independent, shared and replay modes following DEMO_MASTER_GUIDE.md. Include UTC, revision, profile, hardware and failures. Repeat without connectivity for independent and replay modes. Do not publish tokens or enrollment files.
4. Nithesh supplies T07, T10 and T25 evidence for review. Sohan controls live deployment and restart. Use individual web sessions. No GTX 1650 workloads, no RTX 3060 use without owner clearance and no live workload without tested automatic protection.
