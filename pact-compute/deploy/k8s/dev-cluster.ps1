# Local Kubernetes for the PACT GPU platform on Windows, using only Docker Desktop (no k3d, helm or WSL distro needed).
#   k3s (in a Docker container) + KAI Scheduler + KWOK fake nodes + run-ai fake-gpu-operator [+ Prometheus/Grafana]
#
#   .\deploy\k8s\dev-cluster.ps1                       create or update the cluster (about 1 GB of images the first time)
#   .\deploy\k8s\dev-cluster.ps1 -GpuValues values.yaml refresh fake-GPU shapes (from `pact k8s gpu-values`)
#   .\deploy\k8s\dev-cluster.ps1 -Monitoring           also install kube-prometheus-stack
#   .\deploy\k8s\dev-cluster.ps1 -Delete               remove the cluster, its data volume and kubeconfig
#
# kubectl ships with Docker Desktop; helm runs as the alpine/helm container. The cluster API listens on 127.0.0.1:6550
# only. The kubeconfig (an admin client certificate for this local cluster) is written to ~\.pact\pact-dev.kubeconfig;
# ~\.kube\config is not touched. Tested: k3s v1.35.11, KAI v0.19.2, KWOK v0.7.0, fake-gpu-operator 0.2.1.
param(
    [switch]$Delete,
    [switch]$Monitoring,
    [string]$GpuValues,
    [string]$K3sImage = 'rancher/k3s:v1.35.11-k3s1',
    [string]$KaiVersion = 'v0.19.2',
    [string]$KwokVersion = 'v0.7.0',
    [string]$FakeGpuVersion = '0.2.1',
    [string]$HelmImage = 'alpine/helm:3.19.0'
)
$ErrorActionPreference = 'Stop'
$name = 'pact-k3s'
$configDir = Join-Path $HOME '.pact'
$kubeconfig = Join-Path $configDir 'pact-dev.kubeconfig'
$internal = Join-Path $configDir 'pact-dev.internal.kubeconfig'
$rbac = Join-Path $PSScriptRoot 'platform-rbac.yaml'

function Invoke-Native([string]$exe, [string[]]$arguments) {
    # helm and docker report progress on stderr; judge success by the exit code only
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { & $exe @arguments 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -ne 0) { throw "$exe $($arguments[0..1] -join ' ') ... failed with exit code $LASTEXITCODE" }
}
# Probe a native command: output on success, $null on failure. Windows PowerShell 5.1 turns native stderr into a
# terminating error under ErrorActionPreference=Stop, so probes run with Continue and stderr discarded.
function Invoke-Quiet([string]$exe, [string[]]$arguments) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & $exe @arguments 2>$null
        if ($LASTEXITCODE -eq 0) { return ($out | Out-String) } else { return $null }
    } finally { $ErrorActionPreference = $previous }
}
function Invoke-Helm([string[]]$arguments) {
    Invoke-Native 'docker' (@('run', '--rm', '--network', "container:$name", '-v', "${configDir}:/k", '-v', 'pact-helm-cache:/root/.cache/helm',
                              '-e', 'KUBECONFIG=/k/pact-dev.internal.kubeconfig', $HelmImage) + $arguments)
}

if ($null -eq (Invoke-Quiet 'docker' @('info', '--format', '{{.ServerVersion}}'))) { throw 'Docker is not running. Start Docker Desktop and try again.' }
if (-not (Get-Command kubectl -ErrorAction SilentlyContinue)) { throw 'kubectl not found. It ships with Docker Desktop (resources\bin); add that folder to PATH.' }

if ($Delete) {
    $null = Invoke-Quiet 'docker' @('rm', '-f', $name)
    $null = Invoke-Quiet 'docker' @('volume', 'rm', 'pact-k3s-data')
    Remove-Item -LiteralPath $kubeconfig, $internal -Force -ErrorAction SilentlyContinue
    Write-Host 'Cluster removed.'
    exit 0
}

$null = New-Item -ItemType Directory -Force -Path $configDir
$exists = "$(Invoke-Quiet 'docker' @('ps', '-a', '--filter', "name=^$name$", '--format', '{{.Names}}'))".Trim() -eq $name
if (-not $exists) {
    Write-Host "== k3s ($K3sImage) on 127.0.0.1:6550"
    Invoke-Native 'docker' @('run', '-d', '--name', $name, '--hostname', $name, '--privileged', '--restart', 'unless-stopped',
                             '--tmpfs', '/run', '--tmpfs', '/var/run', '-p', '127.0.0.1:6550:6443', '-v', 'pact-k3s-data:/var/lib/rancher/k3s',
                             $K3sImage, 'server', '--disable=traefik', '--tls-san=127.0.0.1', '--write-kubeconfig-mode=644')
} else {
    $null = Invoke-Quiet 'docker' @('start', $name)
}
for ($i = 0; $i -lt 60; $i++) {
    if ($null -ne (Invoke-Quiet 'docker' @('exec', $name, 'test', '-s', '/etc/rancher/k3s/k3s.yaml'))) { break }
    Start-Sleep -Seconds 2
}
Invoke-Native 'docker' @('cp', "${name}:/etc/rancher/k3s/k3s.yaml", $internal)
$text = (Get-Content -LiteralPath $internal -Raw) -replace 'https://127\.0\.0\.1:6443', 'https://127.0.0.1:6550' -replace ': default(\r?\n)', ': pact-dev$1'
[IO.File]::WriteAllText($kubeconfig, $text)
$env:KUBECONFIG = $kubeconfig
for ($i = 0; $i -lt 60; $i++) {
    if ("$(Invoke-Quiet 'kubectl' @('get', 'nodes', '--no-headers'))" -match ' Ready ') { break }
    Start-Sleep -Seconds 2
}

