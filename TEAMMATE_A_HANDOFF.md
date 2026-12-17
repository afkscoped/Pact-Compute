# Teammate A (Nithesh): handoff, 17 December 2026

**18 December: follow [NITHESH_HANDOFF.md](NITHESH_HANDOFF.md) instead.** It is shorter, and the GTX 1650 is now monitor-only. Don't run the GPU steps below.

## Mandatory three-laptop demo gate

Every subsequent handoff must carry this gate forward. Sashank, Nithesh and Sohan each run pact-demo.cmd independently. Follow [DEMO_MASTER_GUIDE.md](DEMO_MASTER_GUIDE.md). Record the revision, UTC interval, hardware, failures and redacted evidence separately per presenter. Shared access is web-only with individual accounts. Keep Nithesh's T07, T10 and T25 validation separate.

- [x] Added isolated local and replay profiles, a shared server profile, private browser join, diagnostics, profile stop and archive reset. Local API smoke on this development machine verified five sign-ins per profile, seven seeded workloads, one proposal and four archive series after restart.
- [ ] Each presenter verifies admin, producer, consumer and reviewer paths, GPU slicing and clustering, billing, verification, research replay and disconnected use.
- [ ] Rehearse host transfer with a single writer and original device identities. Validate eligible local file inference under owner limits. GTX 1650 remains monitor-only.


**17 Dec EL update** — Read [the implementation audit](EL_IMPLEMENTATION_AUDIT.md) before the earlier instructions below. The GPU implementation at f2b4ba7 adds targeted placement, replay tooling, agent measurements and a paced single-card OpenB proxy. Physical replay agreement, simultaneous five-device load and L4 recalibration remain unproven. Start with missing sensor and thermal fixtures. Keep the GTX 1650 on short GEMM or embeddings only. No ResNet runs on this card.

Use the [release checks at the top of the upgrade plan](EL_UPGRADE_PLAN.md) for current priorities, hardware limits and evidence requirements. Earlier schedules and slide numbers are historical.

Read this file first. It replaces section 0 of `TEAMMATE_A_FINISH.md` and the parts of it that say "switch to
`sasha/batch-3-round-2`" or "never push to main": all of that work is now merged into `main`.

## 1. Where things stand

* **Everything is on `main`** (commit `24c389d` or later): batch 3 (Docker Compose, Helm, Kubernetes fixes, the S1 KAI
  trace replay), the contract-grounded agreements (offers, agreements, protocol automaton, `pact offers` /
  `pact agreements` CLI), the IEEE paper draft in `paper/`, and the faculty demo launcher. CI is green on it.
* **The evaluation demo** runs on the owner's laptop (`run-demo.cmd`): the console at `http://127.0.0.1:8767` on that
  laptop, the owner's RTX 4050 as a real GPU node (`lab-rtx`, pool `campus`) next to 12 simulated A100/H100 GPUs.
  Your GTX 1650 joining it makes it a real two-GPU, two-location setup. The demo works without you, so nothing here
  is an emergency, but it is the best thing you can add.
* Evaluations: 17 December 4:00 PM; 18 December 9:30 AM and 1:30 PM.

Changes made in your areas while you were away (read them before you continue your own work there):

* `metering.py`: work running under an agreement is charged the agreement's pinned price per GPU-hour (P1, commit
  `a5d80fa`). Marked `DECISION (needs review)` in `HANDOFF.md`.
* `gpu_task.py`: it crashed on import with "module 'platform' has no attribute 'machine'", because the folder
  `pact/platform` hid Python's own `platform` module when the file runs as a script. Fixed (`59c15c8`, test
  `tests/test_gpu_task_imports.py`).
* Nothing was changed in `platform/agent/`, `verification.py`, `reexecution.py`, `catalog.py` templates,
  `measure_templates.py` or `verifier_eval.py`.

## 2. Tonight: save your work (15 minutes)

Your last pushed commit is `4309c3d` ("continuation handoff"), but no handoff file arrived with it, so some work is
only on your PC. In your clone (for example `C:\pf`), in PowerShell:

```powershell
cd C:\pf
git status                                   # what is changed or new
git switch -c nithesh/batch-2-finish         # a NEW branch of your own, from where you are now
git add -A
git status                                   # check the list BEFORE committing
```

The list must contain **none** of: `.env`, `deploy/compose.env`, anything under `.local/`, `*.db`, `.pact-agent*`
folders, `pact-compute/deploy/monitoring/secrets/`, kubeconfigs, or files with passwords or join tokens.
Remove one with `git restore --staged <path>`. Also copy your investigation scripts into the repository so they are
not lost: `resnet_probe.py` and `gemm_compare.py` (they were only in your ignored `.local` folder) go to
`pact-compute/scripts/`. Then:

