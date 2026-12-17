# Does the digital twin work as intended?

**Everything here is simulated.** The digital twin (`pact-compute/backend/pact/platform/twin/`) is a discrete-event simulation that
replays the Alibaba openb GPU trace through PACT's own scheduler. The comparison in section 5 uses B's replays of the same trace through
the **real KAI Scheduler** on simulated (KWOK) nodes (`reports/s1/`).

Numbers come from `twin_validation.json` in this folder, written by
`PYTHONPATH=backend python scripts/twin_validation.py --seeds 10` (from `pact-compute/`, 17 December 2026, on this branch before its first commit (base 8432ac2), 14.5 minutes on the
laptop, one simulation at a time). The checks run in the test suite at a smaller size: `tests/test_twin_validation.py`.
Seeds 1 to 10. Intervals are 95 %: t intervals over seeds, or a bootstrap (4,000 resamples of the seeds) where it says so.

## Summary

| Check | Result |
| --- | --- |
| Conservation: every job in exactly one state, no GPU above 100 % | **Pass**, after two fixes (below). 17,242 events replayed independently in 4 set-ups, 0 problems. |
| Same seed, same result | **Pass** (synthetic and openb, whole report identical). |
| Different seeds | Allocation is stable (CV 4 % on openb, 13 % synthetic). Tail waits are not (CV 20 % openb, 131 % synthetic). |
| Known answers | **All pass**: lone job waits 0; at 10 % load the longest wait is 20.5 s (bound: one 30 s cycle); doubling capacity lowers mean and p95 wait in 10 of 10 seeds. |
| Reclaim lowers inference p95 wait (paper: −71 %) | **Not reproduced at 10 seeds.** −71 % holds on seeds 1-5 only. Over seeds 1-10: **−31 %** (ratio of means, bootstrap CI −65 % to +13 %), per-seed mean −8 % (CI −99 % to +82 %). Counting jobs that never started: **−47 %** (CI −66 % to −29 %), lower in 10 of 10 seeds. |
| Trace fidelity | GPU counts, fractional share and QoS mix within 2.4 points of the whole file. Durations: median 10 % longer, KS test rejects "same distribution" at 5 % (D = 0.028 against 0.024). Arrival times compressed about **71×** (20-node slice) and **45×** (paper set-up). |
| Against real KAI (RQ5) | Allocation within **0.8 points** at 20 and 100 nodes (−8 points at 2 nodes). Wait p95 within −20 % to +10 %. Median wait 2× KAI's (the twin schedules every 30 s, KAI about every second). The twin evicts **less than half as often** at 20 nodes. The same outcome for 83-87 % of jobs. |

## Bugs found and fixed (each with a failing test first)

1. **Jobs missing from the summary.** A job that was preempted and is waiting again at the end of the window was counted nowhere:
   not completed, not running, and not in "waiting at the end" (which only counted jobs that never started). Jobs cut by `max_jobs`
   and jobs larger than any node were dropped silently too. On the original engine, one small run reported 31 arrivals, 24
   completed and 1 waiting, so 6 jobs were missing. The summary now adds `jobs_in_trace`, `jobs_rejected`, `jobs_after_window`,
   `jobs_running_at_end` and `jobs_requeued_at_end`, and they add up
   (`test_every_job_is_accounted_for_once_including_requeued_and_rejected`, `test_too_big_jobs_are_rejected_not_dropped`).
2. **The twin did not tell the scheduler which work was borrowed.** The live platform marks work admitted beyond its project's quota
   (`Workload.over_quota`, `allocation.py`). The scheduler reclaims that work first. The twin never passed the flag: the scheduler
   saw 874 running entries in that small run, and none was marked borrowed. So the twin ran a slightly different reclaim order
   from the live platform. The flag is now set with the live platform's rule
   (`test_running_work_admitted_over_quota_reaches_the_scheduler_as_borrowed`). The effect on results is small. The no-reclaim runs
   are identical to the paper's data. The reclaim runs moved a little (seed 1 inference p95 3,483.6 → 3,497.6 s; seed 5 11,264.8 →
   11,103.0 s).

Not tuned: no parameter was changed to bring the twin closer to KAI or to the paper.

