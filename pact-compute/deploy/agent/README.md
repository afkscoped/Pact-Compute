# Join your GPU to the PACT platform (teammate guide)

Your machine becomes a **bridge node**: a small agent on your PC connects out to the PACT server over HTTPS, reports
your GPU's health once a second, runs the workloads the scheduler places on it, signs progress receipts with a key
that never leaves your machine, and answers timed GPU challenges that prove the work is real. You keep control:
`reclaim on` takes your GPU back at any time (running work checkpoints and moves elsewhere), and you earn credits
for every verified 10 seconds of work it runs.

Nothing here needs admin rights on your PC beyond installing the NVIDIA driver, and nothing is installed system-wide.
Windows (native) and WSL2 both work. Native Linux works the same way as WSL.

## 1. Check the driver

Open PowerShell and run `nvidia-smi`. It must list your GPU and a driver version. On WSL2 install **only the Windows
NVIDIA driver**: never install a Linux NVIDIA driver inside WSL. `nvidia-smi` inside WSL then works by itself.

PyTorch's CUDA 12.8 wheels (below) want a recent driver (570 or newer is the safe choice; RTX 50-series GPUs need
them). With an older driver either update it or use the `cu126` index URL instead of `cu128`.

## 2. Get the code and a Python environment

Use Python 3.11 or 3.12, and clone to a **short path** (deep Windows paths make pip silently drop files).

### Windows (PowerShell)

```powershell
git clone <repository-url> C:\pf
cd C:\pf\pact-compute
py -3.12 -m venv .venv-agent
.\.venv-agent\Scripts\python.exe -m pip install --upgrade pip
.\.venv-agent\Scripts\python.exe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
.\.venv-agent\Scripts\python.exe -m pip install -r deploy\agent\requirements-agent.txt
```

### WSL2 (Ubuntu)

```bash
sudo apt-get update && sudo apt-get install -y python3-venv git   # only if missing
git clone <repository-url> ~/pf && cd ~/pf/pact-compute
python3 -m venv .venv-agent
.venv-agent/bin/pip install --upgrade pip
.venv-agent/bin/pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
.venv-agent/bin/pip install -r deploy/agent/requirements-agent.txt
```

The PyTorch download is about 3 GB. `doctor` and `enroll` need only `numpy`, `cryptography`, `nvidia-ml-py` and
`psutil`; `benchmark` and `run` need CUDA PyTorch (`run` refuses to start without it).

## 3. Doctor

```powershell
.\scripts\pact-agent.ps1 doctor        # Windows
```
```bash
./scripts/pact-agent.sh doctor         # WSL / Linux
```

It prints your GPUs, the driver and CUDA versions, whether PyTorch sees CUDA, and whether it can reach the server.
Fix anything it flags before enrolling.

## 4. Reach the server

The agent only makes **outbound** HTTPS requests, so it works behind home and college NAT with no port forwarding.

* **Hosted server with a public HTTPS name:** use that URL.
* **Server on a teammate's PC or a private VM:** join the team's free [Tailscale](https://tailscale.com) network on
  both machines and use the server's tailnet name, e.g. `https://pact-server.tailnet-name.ts.net` (Tailscale Serve
  gives it HTTPS) or `http://100.x.y.z:8765` inside the tailnet.
* **Everything on one PC (development):** `http://127.0.0.1:8765`.

## 5. Enroll (once)

An administrator creates a one-time token in the console (**GPU fleet → Enroll a real GPU**) or with
`pact nodes enroll <node-name> --name "Asha's laptop" --pool campus --owner asha`, and sends it to you privately.
The token works once and expires; do not post it in a group chat.

```powershell
.\scripts\pact-agent.ps1 enroll --server https://<server> --token enroll_...
```

This creates `~/.pact-agent/` with your node's Ed25519 key (it never leaves your PC) and its node token.

## 6. Benchmark and run

```powershell
.\scripts\pact-agent.ps1 benchmark     # measures FP32 TFLOPS and memory bandwidth: the GPU's "passport"
.\scripts\pact-agent.ps1 run           # leave this running; Ctrl+C stops it (work checkpoints first)
```

A new node starts in **burn-in**. Once the passport is measured it turns **Ready** and appears in the console with
a measured performance factor instead of an estimated one.

To keep it running in the background on Windows, start it in a separate PowerShell window, or create a Task Scheduler
task that runs `scripts\pact-agent.ps1 run` at log-on. In WSL use `tmux` or `nohup ./scripts/pact-agent.sh run &`.

## 7. Take your GPU back

