# Teammate A • EL GPU handoff

## Measured locally

The GTX 1650 (driver 592.00) ran 20 paced FP32 matrix multiplication proxies.
The [summary](gtx1650-openb-paced/summary.json) includes the source pod IDs and each observed and predicted value.
The 20 adjacent CSVs contain 58 device readings. Maximum sampled temperature was 75 °C.
Windows did not expose XID events or fan speed here. Empty cells mean missing data.
A first unpaced attempt hit the temperature or slowdown guard before producing a usable result.

This is a short hardware sanity check. It cannot establish original Alibaba job runtimes,
performance under sustained demand, cross-device generalization or full twin accuracy.
Seed 17 selects 20 whole single-GPU OpenB requests lasting 120–240 seconds. Each trace
duration divided by 60 sets the target. The compute budget uses 20% of that target
at a prior 1.55 TFLOPS passport rate, with 80% scheduled idle. The twin baseline
uses 12% idle power plus the remaining range times 0.9 batch utilization times 0.2 duty.
Power is the arithmetic mean of sampled watts. Errors are mean absolute percentage
errors relative to measured values. The measured means of the absolute percentage errors
were 10.985% for duration and 29.54% for board power. These short windows include few
samples and the idle interval is prescribed. Keep these limitations with the figures.

Reproduce in a GPU Python environment from pact-compute with PYTHONPATH=backend
using python scripts/openb_gpu_check.py .local/new-proxy-run. Choose an unused output
directory. Never overlap this benchmark with a live agent job.

## Physical L6 dry run on the owner server

First deploy this branch on the owner server and both agents. Keep the original agent
home and set PACT_ALLOWED_TEMPLATES=gemm-burn,embeddings on the GTX before starting.
The owner must check both node IDs, drivers, pool, temperatures and ready state in Fleet.
Use the owner's authenticated admin CLI and replace PROJECT with the funded project slug.
Run the second command only once the first job and its replay have finished and cooled.

    pact submit gemm-burn --project PROJECT --pool campus --node lab-rtx --verify-on nithesh-gtx1650 --hours 0.02 --param minutes=0.1 --param size=2048 --param dtype=float32 --param seed=17
    pact submit gemm-burn --project PROJECT --pool campus --node nithesh-gtx1650 --verify-on lab-rtx --hours 0.02 --param minutes=0.1 --param size=2048 --param dtype=float32 --param seed=17
    pact verify FIRST_ID --json
    pact verify SECOND_ID --json
    pact l6-report FIRST_ID SECOND_ID

Check signed receipts and actual placements. Preserve the comparison JSON, device names,
drivers and commit in a new report only after both comparisons finish. Do not publish
tokens, host URLs or private credentials. The two original jobs cost credits. Their
verification runs have no researcher charge. The forced checks leave the global sampling rate unchanged.
The wizard's Node ID is optional. A pinned job waits for the specified node. An automatic
replay clears that pin and excludes the original producer node. KAI placement is not supported by this pin.

## Load mix and traces

    pact load-mix --project PROJECT --pool campus COMPUTE MEMORY TRAIN INFERENCE IDLE

Replace these five placeholders with distinct ready physical node IDs. The command checks
the quotes then submits concurrently. Scheduling, capacity and cumulative credit holds
can still delay or reject individual jobs. Inspect every submitted ID before retrying.
Use only the compute position for the GTX. The remaining slots run a bounded memory copy,
a small BERT-style encoder fine-tune, stochastic inference requests and an idle allocation.
Use pact verify JOB_ID --json for each fingerprint. Collect metrics from the agent home's
metrics directory, one CSV per job and fence. Compare only overlapping execution windows.
Hardware metrics describe the whole device. Progress is the latest SDK observation and
can repeat. Do not sum device energy across jobs sharing a GPU.

## Outstanding physical checks

No two-device verdict or five-node measurement was obtained in this session.
The private endpoint returned HTTP 502. Restore the owner API on port 8767 and check
/api/health through private Serve. The GTX policy remains restricted, so no ResNet
training was run. Windows GTX 1650 uses a conservative FP32 contiguous fallback pending
real validation. Refit L4 only with representative labelled traces. Do not infer
centroids from the paced proxies. A throttled, low passport needs a cool repeat.
The benchmark checks throttle flags at its boundaries and may miss transient events.