## 1. Conservation

`validation.check_timeline` replays the twin's recorded event log on its own: arrive, start (with GPUs), finish, stop, GPU down or up.
It checks the following:

* each job arrives once and at its trace time;
* a job starts only while waiting and stops only while running;
* it is placed on as many distinct GPUs as it asked for, never on a GPU out of service;
* no GPU holds more than one unit at any time;
* at every instant, nothing runs on a failed or quarantined GPU;
* the replay ends in the same completed, running, waiting and requeued counts as the engine's own ledger.

| Set-up | Events | Problems | Highest load on one GPU | Ledger adds up | Replay = engine |
| --- | ---: | ---: | ---: | --- | --- |
| synthetic, overloaded, GPU failures, ⅓ cheating nodes | 1,843 | 0 | 1.00 | yes (504 = 1 after window + 349 + 24 + 119 + 11) | yes |
| synthetic, carbon-aware, spread | 1,110 | 0 | 1.00 | yes | yes |
| openb 20 nodes 1 h (S1 slice) | 2,103 | 0 | 1.00 | yes (607 = 240 + 140 + 194 + 33) | yes |
| openb 8 nodes 24 h (paper set-up, seed 1) | 12,186 | 0 | 1.00 | yes (1,847 = 1,669 + 65 + 110 + 3) | yes |

## 2. Determinism

Two runs with the same configuration and seed give identical results, every field except the wall-clock runtime. Across seeds 1-10:

| Set-up | Allocation, mean (95 % CI) | CV | Jobs completed, CV | Inference p95 wait, mean (CI), CV |
| --- | --- | ---: | ---: | --- |
| synthetic 8 nodes 24 h | 0.699 (0.634-0.764) | 13 % | 5 % | 65 s (4-125 s), 131 % |
| openb 20 nodes 1 h | 0.814 (0.789-0.840) | 4 % | 29 % | 1,157 s (991-1,323 s), 20 % |

On openb a seed also draws a different node sample and a different block of the trace, so capacity varies (31-58 GPUs at 8 nodes).
Allocation is consistent across seeds. Tail waits are not: a statement about p95 wait needs many seeds and an interval (section 3).

## 3. Known answers

* **Empty cluster:** one job arriving at 100 s for 900 s starts at 100 s and finishes at 1,000 s. Wait 0. Pass.
* **Near-zero load** (synthetic, 10 % offered, 4 nodes, 24 h, 10 seeds, 244 jobs): median wait 0 s, longest 20.5 s. The twin schedules
  in 30 s cycles, so "nothing waits" means "no wait beyond one cycle". Pass.
* **Doubling capacity, same jobs** (synthetic at 110 % of 4 nodes, then the same jobs on 8 nodes): mean and p95 wait fall in 10 of
  10 seeds. For example, seed 1: mean 551 → 169 s, p95 2,190 → 26 s. Pass.
* **Quota reclaim and the inference p95 wait.** Paper set-up: openb, 8 nodes, 24 h, bin-packing. Reclaim on against off, same seed:

| Seed | GPUs | p95, reclaim (s) | p95, no reclaim (s) | Change | Change, counting unstarted |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 58 | 3,498 | 45,181 | −92 % | −76 % |
| 2 | 45 | 4,534 | 13,357 | −66 % | −79 % |
| 3 | 47 | 8,413 | 26,567 | −68 % | −86 % |
| 4 | 39 | 2,350 | 3,216 | −27 % | −3 % |
| 5 | 37 | 11,103 | 16,741 | −34 % | −33 % |
| 6 | 42 | 72,461 | 76,785 | −6 % | −13 % |
| 7 | 48 | 15,343 | 21,753 | −29 % | −41 % |
| 8 | 52 | 49,445 | 11,133 | **+344 %** | −27 % |
| 9 | 47 | 14,333 | 39,398 | −64 % | −47 % |
| 10 | 31 | 28,775 | 48,514 | −41 % | −46 % |

  * The paper's −71 % is the ratio of the seed means of seeds 1-5. That holds again here: −71.3 % on seeds 1-5.
  * With seeds 1-10, the ratio of means is **−31 %** (bootstrap 95 % CI −65 % to +13 %). The mean of the per-seed changes is
    −8 % (t CI −99 % to +82 %).
  * Reclaim lowered the p95 in 9 of 10 seeds. Seed 8 is the outlier.
  * The paper's measure is biased toward reclaim. It counts only jobs that started, and without reclaim far fewer inference jobs
    ever start (seed 3: 586 of 1,153 against 1,095). The jobs that wait longest are left out of the no-reclaim p95. If a job that
    never started is counted as waiting until the window ends (a lower bound for it), the p95 falls by **47 %** (ratio of means,
    CI −66 % to −29 %; per-seed mean −45 %, CI −65 % to −25 %), in 10 of 10 seeds.
  * **Conclusion:** reclaim clearly helps inference waits, but −71 % is too precise and too large. Quote about −45 % (CI roughly
    −25 % to −65 %), with the censoring stated.
  * This agrees with the results registry's finding: the per-seed mean was −57 % (CI −77 % to −36 %) on the paper's 5 seeds.