```powershell
.\scripts\pact-agent.ps1 reclaim on    # gaming, your own training, a deadline: running work checkpoints and moves
.\scripts\pact-agent.ps1 reclaim off   # share again
.\scripts\pact-agent.ps1 status
```

## What the agent does and does not do

* Runs only the workload templates shipped in your own checkout (`backend/pact/platform/workloads/`), each in its own
  process and work directory under `~/.pact-agent/work/`. A request for any other program is refused and reported
  as failed, and checkpoints are resumed only from inside that work directory.
* The interactive workspace template starts JupyterLab bound to `127.0.0.1` on your machine, so only you (or someone
  you give an SSH tunnel) can open it.
* Sends telemetry (utilisation, power, temperature, clocks, memory, energy counter), workload progress and logs.
  Workloads read only their work directory and, if you set it, `PACT_DATA_DIR`.
* Datasets: workloads use CIFAR-100 or Imagenette when you point `PACT_DATA_DIR` at a folder that has them, otherwise
  labelled synthetic data. Nothing is downloaded automatically.

## Verification and health on real GPUs (batch 2)

`run` needs CUDA PyTorch: it warms CUDA up with a small local challenge before it accepts work (the first CUDA call
takes seconds, which would miss a timed challenge) and refuses to start if CUDA is not available. `doctor` and
`enroll` work without it.

### GPU process evidence (G1)

The agent reports process IDs, nullable memory/utilisation measurements, and whether each
process belongs to a workload or its children. It never sends process names. Ownership uses
process creation time as well as the PID, and includes the execution fence to distinguish retries.
Windows WDDM commonly returns no per-process memory; this remains unknown, not zero.

The workload Verification panel shows `ok`, `absent`, `shared`, or `unknown`. Absence with
sufficient supported observations makes the interval suspect. Short runs, unsupported calls,
sampling gaps and inaccessible process ancestry remain unknown. Shared device telemetry is
not exact per-process power or energy; physics attribution is suppressed only on the shared
GPU. Signed receipts and timed challenges still apply. Individual process observations are
retained inside the existing telemetry JSON so attribution remains inspectable after restart.

### Health checks (G2)

The agent reports four Nagios-style checks per GPU (`gpu<i>_thermal`, `gpu<i>_pcie`, `gpu<i>_ecc`, `gpu<i>_xid`) every
minute, judged over the last 60 samples. Thermal: WARNING if a thermal or hardware slowdown was active, CRITICAL if
in more than half the samples. PCIe width is judged only while the GPU is over 50 % busy (GPUs narrow the link at
idle). ECC and XID report UNKNOWN when the GPU, OS or driver does not support them (consumer GPUs have no ECC;
Windows has no XID events), never CRITICAL.

### What a fraction means on each OS (G3)

A `fraction-0.5` job gets `PACT_MEMORY_FRACTION=0.5`: PyTorch's allocator in the job is capped at half the memory,
and allocating more fails inside the job with a clear error. Compute is time-sliced, not divided. The node shows this
as *Fractions: memory-limit + time-slicing*. CUDA MPS compute limits are possible only on native Linux and are not
switched on yet. A GEMM job can set `try_alloc_gb` to check its memory share.

### L6 spot re-execution (R3)

gemm-burn and embeddings emit a seeded result summary inside the signed receipt chain. A sample of finished jobs
(more often for new or low-trust GPUs) is re-run with the same parameters on a different node; the platform pays
for that run, never the researcher. Equal results within a relative tolerance of 1e-3 raise the producer's trust. A
mismatch opens an L6 dispute for the credits already charged and, when a third suitable node exists, runs a
tie-break: the majority decides whose trust drops. With no third node nobody is blamed. An admin resolves the
dispute: *charge* keeps the payment, *waive* refunds the researcher and reverses the payouts. A re-run that finds
no other node within 24 hours is recorded as skipped. Training and interactive jobs are not re-executed (their
results are not reproducible).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `No NVIDIA GPU found` | `nvidia-smi` must work first. On WSL, update the Windows driver; do not install a Linux driver. |
| `CUDA available: False` | You installed the CPU wheel. Reinstall torch with the `--index-url` above. |
| `Cannot reach server` | Check the URL in a browser, then Tailscale status. Corporate/college proxies may block it. |
| Node stays in burn-in | Run `benchmark`, then keep `run` going; the server marks it Ready after the passport. |
| Work is `suspect` or `disputed` | Open the workload in the console: the Verification panel says which check failed. Thermal throttling and other heavy GPU use during a job are the usual causes. |
| Laptop sleeps | Set "When plugged in, put my device to sleep" to Never while sharing. |
