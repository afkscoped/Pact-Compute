# Teammate B handoff · RTX 3060, Tailscale and GPU validation

## Mandatory three-laptop demo gate

Every subsequent handoff must carry this gate forward. Sashank, Nithesh and Sohan each run pact-demo.cmd independently. Follow [DEMO_MASTER_GUIDE.md](DEMO_MASTER_GUIDE.md). Record the revision, UTC interval, hardware, failures and redacted evidence separately per presenter. Shared access is web-only with individual accounts. Keep Nithesh's T07, T10 and T25 validation separate.

- [x] Added isolated local and replay profiles, a shared server profile, private browser join, diagnostics, profile stop and archive reset. Local API smoke on this development machine verified five sign-ins per profile, seven seeded workloads, one proposal and four archive series after restart.
- [ ] Each presenter verifies admin, producer, consumer and reviewer paths, GPU slicing and clustering, billing, verification, research replay and disconnected use.
- [ ] Rehearse host transfer with a single writer and original device identities. Validate eligible local file inference under owner limits. GTX 1650 remains monitor-only.


Sashank can now contribute physical GPU measurements with his RTX 3060. Keep [the existing Teammate B handoff](HANDOFF_TEAMMATE_B.md) for deployment and KAI work. Use [the EL upgrade plan](EL_UPGRADE_PLAN.md) for acceptance criteria and [the team handoff](TEAM_EL_HANDOFF.md) for ownership. Coordinate shared GPU runs with Nithesh and the PACT host so that everyone uses the same server and commit.

## 1. Get the code and check CUDA

From the repository root in Windows PowerShell, run the first three commands if you already have a checkout. For a new checkout, run git clone https://github.com/afkscoped/Pact-Compute.git and enter the cloned folder first. Save any existing local edits before switching branches.

~~~powershell
git switch main
git pull --ff-only
git switch -c sashank/el-gpu-telemetry
Set-Location .\pact-compute
nvidia-smi
.\scripts\pact-agent.ps1 doctor
~~~

Record the exact RTX 3060 variant, VRAM, driver, Windows version and PyTorch version. Desktop and laptop models can have different power and performance limits. If doctor cannot find PyTorch or reports CUDA unavailable, follow the CUDA environment setup in §2.2 of [the existing handoff](HANDOFF_TEAMMATE_B.md). Reuse a working .venv-agent. Check that doctor identifies the 3060 and reports CUDA available before requesting GPU jobs.

## 2. Join the team’s Tailscale network

