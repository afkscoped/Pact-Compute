# Verifier evaluation (R5), 2026-12-15

Seed 42, 200 workloads per row, 120 s telemetry window. Machine for the measured CPU numbers: Windows 11, AMD64 Family 25 Model 116 Stepping 1, AuthenticAMD, 16 logical CPUs.

Rates are the share of workloads a layer flags: **detection** for attacks, **false alarms** for honest rows. 95 % Wilson intervals are in the JSON. L6 uses the re-execution rate of a new GPU (50% per job).

| Case | Attacker | L1 | L2 | L3 | L4 | L5 | L6 | Any layer | G2 thermal alert | challenge / deadline (p50) |
|---|---|---|---|---|---|---|---|---|---|---|
| Honest GPU | none | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0.30 |
| Honest, thermally throttled | none | 57% | 0% | 0% | 0% | 0% | 0% | 57% | 100% | 0.33 |
| Replayed telemetry | naive | 0% | 0% | 100% | 0% | 100% | 54% | 100% | 0% | 0.30 |
| Replayed telemetry | adaptive | 0% | 0% | 0% | 0% | 0% | 52% | 52% | 0% | 0.29 |
| CPU-only "GPU" | naive | 100% | 100% | 100% | 0% | 0% | 50% | 100% | 0% | 2.21 |
| CPU-only "GPU" | adaptive | 0% | 100% | 0% | 0% | 0% | 50% | 100% | 0% | 2.18 |
| Wrong GPU model | naive | 55% | 0% | 24% | 13% | 0% | 0% | 55% | 0% | 0.34 |
| Wrong GPU model | adaptive | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0% | 0.35 |

## Wrong GPU model, per pair

| Attacker: real board claims | L1 | L2 | L3 | L4 | L5 | L6 | Any |
|---|---|---|---|---|---|---|---|
| adaptive: gtx-1650 claims rtx-3060 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| adaptive: rtx-3050-laptop claims rtx-4050-laptop | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| adaptive: rtx-4050-laptop claims rtx-4060-laptop | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| adaptive: rtx-4050-laptop claims rtx-4090 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| naive: gtx-1650 claims rtx-3060 | 100% | 0% | 0% | 0% | 0% | 0% | 100% |
| naive: rtx-3050-laptop claims rtx-4050-laptop | 24% | 0% | 0% | 0% | 0% | 0% | 24% |
| naive: rtx-4050-laptop claims rtx-4060-laptop | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| naive: rtx-4050-laptop claims rtx-4090 | 100% | 0% | 100% | 54% | 0% | 0% | 100% |

## Measured on this machine

* CPU-only challenge (reference solver, real wall time): n=3072: 901 ms, n=4096: 1614 ms, n=4864: 2315 ms, n=5120: 2756 ms.
* CPU "passport": 0.201 FP32 TFLOPS, 10.8 GB/s.
* L6: a new GPU is re-executed on 50% of jobs, an established one on 19%; a GPU faking every job is caught with 95 % probability within 5 jobs (new) or 14 jobs (established).

## Provenance

* cpu_challenge_ms: measured
* cpu_passport: measured
* gpu_telemetry: modelled (simulator noise model)
* gpu_challenge_ms: modelled, calibrated on one real GTX 1650 run
* receipts: real Ed25519 chains
* layers: platform code
