# Handoff to Nithesh, 18 December 2026 (light version)

This is the only file you need. It is cut down to what a GTX 1650 laptop can do comfortably: no GPU load, no Docker, no
local demo server and no full test suite. It replaces the longer handoff of the same date.

**Your GTX 1650 is monitor-only by default.** It reached 86 °C and throttled earlier. Since 18 December you may lend it
for short jobs if **you** agree (section 1, mode B): the agent then refuses any stop temperature above 75 °C and stops a
job at your limit. Nobody can switch this on from the website; only you, on your laptop. Run no GEMM, benchmark or
training on it yourself.

| Part | What | When |
|---|---|---|
| 1 | Make your GPU safe by updating the agent | **First, before anything else** |
| 2 | Get your own login and check it | Before 9:30 |
| 3 | Two light checks with your laptop connected | Before 13:30 |
| 4 | One writing task, no GPU | When the rest is done |

Everything else is done by Sohan and Sashank. See section 6.

## 1. Update your agent

The agent you are running still answers verification challenges, and **each challenge puts load on your GPU**.
`reclaim on` is not enough: in that version it stops jobs but not challenges. Only the updated agent stops both.

1. In the agent's window press **Ctrl+C**. Your GPU is safe from this moment.
2. In your existing clone, save your own work first. `git status` should show nothing you still need to commit.
3. Get the new code. These two commands work whichever repository your `origin` points to:

```powershell
git fetch https://github.com/afkscoped/Pact-Compute.git main
```

```powershell
git switch -c nithesh/el-light FETCH_HEAD
```

4. Start the agent again from the `pact-compute` folder, in the same Python environment as before. If you used to set
   `PACT_AGENT_HOME`, set it to the same folder now. Choose **one** mode.

**Mode A, monitor only (the default; use it whenever you are not sure):**

```powershell
Remove-Item Env:PACT_OWNER_TEMP_C, Env:PACT_ALLOW_PRIVATE_FILES -ErrorAction SilentlyContinue
```

```powershell
.\scripts\pact-agent.ps1 run --interval 1
```

- [ ] The first lines say **`Monitor only. No CUDA warm-up, workloads or challenges.`** If you don't see that, press Ctrl+C and tell Sohan.
- [ ] No line starting with `challenge` appears in the next ten minutes.
- [ ] On the shared website, `nithesh-gtx1650` is connected, shows a temperature and is marked reclaimed.

**Mode B, lend your GPU for short jobs (only if you agree, with the laptop on a hard surface and plugged in):**

```powershell
$env:PACT_OWNER_TEMP_C = '70'; $env:PACT_ALLOW_GTX1650 = '1'; $env:PACT_ALLOW_PRIVATE_FILES = '1'
```

```powershell
.\scripts\pact-agent.ps1 run --interval 1
```

- `70` is the stop temperature. You may choose lower; above 75 the agent stays monitor-only. Leave out
  `PACT_ALLOW_PRIVATE_FILES` if you don't want other people's photos copied to your laptop while they are processed.
- [ ] The first lines do **not** say `Monitor only`, and the website no longer shows your GPU as reclaimed.
- [ ] Tell Sohan you are in mode B. He runs one sample-drawings job on your GPU first, and you watch the temperature.
- [ ] To stop lending at any moment: Ctrl+C, close the window (this clears the settings) and start mode A.
- [ ] If the agent stops itself with `Owner thermal stop`, leave it in mode A for the rest of the day.

Do **not** enroll again, start a second agent or delete the `.pact-agent` folder. Your registration is kept. This agent
also works with the shared server as it runs now, so you don't have to wait for the server upgrade.

## 2. Your login

Sohan creates your account, adds it to the RTX Lab project and sends you the temporary password privately. Don't share
it or post it in a chat, and don't borrow the admin login.

