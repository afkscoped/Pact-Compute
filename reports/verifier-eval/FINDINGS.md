# R5 verifier evaluation: findings (15 December 2026)

Numbers: [`verifier-eval-2026-12-15.md`](verifier-eval-2026-12-15.md) (table) and `.json` (95 % intervals, per-pair
detail). Reproduce from `pact-compute/` with `$env:PYTHONPATH='backend'; .\.venv\Scripts\python.exe scripts\verifier_eval.py`
(seed 42, 200 workloads per row, about 12 s).

## What was tested

Five cases, each against verification layers L1–L6 run as the platform's own code:

| Case | What it is |
|---|---|
| Honest | A real GPU of the claimed model runs the job and reports truthfully |
| Throttled | An honest GPU that throttles for heat the whole time (slower, power-capped, lower clocks) |
| Replayed telemetry | A real GPU that does other work and reports recorded telemetry for the job |
| CPU-only "GPU" | A machine with no matching GPU claims one |
| Wrong GPU model | A weaker GPU claims a stronger model (four pairs) |

Each attack has two strengths:
- **naive:** changes one thing and reports everything else as the agent would.
- **adaptive:** runs a modified agent that lies consistently in everything the agent reports itself: passport,
  telemetry, and receipts signed with its own node key.

Provenance:

| Input | Source |
|---|---|
| CPU challenge times and CPU passport | Measured on the owner's laptop (AMD, 16 threads) |
| GPU challenge times | Modelled, calibrated on the one real run (GTX 1650, 13 Dec 2026) |
| Telemetry | Modelled with the platform simulator's noise model |
| Receipts | Real Ed25519 chains |

The telemetry results should be repeated on real telemetry once R2's runs exist (see "Still to do").

## Findings

1. **No false alarms on honest work** (0 of 200 in the model, all layers). This holds for modelled telemetry. Real
   telemetry has not been tested at scale: A's one real GTX 1650 run passed every layer.
2. **Thermal throttling causes false accusations at L1.** 57 % of throttled honest GPUs fail the passport. A
   throttled benchmark falls below the 35 %-of-spec floor. G2's thermal check flags 100 % of the same GPUs.
   - Recommendation: when G2 reports thermal throttling, treat an L1 mismatch as "re-benchmark when cool", not as
     evidence of a fake GPU.
3. **L1, L3, L4 and L5 stop naive cheaters only.**
   - Caught: a CPU benchmark, constant or looped telemetry (L3: counters go backwards, exact repeats), a spoofed
     name with a true benchmark (L1: 55 %).
   - Not caught: an adaptive attacker passes all four, because they judge what the agent itself reports.
   - This is by design, but the report should say it plainly: these layers are consistency checks, not
     adversarial proof.
4. **L2 (timed challenge) reliably separates a GPU from a CPU, and nothing finer.**
   - Every CPU-only attack failed the deadline: the CPU took 1.4–2.4 times the deadline.
   - No wrong-model attack failed it, not even an RTX 4050 claiming an RTX 4090.
   - Cause: 80–93 % of each deadline is allowance for copying and hashing the result (n² × 0.03 ms + 150 ms), and
     only about 150 ms is for the maths. Honest GPUs use about 30 % of the deadline.
   - Thin margin: the measured laptop CPU needs only 1.39× the GTX 1650 deadline (901 ms against 649 ms), so a
     desktop CPU about 1.5× faster could pass a GTX 1650 challenge.
   - Recommendations (need real timings before changing anything; section 5 of the Teammate A handoff says
     thresholds change only with evidence):
     - make the challenge compute-bound: chain several multiplications before hashing, or hash on the GPU;
     - shrink the overhead allowance using measured per-GPU overheads from R2.
5. **L6 (re-execution) is the only layer that catches adaptive replay.**
   - It caught 52 % of adaptive replays, which is the 50 % re-execution rate of a new GPU.
   - A GPU that fakes every job is caught with 95 % probability within 5 jobs (new GPU) or 14 jobs (established
     GPU, 19 % rate).
   - L6 checks results, not speed: a weaker GPU that really does the work is never caught by it (wrong-model
     rows: 0 %).
6. **Receipt replay was a real gap, now fixed.** Before 15 Dec 2026 the server accepted a signed receipt chain from
   a different job as evidence for a new one. Receipts are now bound to their workload (`verify_receipts(...,
   workload_id=...)`, `tests/test_receipt_binding.py`). With the fix, naive receipt replay is caught 100 %.
7. **Near-neighbour upgrades are undetectable.** An RTX 4050 claiming an RTX 4060 Laptop (83 % of its speed) passes
   every layer, naive or adaptive. Billing then over-charges by the performance-factor difference. Only a much
   tighter L2 (finding 4) could catch it.

## Still to do

- Re-run L3/L4 on **real** telemetry from R2: Teammate A's GTX 1650, then the RTX 4050 and B's GPU.
- Replace the modelled GPU challenge times with the agent's real `compute_ms` / `total_ms` per GPU model.
- Decide on the L2 redesign (finding 4) and the throttling rule (finding 2).