```powershell
git add pact-compute/scripts/resnet_probe.py pact-compute/scripts/gemm_compare.py   # if you have them
git commit -m "Nithesh: work in progress before the demo"
git push -u origin nithesh/batch-2-finish
```

Write 3 to 5 lines in a new `NITHESH_NOTES.md` (or in the commit message): what you finished, what is half done,
what is broken. Then message the owner "pushed". The owner reviews and merges your branch; do not push to `main`.

## 3. Tonight: get the demo code and check your GPU (10 minutes)

Your agent must run the same code as the demo:

```powershell
cd C:\pf
git switch main
git pull --ff-only
cd pact-compute
.\scripts\pact-agent.ps1 doctor              # must show the GTX 1650 and "CUDA available: True"
```

Your existing `pact-compute\.venv-agent` (CUDA PyTorch) is reused; nothing to reinstall. If `doctor` says CUDA is not
available, stop and tell the owner instead of installing anything.

Cooling: on 16 December your GTX 1650 reached 87 °C (THERMAL CRITICAL, slowdown in 31 of 60 samples). Before the demo,
clean the vents, raise the back of the laptop, keep it on charge, and keep jobs short (section 5).

## 4. Tonight: Tailscale (you are the admin of the team network, 10 minutes)

You created the team's tailnet when you signed in to Tailscale. In `https://login.tailscale.com/admin`:

1. **DNS** → turn on **MagicDNS**, then **HTTPS Certificates**. (This is the "account activation" that `tailscale serve`
   was waiting for.)
2. **Users** → **Invite users** → the owner's email (ask the owner privately; never put it in git or a group chat).
3. When the owner has joined: **Users** → the owner → **Edit role** → **Admin**, so the team is not locked out if you
   are away.
4. Leave **Funnel off**. Never run `tailscale funnel` (it would put the server on the public internet).
5. Check: `tailscale status` lists your PC and the owner's laptop.

The owner then publishes the demo on the tailnet only (`tailscale serve --bg 8767`) and sends you, **privately**:
the address `https://<owner-laptop>.<tailnet>.ts.net` and a single-use join token (`enroll_...`) for a node named
`nithesh-gtx1650` in pool `campus`.

## 5. Join your GPU to the demo (on the day, 10 minutes)

1. PC plugged in, Windows power mode **Best performance**, sleep **Never**, Tailscale connected, no games or other GPU
   programs.
2. Stop any other PACT agent on your PC (Ctrl+C in its window): one agent per GPU, or the server blocks the second as a
   duplicate GPU.
3. Enroll with a separate agent home, so your own local setup is kept, and leave the last command running:

   ```powershell
   cd C:\pf\pact-compute
   $env:PACT_AGENT_HOME="$HOME\.pact-agent-demo"
   .\scripts\pact-agent.ps1 enroll --server https://<owner-laptop>.<tailnet>.ts.net --token <enroll_token>
   .\scripts\pact-agent.ps1 benchmark
   .\scripts\pact-agent.ps1 run              # leave this window open during the demo
   ```

   Every new PowerShell window needs the `$env:PACT_AGENT_HOME=...` line again before `run`.
4. The owner checks **Machines → Whole fleet**: `nithesh-gtx1650` shows **ready** (14 GPUs, 2 real). You can open the
   address in your browser to watch, but changes in the console only work on the owner's laptop
   (`http://127.0.0.1:8767`); the owner drives the console, you keep the agent running.
5. The owner runs one `gemm-burn` on pool `campus` to see work placed on your GPU, and may run the two-GPU re-execution
   (L6) check: a job runs on one GPU and is re-run on the other. You only keep the agent running. If the agent window
   prints errors, screenshot it (without tokens) for the owner.
6. **Never `resnet50-train` on the GTX 1650** (the non-finite loss is not fixed); use `gemm-burn` or `embeddings`, and
   keep jobs under 15 minutes because of the temperature.
7. After the demo: Ctrl+C the agent. `.\scripts\pact-agent.ps1 reclaim on` also gives your GPU back at any time.

