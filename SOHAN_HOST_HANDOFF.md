# Sohan's host steps and the remaining work, 18 December 2026

These steps were in Nithesh's handoff, but they can only be done on the laptop that runs the shared server. Nithesh's
own part is in [NITHESH_HANDOFF.md](NITHESH_HANDOFF.md).

**Done on 18 December, about 3:00 IST: sections 2 and 3.** The rehearsal on the real data passed, and the server on port
8767 now runs `3055545`, plus the photo fix below in its console. The 29 jobs and the wallet totals are unchanged, and
the three GPUs reconnected. The backup, the old console and the old state files are in
`pact-compute/.local/upgrade-backups` on Sohan's laptop. Upload, the processor classifier and deletion were tested on
the live server through Tailscale. **No image has run on a real GPU yet:** no owner has switched on private files.

Last audit, 18 December about 2:21 IST (Sohan's, not repeated since): server on port 8767 at `bb510cf`, SQLite, three
GPUs connected, no active workloads, no holds, RTX Lab has 10 credits, a quota of 1 and a limit of 2. The accounts
`sohan`, `sashank` and `nithesh` did not exist.

## 1. Order for today

- [ ] **Nithesh stops his old agent first.** It still answers challenges, which load his GTX 1650. `reclaim on` doesn't stop them in that version.
- [x] Rehearse the upgrade on a copy (section 2).
- [x] Upgrade the server (section 3). **If there isn't enough time before 9:30, present on the old server or the local demo and upgrade afterwards.**
- [ ] Create the three accounts (section 4).
- [ ] Sashank and Sohan update their agents (section 5).
- [ ] Run the checks between laptops (section 6).

## 2. Rehearse the upgrade, with the server still running

From `pact-compute` in an updated checkout, **not** the live folder. The script only reads the live file. It makes a
consistent backup, adds the new tables to the backup and compares the rows and wallet totals.

```powershell
.\.venv\Scripts\python.exe scripts\rehearse_upgrade.py --db "<live folder>\pact-compute\.local\faculty-demo\demo.db" --copy "<backup folder>\demo-before-upgrade.db"
```

- `"ok": true` and 10 added tables: go on. Keep the copy; it is also your backup of the data at that moment.
- `"ok": false`: stop. `problems` names the difference. Don't upgrade.

**The missing Alembic revision table is not a blocker on SQLite.** Compared on empty databases, `bb510cf` and this
version differ only by 10 new tables. No existing table changes. The server creates missing tables when it starts, so no
`alembic stamp` or `alembic upgrade` is needed. Those remain necessary on PostgreSQL. The live file itself has not been
tested, which is what this rehearsal is for.

## 3. Upgrade

- [ ] No running or queued jobs and no holds: `unfinished_workloads` and `wallet_held_cents` are both 0.
- [ ] Stop the demo with its own stop command. Then make a second copy with the script above and a new file name. Also copy the rest of the `.local\faculty-demo` folder, which holds keys and artifacts.
- [ ] In the live folder: `git fetch origin`, then switch to the merged `main`. Run `npm.cmd ci` and `npm.cmd run build` in `frontend`.
- [ ] Start the demo as before, on port 8767 with the same state folder. Port 8772 has different data.
- [ ] Check that `/api/health` is ok, the three GPUs are back, old jobs and balances are unchanged, and the Tailscale address works from another laptop.
- [ ] **Rollback:** stop the server, switch back to `bb510cf`, rebuild and start. The old version ignores the new tables. Restore the backup only if data is wrong, because that loses everything written since.

## 4. Three equal accounts

In the upgraded console, signed in as admin, open **People and access**:

- [ ] Add a person: `sohan`, `sashank`, `nithesh`, each with the role **researcher**. Confirm the names with their owners. Send each temporary password privately; it is shown once.
- [ ] Project membership: choose RTX Lab, choose the person, then **Add project member**. Repeat for all three. People already in the project can't be added again, so a lead is never demoted by accident. The CSV import does not attach projects.
- [ ] Check the result without reading any secret. Exit code 2 means that something is missing:

```powershell
.\.venv\Scripts\python.exe scripts\check_presenters.py --db "<live folder>\pact-compute\.local\faculty-demo\demo.db" --project rtx-lab --users sohan sashank nithesh
```

On the old server there is no membership control. There an administrator can use `POST /api/v2/projects/{id}/members`.

## 5. Agents on the RTX 4050 and RTX 3060

- [ ] Same commit as the server. Same `PACT_AGENT_HOME` and keys. Never enroll again or run two agents for one GPU.
- [ ] The owner chooses a stop temperature for each session and sets `PACT_OWNER_TEMP_C`. Without it the updated agent is monitor-only, on purpose. The RTX 3060 reached 87 °C and needs a fresh yes from Sashank.
- [ ] Set `PACT_ALLOW_PRIVATE_FILES=1` only if that owner agrees to receive pictures. Remove both settings afterwards.
- [ ] Start with `scripts\pact-agent.ps1 run --interval 1`.
- [x] Sohan's RTX 4050 (18 Dec, about 3:20 IST): limit 75 °C, private files on. Four sample drawings ran on it in 19 s at up
  to 41 °C. Its driver reports `sw_thermal_slowdown` even at 38 °C, which made the guard stop every job; that flag now
  counts only within 10 °C of the owner's limit, and hardware thermal flags still stop at once.
- [ ] Sashank, in his `pact-compute` folder: Ctrl+C on the old agent, `git fetch https://github.com/afkscoped/Pact-Compute.git main`,
  `git switch -c sashank/el-agent FETCH_HEAD` (after committing his own work), then
  `$env:PACT_OWNER_TEMP_C = '75'; $env:PACT_ALLOW_PRIVATE_FILES = '1'` and `.\scripts\pact-agent.ps1 run --interval 1`.
  Same Python environment and `PACT_AGENT_HOME` as before; no new enrollment.
- [ ] Nithesh's GTX 1650 can be lent only by Nithesh, on his laptop (mode B of his handoff, limit at most 75 °C, set with
  `PACT_ALLOW_GTX1650=1`). Run the sample drawings on it first and watch the temperature.