## 4. Trace fidelity

Pooled over seeds 1-10: the jobs `sample_openb` hands the engine, against every GPU pod in `openb_pod_list_default.csv` (8,152 pods with GPUs).

| Measure | Sample, 20 nodes 1 h | Sample, 8 nodes 24 h | Whole file | Tolerance | Verdict |
| --- | ---: | ---: | ---: | --- | --- |
| 1-GPU jobs | 99.3 % | 99.0 % | 98.9 % | ±2 points per GPU count | pass (largest gap 0.3 points) |
| Fractional GPU requests | 45.9 % | 44.1 % | 43.6 % | ±5 points | pass (2.4 and 0.5 points) |
| QoS: inference / batch / train | 57.5 / 41.4 / 1.2 % | 58.2 / 40.3 / 1.6 % | 56.8 / 41.7 / 1.5 % | ±5 points | pass (largest gap 1.5 points) |
| Duration median | 600 s | 600 s | 545 s | ±20 % | pass (+10 %) |
| Duration p90 / p99 | 5,556 / 64,498 s | 6,599 / 170,469 s | 6,260 / 112,967 s | — | the extreme tail depends on the block |
| Duration distribution (KS) | D = 0.028 (5 % critical 0.024) | D = 0.025 (critical 0.019) | | | **fails the strict test**: a small but real shift |

**Arrival times are compressed.** `traces.sample_openb` keeps each pod's GPU count, fraction, QoS class and duration. It squeezes the
creation times of a contiguous block of the trace linearly into the window, so the offered load is 85 % of the sampled capacity.
The real span of the block divided by the simulated span is about **71×** for the 1-hour, 20-node slice and **45×** for the 24-hour,
8-node set-up. Durations are not compressed. Inter-arrival patterns, diurnal cycles and bursts in the trace are therefore not the
cluster's real ones. Other mapping choices:

* pods without GPUs are dropped;
* fractions are rounded to 5 % steps;
* durations are at least 30 s;
* QoS LS → inference, BE → batch, Burstable and Guaranteed → train;
* the anonymised G2/G3 GPUs are V100-32GB stand-ins.

## 5. Against the real KAI Scheduler (RQ5)

The twin and the S1 replays sample with the same function (`traces.sample_openb`) and the same seed, nodes, hours, load, number of
projects and quota per project. The test `test_the_twin_gets_the_same_slice_as_the_kai_replay` and the JSON's `same_slice` confirm
it: same first pod, same pod count, same GPUs, same quota. Twin error = twin − KAI. Twin as configured: 30 s cycle, bin-packing,
reclaim.