| Problem | Fix |
|---|---|
| The owner's `tailscale serve` asks to enable HTTPS | MagicDNS and HTTPS Certificates must both be on (section 4, step 1) |
| `enroll` cannot reach the address | `tailscale status` on both machines: same tailnet, both online? Ask the owner if the demo and `tailscale serve` are running |
| `enroll` says the token is invalid | Tokens work once. Ask the owner for a new one |
| Node stays *burn-in* | Run `benchmark`, then keep `run` going |
| "duplicate GPU" on the fleet | Another agent for the same GPU is enrolled; tell the owner which node to retire |
| A job fails on your GPU | Use `gemm-burn`, not ResNet; send the owner the job id |
| THERMAL warnings in the agent window | Stop new jobs, let it cool, tell the owner; results measured while throttling are not valid |

This route (the demo on `127.0.0.1` behind `tailscale serve`) has not been tried end to end yet. Do a dry run with the
owner the evening before, not during an evaluation.

## 6. Your work after the evaluation (your areas, most valuable first)

Work on `nithesh/batch-2-finish` (or a new branch per task) started from the updated `main`; push there and the owner
merges. Full task texts: `HANDOFF_TEAMMATE_A.md`; the task board and decisions: `HANDOFF.md` sections 4 and 6.

1. **R3 / Task 10, the real two-GPU L6 check.** Code and tests are done; it needs two NVIDIA GPUs on one server. The
   demo setup (your GTX 1650 and the owner's RTX 4050 on one server over Tailscale) is exactly that. Record the result
   in `reports/real-gpu/`.
2. **ResNet non-finite loss on the GTX 1650.** The test `tests/test_gtx_resnet.py` exists (skipped without that GPU); the
   fix does not. Find the cause with your `resnet_probe.py` (check mixed precision / cuDNN settings first), fix it,
   and make the test pass on your GPU.
3. **R2, fingerprint centroids from real telemetry.** On 17 December a real ResNet-50 training run on the RTX 4050 had
   2 of 21 intervals marked suspect by L4 ("looks like inference; declared train"), because the centroids are fitted on
   modelled telemetry. Measure the other templates on real GPUs and refit. Also explain why `gemm-burn` measured about
   0.3 TFLOPS on your GPU while the passport says 1.55.
4. **R1 open parts:** `embeddings` on the GTX 1650, reclaim and resume while a job runs, and the shared server.
5. **L6 tolerance for `embeddings` is weak** (bug 5 in `TEAMMATE_A_FINISH.md`): 64 of the 72 compared numbers are about
   1e-8, far below the absolute tolerance of 1e-4, so zeros would pass. Use a relative tolerance or drop near-zero values,
   with a test that a wrong result fails. Check `gemm-burn` for the same problem.
6. **Agent log noise on the RTX 4050:** the agent prints `telemetry error: Unknown Error` about once a second, although
   sampling, metering and verification work. Not reproduced outside the running agent. Find which NVML call raises it
   and handle it (count it instead of printing every second).
7. **G1, G2, G3:** code and automated tests are done; run the full checks on real hardware and tick them in `HANDOFF.md`.
8. **XID errors never reach the metrics** (bug 10), and the fleet map keeps a GPU's last busy values after a job ends
   (bug 11). Both show on real GPUs.

## 7. Rules that still apply

* Never use or print `.env` or the teammate's Neon database. Never commit `deploy/compose.env`, kubeconfigs, tokens,
  passwords, database files or anything under `.local/`.
* One branch per task from `main`; push to your branch; the owner merges. No force-push, no history rewriting.
* Every behaviour change gets a test; a bug fix gets a failing test first. Before each push run the suites below and
  check `git diff --stat` shows only your files.
* Real-GPU numbers are quoted only after they are reproduced; say which GPU, driver and template.

Test suites, from `pact-compute/` (Python 3.12; create `C:\Users\<you>\pact-test` first):

```powershell
# Docker Desktop puts kubectl on PATH. Without a cluster it hangs and 5 tests time out. This changes only this terminal.
$env:Path = ($env:Path -split ';' | Where-Object { $_ -notlike '*Docker\resources*' }) -join ';'
$env:PYTHONPATH='backend'; $env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PACT_DATABASE_URL='sqlite:///C:/Users/<you>/pact-test/pact_test.db'
.\.venv\Scripts\python.exe -m pytest -q --basetemp=C:/Users/<you>/pact-test/pt     # backend
cd frontend; npm.cmd run build; npm.cmd test; cd ..                                # frontend
```

A `PermissionError` printed after the pytest summary is harmless. With your GPU, `tests/test_gtx_resnet.py` and the
real-GPU tests also run; say in your notes which ones ran.

## 8. Message the owner when

* your work is pushed (section 2);
* `doctor` and Tailscale are ready (sections 3 and 4);
* your node shows ready on the demo (section 5);
* anything in section 5 goes wrong (with a screenshot, no tokens).