1. Send Nithesh the email you will use with Tailscale and the Windows device name privately. Nithesh, or another tailnet admin, invites you as a **Member** and confirms your device can reach the PACT host over HTTPS. [Tailscale invitation instructions](https://tailscale.com/docs/features/sharing/how-to/invite-any-user)
2. Install [Tailscale for Windows](https://tailscale.com/download/windows), accept the invite and sign in with that same account. Check that the Windows client is connected to the project tailnet. If prompted, the admin approves your user under **Users** and your device separately under **Machines**. [User approval](https://tailscale.com/docs/features/access-control/user-approval) · [Device approval](https://tailscale.com/docs/features/access-control/device-management/device-approval)
3. Ask the PACT host for the current private HTTPS URL and a fresh one-time PACT enrollment token for your own node. The host can nominate a node ID such as sashank-rtx3060 in the shared pool. The Tailscale invite provides network access and the enrollment token registers your agent. An account for the PACT web console is separate if you need one.
4. Check the HTTPS endpoint before using the enrollment token. The PACT host runs the app behind private Tailscale Serve and keeps Funnel off.

~~~powershell
tailscale status
$PactServer = (Read-Host 'Private PACT HTTPS URL').TrimEnd('/')
Invoke-RestMethod -Uri "$PactServer/api/health" -TimeoutSec 10
~~~

If HTTPS fails, send the host the exact error and timestamp. For a pending account or device, check approval. For a name lookup failure, verify the URL and tailnet. For a timeout, ask the host to check device access, HTTPS Serve and whether the PACT app is running. A response such as 502 usually means the proxy is reachable and its upstream needs checking.

## 3. Enroll the 3060 and prove the first run

Use a dedicated agent home for the shared server. Stop any other PACT agent using the same GPU, then run this in the PowerShell window you will use for the agent. Enter the token at the masked prompt. Keep the token and agent home out of Git, logs and screenshots.

~~~powershell
$env:PACT_AGENT_HOME = Join-Path $env:USERPROFILE '.pact-agent-team-b'
$PactToken = Read-Host 'One-time PACT enrollment token' -MaskInput
try {
    .\scripts\pact-agent.ps1 enroll --server $PactServer --token $PactToken
    if ($LASTEXITCODE -ne 0) { throw 'PACT agent enrollment failed' }
} finally {
    Remove-Variable PactToken
}
.\scripts\pact-agent.ps1 benchmark
# Continue once the benchmark succeeds.
.\scripts\pact-agent.ps1 run
~~~

Use PowerShell 7 for the masked prompt. After successful enrollment, reuse the same agent home on later starts. Leave run in the foreground during a test. If the token is rejected, ask the host to check whether the node enrolled before issuing another token. If the node stays in burn-in, report the benchmark outcome and fleet status to the host.

Ask the host to confirm the node is ready in the shared fleet and run one short gemm-burn job pinned to the 3060. Record the node ID, commit, job ID, template, benchmark result, maximum temperature and receipt result. Stop the agent with Ctrl+C when the team no longer needs it. Keep the existing GTX 1650 restriction to short GEMM or embeddings.

## 4. Implement the five GPU work items

Start with telemetry. Use the first accepted 3060 job to check the capture path. Review each change with A and the host before combining physical data.

| Item | Status | Implementation and acceptance |
|---|---|---|
| Telemetry error handling | Partial | In agent/gpu.py, isolate NVML errors by field. In agent/metrics.py and agent/__main__.py, preserve valid readings from the same sample and record unavailable, transient and stale fields, sample order, job and attempt, monotonic elapsed time and counter resets. Keep valid zero readings distinct. Test partial read failures, complete sensor loss, device recovery, stale progress and export failures. Verify healthy readings still arrive, error counts match failures, and duplicate samples or stale progress cannot earn credit. |
| Thermal-aware verification | Further validation required | In agent/__main__.py, sample temperature, clocks, power and throttle reasons throughout the benchmark. In verification.py, feed valid sample coverage into passport_check. Test cool, briefly throttled, persistently throttled, missing-sensor and wrong-device cases. Preserve integrity failures, keep retests distinct from passes, and report coverage and time to resolution. Use existing traces and fixtures for hot cases. Keep the thermal stop active during short real runs. |
| ResNet NaN fix | Fallback implemented | In workloads/resnet_train.py, identify the first non-finite forward value, loss, gradient or post-update weight. Prevent a corrupt step from reporting progress or replacing the last valid checkpoint. Extend test_gtx_resnet.py with fault and resume coverage. With the host's agreement, run a short paired diagnostic on the 3060, holding seed, batch and data order fixed while varying AMP and memory layout independently. Record versions and the first failing step. A clean 3060 run is evidence for that configuration. The GTX 1650 remains excluded from ResNet runs. |
| Physical simultaneous load-mix | Needs additional hardware for the full run | In experiments.py, validate target devices and the aggregate budget before launching. Use unique physical identities, check leases and template compatibility, and reconcile holds if part of the submission fails. Test those paths offline with fixtures. Use the 3060 with another available GPU for a paired subset. A full run requires five distinct physical GPUs and a common complete verification interval after allowing for clock uncertainty. Save leases, progress, receipts and charges. Submit time alone cannot establish overlap. |
| L4 fingerprint recalibration | Pending | In verification.py, use features and fit_centroids with separately labelled complete windows. Capture honest GEMM, embeddings and idle controls with the 3060. Track rejected windows and missing sensors. Keep each job in a single split and hold out devices and sessions for evaluation. Compare the fixed and fitted classifiers on identical holdouts. Report per-class precision and recall, false flags, missed substitutions and abstentions. The existing 20 paced GTX files cover only GEMM and seven have fewer than three samples. Version the candidate and evaluate it in shadow mode before changing enforcement. |

Paths in the table are relative to pact-compute/backend/pact/platform, except tests under pact-compute/tests. After the first successful 3060 run, ask the host to coordinate an L6 replay with a second device on the shared server. Use the same workload and inputs, preserve the two signed receipts and record which GPUs ran each attempt. Read the upgrade plan for the paired and five-GPU evidence requirements.

## 5. First update to send the team

Send the current commit, exact 3060 variant and VRAM, CUDA check, tailnet and HTTPS status, fleet status, and the first job and receipt IDs. Include sanitised errors if blocked. Use a separate branch from updated main for each subsequent task and open a PR for the owner to review. Put the test command, results and evidence paths in the PR. While access is pending, start the telemetry fault tests or continue the real KAI versus embedded scheduler comparison in the existing handoff.