| Measure | 2 nodes (10 GPUs, 6 min) twin / KAI | 20 nodes run a (105 GPUs, 1 h) | 20 nodes run b | 100 nodes (501 GPUs, 1 h) |
| --- | --- | --- | --- | --- |
| GPU allocation | 70.8 % / 78.8 % (−8.0 pt) | 85.6 % / 86.4 % (−0.8 pt) | 85.6 % / 86.6 % (−1.0 pt) | 78.2 % / 78.9 % (−0.7 pt) |
| Wait p50, all (s) | 18.2 / 2.0 | 27.7 / 14.9 | 27.7 / 15.4 | 27.3 / 29.3 |
| Wait p95, all (s) | 44.5 / 108.7 (−59 %) | 1,050 / 1,314 (−20 %) | 1,050 / 1,271 (−17 %) | 1,212 / 1,099 (+10 %) |
| Wait p95, inference (s) | 85.3 / 137.9 | 1,240 / 1,461 (−15 %) | 1,240 / 1,388 (−11 %) | 1,316 / 1,189 (+11 %) |
| Wait p95, batch (s) | 29.6 / 39.8 | 270 / 425 (−36 %) | 270 / 332 (−19 %) | 297 / 247 (+20 %) |
| Completed | 4 / 6 | 240 / 230 (+4 %) | 240 / 230 | 1,146 / 1,225 (−6 %) |
| Running at the end | 14 / 15 | 140 / 130 | 140 / 127 | 660 / 583 (+13 %) |
| Waiting at the end | 17 / 14 | 227 / 247 | 227 / 250 | 875 / 873 (0 %) |
| Evictions | 7 / 13 | 438 / 1,094 (−60 %) | 438 / 849 (−48 %) | 3,211 / 2,946 (+9 %) |
| Fairness (Jain) | 0.990 / 0.990 | 0.999 / 0.998 | 0.999 / 0.998 | 0.996 / 0.996 |
| Fragmentation | 51 % / 46 % | 67 % / 70 % | 67 % / 73 % | 47 % / 53 % |
| Same outcome per job | 83 % | 85 % | 87 % | 84 % |
| Median per-job wait difference | 16 s | 16 s | 17 s | 23 s |
| Rank correlation of per-job waits | 0.05 (22 jobs) | 0.70 | 0.70 | 0.73 |

**Where the twin agrees:** time-averaged allocation (within 1 point at 20 and 100 nodes), fairness, jobs waiting at the end, and the
order of waits across jobs (rank correlation about 0.7). The tail waits are within about 20 %. That is close to the 3 % spread
between B's two identical 20-node runs plus the twin's coarser cycle.

**Where it disagrees, and why:**

* **Median wait** is about twice KAI's at 20 nodes. The twin schedules every 30 s, KAI about every second. With a 5 s cycle
  (sensitivity row in the JSON, not a tuned result) the twin's median falls to 4.9 s against 14.9 s. Part of KAI's median is
  PACT's own submission delay (1.6 s wall × 4 speed-up).
* **Evictions** at 20 nodes: the twin evicts less than half as often. Most of KAI's evictions are bin-packing consolidation
  (518 of 584 logged reasons in run b), which PACT's scheduler does not do. At 100 nodes the twin evicts 9 % more, because KAI's mix
  there is mostly reclaim.
* **Train jobs** (4 at 20 nodes) wait far longer in the twin (p95 253 s against 31 s). With 4 jobs this is noise-level, but it is a
  disagreement.
* **At 2 nodes** (6 minutes, 35 jobs) everything is too small to compare: the twin allocates 8 points less.
* **Known differences between the two set-ups:**
  * S1 ran at 4× speed at 20 nodes, which enlarges PACT's delays;
  * an 8-GPU job is one pod in the twin and 8 pods in KAI;
  * an evicted S1 job restarts from zero, while the twin resumes from a 10-minute checkpoint;
  * at 100 nodes PACT itself delayed submissions (p95 162 s), which inflates KAI's waits.

**Verdict for RQ5:** on allocation, fairness, queue length and the order of waits, the twin predicts the real KAI Scheduler on this
trace within about 1 point and 20 %. It does not reproduce KAI's consolidation evictions or its sub-cycle median latency. Do not use
it for those.

## Limits

* The KAI side is one run per size (two at 20 nodes). The twin side is deterministic. No interval is given for the KAI comparison.
* The validation uses only the openb trace and synthetic load. The fleet mode (simulating the organisation's own GPUs) is covered
  by the conservation checks of the engine, not compared with anything real.
* Calibrated GPU profiles (another session's work) had not landed on `main` when this ran. The twin uses catalogue specifications.