- [ ] Sign in at the shared Tailscale address, choosing **Operations and research**, and change the password.
- [ ] My compute shows the RTX Lab project.
- [ ] Open a job that Sohan or Sashank ran. You can see its logs, readings and verification.
- [ ] People and access is not available to you. That is correct for a researcher.
- [ ] Preview a job for `lab-rtx` or `sashank-rtx3060`. **Submit it only after that laptop's owner says yes.** It runs on their GPU, never on yours.

**If the site is down while you present**, open `reports/sohan/2026-12-18/brief.html` and `cpu-demo.html` from the same
folder by double-clicking. They need no server and no internet. Say that they are recorded results.

## 3. Two light checks

Write the results in `reports/nithesh/2026-12-18/README.md`: commit, UTC time, what you did, what happened, and anything
that failed. A failure is a useful result; write it down as it is.

**T10, lost and recovered sensors.** Your laptop goes offline, so ask Sohan to watch the website and note the times.
- [ ] With the monitor-only agent running, turn Wi-Fi off for two minutes, then on again.
- [ ] After about 30 seconds your GPU must show as stale. It must never show 0 °C or 0 W.
- [ ] Note the last good reading, the length of the gap and how long recovery took.

**T25, live page recovery.** Use a job that is already running. Don't start one for this.
- [ ] Open the job's page, refresh it, turn Wi-Fi off for 30 seconds and turn it on again.
- [ ] The page catches up, with no event missing or shown twice.
- [ ] After Sohan has upgraded the server: download `/api/v2/lab/workloads/JOB_ID/export.csv`. It must contain no name and no private address.

**Optional tests.** They use made-up readings, not your GPU, and took about 5 seconds on Sohan's laptop. Skip them if you
have no working `.venv`; CI runs them too.

```powershell
$env:PACT_DATABASE_URL = "sqlite:///$($env:TEMP -replace '\\','/')/pact_test.db"; $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
```

```powershell
& .\.venv\Scripts\python.exe -m pytest -q tests/test_el_guard.py tests/test_sharing_lab.py
```

## 4. One writing task (R10.2-1)

Create `reports/nithesh/2026-12-18/literature.md`: one table row for each paper in section 10.2 of
[EL_VALIDATION_ROADMAP.md](EL_VALIDATION_ROADMAP.md), with these columns: title, venue and year, link, DOI if there is
one, the number it reports, what that number is measured against, and "replicated by us: yes/no". Open each paper and
check the number. Never put their numbers and ours in one column.

Leave T07 (false alarms per workload) until after the evaluation. It needs recorded sessions only, never a heated GPU.

## 5. Send your work

```powershell
git add reports/nithesh
```

```powershell
git commit -m "Nithesh: monitor-only check, T10, T25 and literature table"
```

```powershell
git push https://github.com/afkscoped/Pact-Compute.git nithesh/el-light
```

Then tell Sohan. Never push to `main` or force-push. Never commit `.env`, `.local`, `.pact-agent`, passwords or tokens.

## 6. What you don't have to do

| Work | Who |
|---|---|
| Back up and upgrade the shared server, create the accounts | Sohan, [SOHAN_HOST_HANDOFF.md](SOHAN_HOST_HANDOFF.md) |
| Real GPU jobs, image inference, two-GPU runs | Sohan and Sashank, on the RTX 4050 and RTX 3060. Your GPU joins only in mode B. |
| New Kubernetes and KAI runs, full test suite, browser tests | Sashank's laptop and CI |
| Local demo (`pact-demo.cmd`) on your laptop | Optional. Option 8 downloads a lot and builds the console. If your laptop struggles, use the shared website and the offline brief. Record that you did not run the local demo; someone else's run doesn't count as yours. |

## 7. Prompt for your coding agent

> Read NITHESH_HANDOFF.md and follow it in order. This laptop is weak and its GTX 1650 is monitor-only unless I start
> mode B myself: never run anything on the GPU yourself, never set mode B's settings for me, never start Docker or a local demo server, and never run the full test suite. Do not enroll the
> agent again or touch the shared server, its database or any account. Help me with section 1, then sections 3 and 4.
> Write evidence only in `reports/nithesh/2026-12-18/`. Record failures as they are. Ask me before submitting any job.
