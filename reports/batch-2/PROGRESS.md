# Batch 2 progress — 12 December 2026

## Current acceptance, 13 December

The entries below this section describe earlier checkpoints. Setup is complete. The physical GTX 1650 passed a one-minute GEMM with seven valid receipts, six metering intervals and positive process attribution. The bounded ResNet run exposed a non-finite loss that broke JSON rendering. Regression tests cover invalid new metrics and historical workload detail. ResNet acceptance and reclaim/resume remain open.

G1 and G2 are implemented. On this GPU thermal and idle PCIe checks returned OK, while ECC and Windows XID returned UNKNOWN. Signed L6 reruns are implemented and tested using two HTTP agents. A second physical GPU is needed to measure cross-model agreement. The direct Windows allocator test rejected 3 GiB against a 2 GiB share with 3.22 GiB free. End-to-end fraction scheduling and simultaneous throughput remain open. R2 default measurements have started. See `../real-gpu/gtx-1650-2026-12-13.json` for completed repetitions and the current workload ID.

The backend suite recorded 685 passes and 10 skips in `full-current-pytest.xml`. Frontend compilation and 57 tests passed. The shared SQLite API listens on loopback port 8766. Tailscale reports that Serve still requires account activation. Remote MFA access and the second physical enrollment are outstanding.

## Earlier checkpoints

Work remains in progress; nothing has been pushed or marked fully accepted.

- Baseline: 646 backend passed / 10 skipped; frontend build and 57 tests passed.
- G1 initial full regression: 656 passed / 10 skipped (`g1-pytest.xml`). Subsequent review tightened sharing suppression to the affected GPU and scoped process windows to attempt times. The updated targeted suite passes 11 tests; the complete suite still needs repeating on that final revision.
- G1 implements nullable NVML memory/utilisation, explicit unsupported coverage, PID plus creation-time ownership including children, attempt fences, persisted process windows, interval attribution and the console/help. Physical acceptance remains pending.
- DECISION (needs review): sharing is advisory whenever any foreign resource usage is actually measured; an arbitrary percentage cutoff would lack calibration on this host. WDDM supplied null process memory in the observed idle samples. Alternative: calibrate a nonzero cutoff once real concurrent-work measurements exist.
- DECISION (needs review): process verdicts require at least three supported observations, majority coverage/presence and no gap above two seconds for the agent's one-second sampler. Otherwise report unknown. These are conservative coverage rules, not calibrated utilization thresholds.
- CUDA installed: torch 2.11.0+cu128, torchvision 0.26.0+cu128, CUDA runtime 12.8. Actual GTX 1650 passport: 1.55 FP32 TFLOPS, 172.7 GB/s memory bandwidth, GEMM size 4096, 14 SMs, 4095 MiB reported by torch. Benchmark executed physically; it is not a completed workload acceptance test.
- Local API restarted in a persistent session on 127.0.0.1:8765 with SQLite and dotenv disabled; agent enrolled and running. Real GEMM acceptance submitted through authenticated API with minutes=1 and max_hours=0.1. Raw evidence goes to ignored `.local/batch-2/gemm-evidence.json` for review before publication.
- Initial CUDA challenge failed: total 2779 ms vs deadline 903 ms. No deadline or physics threshold was changed to hide this. Diagnose initialization/transfer/hash overhead and repeat measured challenges before declaring L2 passed.
- Tailscale is installed, signed in, and locally online. Private HTTPS, MFA, invitations and cross-network checks remain BLOCKED pending configuration and team participation. No public exposure was enabled.
- G2, R3, R2 and G3 are not implemented. Two-GPU acceptance is BLOCKED. Section 8 is incomplete; no commit/push/PR yet.

Local runtime and identity files are ignored and contain credentials; do not print or commit them. The local helper scripts under `.local/` retain credentials internally. No Neon access occurred.
