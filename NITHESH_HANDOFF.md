# Handoff to Nithesh, 18 December 2026

Branch: `sasha/el-integration-1217`. Continue on this branch. Do not merge it into `main`, and do not deploy it.

**Your GTX 1650 is monitor-only.** Do not run GEMM, CUDA warm-up, benchmarks, inference, training or challenges on it. It reached 86 C and throttled earlier. Every test below works without using your GPU.

## Mandatory three-laptop demo gate

Sashank, Nithesh and Sohan each run `pact-demo.cmd` on their own laptop and follow [DEMO_MASTER_GUIDE.md](DEMO_MASTER_GUIDE.md). A result from one laptop never counts for another person.

- [ ] Each presenter checks the admin, producer, consumer and reviewer paths, slicing and clustering, billing, verification, research replay and offline use.
- [ ] Rehearse a host transfer with one writer and the original device identities.

## 1. Start

In PowerShell. If you already have a clone:

```powershell
git fetch origin
```

```powershell
git switch sasha/el-integration-1217
```

Then, from `pact-compute/frontend`:

```powershell
npm.cmd ci
```

```powershell
npm.cmd run build
```

Rebuild after every pull. The launcher keeps an older build if it finds one.

Then run `pact-demo.cmd` from the repository folder. Option 8 prepares the Python environment and the offline files, and needs internet once. Option 1 starts your own local platform on port 8771. Option 4 starts the offline replay on port 8773. Option 6 stops a profile.

These modes use their own SQLite database on your laptop. They cannot change the central server.

## 2. What is new and where to look

| Open | What to try |
|---|---|
| Lab > Checks and studies (`#/lab/checks`) | Five research questions, rule examples, what each check adds, misuse pairs, sharing one GPU |
| My compute > Private images (`#/compute/images`) | Upload pictures and see why each machine can or cannot take them. Without a real machine that its owner has opted in, no job can run. That is correct. |
| Any job page | "Six checks, one by one": each verification check with its own result, age and next step |

Available through the API only, with no page yet: signed work contracts and the sandbox ledger (`/api/v2/work/...`), runtime rule monitor (`/api/v2/lab/rules/runtime`), device capabilities (`/api/v2/lab/capabilities`), access ledger (`/api/v2/lab/access`).

## 3. Your tasks

Put evidence in a new dated folder, `reports/nithesh/2026-12-18/`. Never overwrite an older report. For each run, write down the commit, the UTC time, the laptop, what you did, what happened and every failure.

**Demo check, do this first**
- [ ] Start options 1 and 4 and sign in with each of the five local accounts.
- [ ] Open every page in section 2 and write down anything broken or unclear.
- [ ] Turn Wi-Fi off and repeat option 4.

**T10, lost and recovered sensors**
- [ ] Run `tests/test_el_guard.py` (command in section 4). It uses fake readings.
- [ ] With the owner agent in monitor-only mode, disconnect the network for two minutes, then reconnect. The GPU must show as stale. It must never show 0 C or 0 W, and no credits may move.
- [ ] Record the last good reading, the longest gap and the recovery time.

**T25, stream and recovery**
- [ ] Run `tests/test_sharing_lab.py`. It checks missing, repeated and late samples with fixed data.
- [ ] Start a simulated job, refresh the browser, go offline for 30 seconds and return. Compare the page with the job's event list.
- [ ] Download `/api/v2/lab/workloads/JOB_ID/export.csv` and check that no name or private address is in it.
- [ ] Sign in as a person outside the project. That person must not be able to open the job or its CSV.

**T07, false alarms per workload**
- [ ] Analyse recorded sessions only. Do not heat a GPU to create data.
- [ ] Report flagged, passed and "not enough evidence" separately for each device and workload. Keep whole sessions together when you split the data.
- [ ] Physical sessions on the RTX 4050 and RTX 3060 need that laptop's owner, a stop temperature and a working stop test. The RTX 3060 reached 87 C and needs a new clearance.

## 4. Tests

From `pact-compute`, in one PowerShell window. The setup of `.venv` is in CLAUDE.md under "Commands that worked". The database must be a throwaway file, never the one in `.env`.

```powershell
$env:PACT_DATABASE_URL = "sqlite:///$($env:TEMP -replace '\\','/')/pact_test.db"; $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
```

```powershell
& .\.venv\Scripts\python.exe -m pytest -q tests/test_el_guard.py tests/test_sharing_lab.py tests/test_studies.py tests/test_layers.py tests/test_policy_trace.py
```

Last results on Sashank's laptop, 18 December 2026:

| Check | Result |
|---|---|
| Backend, SQLite | 1,300 passed, 13 skipped |
| PostgreSQL 16, throwaway container | Upgrade to 0014, downgrade to 0012 and upgrade again all worked. 5 passed |
| Frontend types, unit tests and build | Passed |
| Browser and accessibility, `python scripts/e2e.py` | 26 tests passed in total. 25 passed in the full run. The private images test had a wrong expectation, was corrected and passed on its own |

These results count for Sashank's laptop only, and no test used a physical GPU.

## 5. Results to quote, with their limits

| Result | Number | Limit |
|---|---|---|
| Cheating cases flagged by the six checks | 814 of 1,200, with 0 of 200 honest GPUs flagged | Modelled evidence. A node that copies every reading is caught only by a repeat on another machine, or not at all. |
| Rule-breaking starts | 0 with rules, 414 of 1,600 without | Simulated queue. The daytime limit added 0.20 h to the mean wait (95% interval 0.05 to 0.38). |
| Coordinated pricing, one decision per agent | Automaton test F1 0.909 | **The simpler price-drop test also reached 0.909.** Do not say the automaton is better here. Thirteen scripted agents. |
| Waiting for a cleaner grid | 6.4% fewer modelled grams, 2.2 h more delay | Great Britain data, not local emissions. Joules do not change. |
| Kill and resume of training | Identical weights after 3 kills | Laptop processor and a very small model. Says nothing about GPU recovery time. |

Older text quotes 114 of 200 false alarms on hot GPUs. That was the code of 15 December. The check now asks for a new measurement instead of raising a flag.

## 6. Bugs fixed in this work

- Training jobs started their data again from the first batch after a resume, and a kill during saving could destroy the only checkpoint.
- The independent rule monitor missed a job that ended late when nothing else happened in between.
- A finished job's old hold still counted against an agreement's spending limit.

**Both sides must be updated together.** Update the server and the machine agents to the same commit before using private images or resuming a training job.

## 7. Where the work stops

Sashank's session ended with this push. Nobody else is working on this branch, so you can change anything in it.

[EL_TRACKER.md](EL_TRACKER.md) lists all 93 open roadmap items with what exists and what is missing: 14 are done offline, 65 are partly done, 5 are not started, 6 need hardware and 3 need Sohan. [EL_INTEGRATION_STATUS.md](EL_INTEGRATION_STATUS.md) does the same for T01 to T27.

**Suggested order, no GPU needed:**

1. Contract and billing page. The backend is ready: `backend/pact/platform/api_work.py`, tests in `tests/test_work_ledger.py`. Show the hold, the accepted and rejected units, the refund and the split. Keep it labelled as a sandbox.
2. Producer page with bookings, earnings and sharing limits (R4.3-2, R12.3-1).
3. Operations wall (R9-4): age, temperature, memory, power and last check for each GPU.
4. Command reference generated from the command parser (R9-2), then the feature comparison table (R9-6).
5. New KWOK and KAI runs (R7.2). They need Docker and a local cluster.
6. Literature table and presentation (R10.2).

**With hardware, after each owner agrees:** T08, T12, T13, T20, T22 and T23 on the RTX laptops.

**Only Sohan:** back up the central database, migrate it to 0014, then restart the server. Real billing by useful work stays off until Sohan approves it.

**Good to know**
- A new page needs a route in `main.tsx`, an entry in `workspaces.ts` and help text in `help/content.ts`. A test fails if the help text is missing.
- A new `/api/v2` route must be listed in `tests/v2_policy.py`.
- Building the console deletes `frontend/dist` first, so stop the demo before you build.
- `tests/postgres` rewrites `reports/final-validation/contention-postgres.json`. Restore that file with `git restore` and do not commit it.

## 8. Rules

- Never push to `main` or force-push. Commit to this branch, or to your own branch made from it.
- Do not enroll a laptop again, start a second agent for the same GPU, or share tokens or passwords.
- The database in `.env` belongs to the team. Never run tests, downgrades or resets against it.
- Do not present simulated results as measurements.

## 9. Prompt for your coding agent

> Work on branch `sasha/el-integration-1217`. Read CLAUDE.md and NITHESH_HANDOFF.md first and follow section 8. The GTX 1650 is monitor-only, so run nothing on the GPU. Do section 3 in order: the demo check, T10, T25, then T07 on recorded data. Then follow the order in section 7 and update EL_TRACKER.md after each item. Write a failing test before each bug fix. Put evidence in `reports/nithesh/2026-12-18/`. Do not merge into `main`, do not deploy and do not touch the central server. Ask Nithesh before anything that uses hardware, accounts or the shared server.