- [ ] Check: on **My compute → Private images**, each lent machine says "Ready for private files".

## 6. Checks between laptops

Each job needs a yes from the owner of the GPU it runs on. Run them one at a time, then the two-GPU ones.

| # | Submitted by | Runs on | Shows |
|---|---|---|---|
| 1 | Sohan | Sashank's RTX 3060 | Remote inference |
| 2 | Sashank | Sohan's RTX 4050 | The reverse |
| 3 | Nithesh, from his browser | RTX 4050 or RTX 3060 | Use from a laptop that does no GPU work |
| 4 | Sohan and Sashank | Both RTX GPUs | Two jobs at once |
| 5 | Anyone | Simulated cluster | Slicing |
| 6 | Anyone | Local processor | Offline fallback |

For each job note the machine, temperature and power, logs, result, verification, charge and released hold. Put redacted
notes in `reports/sohan/2026-12-18/`. No third physical job: the project limit is 2 and the GTX 1650 stays monitor-only.

## 7. Numbers to quote, with their limits

| Result | Number | Limit |
|---|---|---|
| Cheating cases flagged by the six checks | 814 of 1,200, with 0 of 200 honest GPUs flagged | Modelled evidence. A node that copies every reading is caught only by a repeat on another machine, or not at all. |
| Rule-breaking starts | 0 with rules, 414 of 1,600 without | Simulated queue. The daytime limit added 0.20 h to the mean wait (95% interval 0.05 to 0.38). |
| Coordinated pricing, one decision per agent | Automaton test F1 0.909 | **The simpler price-drop test also reached 0.909.** Don't say the automaton is better here. Thirteen scripted agents. |
| Waiting for a cleaner grid | 6.4% fewer modelled grams, 2.2 h more delay | Great Britain data, not local emissions. Joules don't change. |
| Kill and resume of training | Identical weights after 3 kills | Laptop processor and a very small model. Says nothing about GPU recovery time. |

Older text quotes 114 of 200 false alarms on hot GPUs. That was the code of 15 December. The check now asks for a new
measurement instead of raising a flag.

## 8. What is still open

[EL_TRACKER.md](EL_TRACKER.md) has every roadmap item. No box is closed by this file. In order of value:

1. The shared-server steps above, then one real image inference on a cleared RTX laptop.
2. Contract and billing page. The backend is ready (`platform/api_work.py`, `tests/test_work_ledger.py`). Keep it labelled as a sandbox. Real billing by useful work stays off until Sohan approves it.
3. Producer page with earnings, holds and editable sharing limits (R4.3-2, R12.3-1).
4. New KWOK and KAI runs (R7.2), on Sashank's laptop. They need Docker.
5. Comparison with pinned versions (R9-6) and the report on failures (R10.2-2). Nithesh does the literature table (R10.2-1).

**Good to know**
- A new page needs a route in `main.tsx`, an entry in `workspaces.ts` and help text in `help/content.ts`. A new `/api/v2` route must be in `tests/v2_policy.py`.
- Building the console deletes `frontend/dist` first, so stop the demo in that folder before you build.
- `tests/postgres` rewrites `reports/final-validation/contention-postgres.json`. Restore it with `git restore`.
- The PostgreSQL database in `.env` belongs to the team. Never test, reset or downgrade it.