Write-Host "== KAI Scheduler $KaiVersion"
# Empty runtime class: simulated GPUs have no nvidia RuntimeClass, and fractional pods would be rejected without it.
Invoke-Helm @('upgrade', '-i', 'kai-scheduler', 'oci://ghcr.io/kai-scheduler/kai-scheduler/kai-scheduler', '-n', 'kai-scheduler', '--create-namespace',
              '--version', $KaiVersion, '--set', 'global.gpuSharingMode=NonMemoryEnforced', '--set-string', 'admission.gpuFractionRuntimeClassName=',
              '--wait', '--timeout', '10m')

Write-Host "== KWOK $KwokVersion (fake nodes)"
Invoke-Native 'kubectl' @('apply', '-f', "https://github.com/kubernetes-sigs/kwok/releases/download/$KwokVersion/kwok.yaml")
Invoke-Native 'kubectl' @('apply', '-f', "https://github.com/kubernetes-sigs/kwok/releases/download/$KwokVersion/stage-fast.yaml")
# The platform decides when a simulated job is done (its modelled duration); KWOK must not complete Job pods instantly.
$null = Invoke-Quiet 'kubectl' @('delete', 'stage', 'pod-complete', '--ignore-not-found')

Write-Host "== fake-gpu-operator $FakeGpuVersion (simulated GPUs on KWOK nodes)"
$valuesName = 'fake-gpu-values.yaml'
if ($GpuValues) {
    Copy-Item -LiteralPath $GpuValues -Destination (Join-Path $configDir $valuesName) -Force
} else {
    # One operator pool per node shape (GPU model x count); `pact k8s gpu-values` prints the shapes of your platform.
    [IO.File]::WriteAllText((Join-Path $configDir $valuesName), @'
environment:
  resourceReservationNamespace: kai-resource-reservation
topology:
  nodePoolLabelKey: run.ai/simulated-gpu-node-pool
  migStrategy: none
  nodePools:
    pact-a100-80-pcie-x8: {gpuProduct: NVIDIA-A100-80GB-PCIe, gpuCount: 8, gpuMemory: 81920}
    pact-h100-sxm-x4: {gpuProduct: NVIDIA-H100-80GB-SXM, gpuCount: 4, gpuMemory: 81920}
devicePlugin: {enabled: false}
runtimeClass: {enabled: false}
migFaker: {enabled: false}
kwokGpuDevicePlugin: {enabled: true}
'@)
}
Invoke-Helm @('upgrade', '-i', 'gpu-operator', 'oci://ghcr.io/run-ai/fake-gpu-operator/fake-gpu-operator', '-n', 'gpu-operator', '--create-namespace',
              '--version', $FakeGpuVersion, '-f', "/k/$valuesName", '--wait', '--timeout', '10m')

if ($Monitoring) {
    Write-Host '== kube-prometheus-stack (Prometheus + Grafana)'
    Invoke-Helm @('upgrade', '-i', 'monitoring', 'kube-prometheus-stack', '--repo', 'https://prometheus-community.github.io/helm-charts',
                  '-n', 'monitoring', '--create-namespace', '--set', 'alertmanager.enabled=false', '--wait', '--timeout', '15m')
    Write-Host '   Grafana: kubectl -n monitoring port-forward svc/monitoring-grafana 3000:80 (user admin; password in secret monitoring-grafana)'
}

Write-Host '== PACT controller RBAC'
Invoke-Native 'kubectl' @('apply', '-f', $rbac)

Write-Host @"

Cluster ready. Context pact-dev, kubeconfig $kubeconfig
Next (PowerShell, from pact-compute):
  1. Start the API with this kubeconfig:   `$env:KUBECONFIG = '$kubeconfig'   (then start uvicorn as usual)
  2. .\scripts\pact.ps1 nodes simulate dgx-a --pool twin --gpu-model a100-80-pcie --count 8
  3. .\scripts\pact.ps1 settings set cluster 'kubernetes_pools=[\"twin\"]' kube_context=pact-dev
  4. Submit work in pool twin; watch:  kubectl get queues; kubectl get pods -A -l pact.io/workload
  5. New node shapes later:  .\scripts\pact.ps1 k8s gpu-values > gpu.yaml; .\deploy\k8s\dev-cluster.ps1 -GpuValues gpu.yaml
"@
