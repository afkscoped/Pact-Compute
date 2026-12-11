#!/usr/bin/env bash
# Local development cluster for the PACT GPU platform, inside WSL2 (Ubuntu) or any Linux machine with Docker.
#   k3d (k3s in Docker)  +  KAI Scheduler (NVIDIA Run:ai's open-source scheduler)  +  KWOK fake nodes
#   +  run-ai fake-gpu-operator (simulated GPUs with DCGM-style metrics)  [+ kube-prometheus-stack with --monitoring]
# Everything is free and open source. Nothing here needs a real GPU; real GPUs join as PACT bridge nodes (agent).
#
# Usage:  bash deploy/k8s/dev-cluster.sh [--monitoring] [--delete]
# Needs:  docker, kubectl, helm, k3d  (install commands are printed if missing; nothing is installed system-wide by this script)
set -euo pipefail
CLUSTER=pact-dev
KAI_VERSION=${KAI_VERSION:-v0.19.2}    # tested versions (k3s v1.35, KAI v0.19.2, KWOK v0.7.0, fake-gpu-operator 0.2.1)
KWOK_VERSION=${KWOK_VERSION:-v0.7.0}
FGO_VERSION=${FGO_VERSION:-0.2.1}
cd "$(dirname "$0")"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing $1. $2"; exit 1; }; }
need docker "Install Docker Engine in WSL or enable Docker Desktop's WSL integration."
need kubectl "curl -LO https://dl.k8s.io/release/\$(curl -Ls https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl && install -m 0755 kubectl ~/.local/bin/"
need helm "curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | HELM_INSTALL_DIR=~/.local/bin USE_SUDO=false bash"
need k3d "curl -s https://raw.githubusercontent.com/k3d-io/k3d/main/install.sh | K3D_INSTALL_DIR=~/.local/bin USE_SUDO=false bash"

if [[ "${1:-}" == "--delete" ]]; then k3d cluster delete "$CLUSTER"; exit 0; fi

if ! k3d cluster list | grep -q "^$CLUSTER "; then
  # Traefik is not needed; the API server port is published on localhost:6550.
  k3d cluster create "$CLUSTER" --servers 1 --agents 1 --api-port 127.0.0.1:6550 --k3s-arg "--disable=traefik@server:0" --wait
fi
kubectl config use-context "k3d-$CLUSTER"

echo "== KAI Scheduler"
helm upgrade -i kai-scheduler oci://ghcr.io/kai-scheduler/kai-scheduler/kai-scheduler -n kai-scheduler --create-namespace \
  --version "$KAI_VERSION" --set "global.gpuSharingMode=NonMemoryEnforced" \
  --set-string "admission.gpuFractionRuntimeClassName=" --wait   # no nvidia RuntimeClass on simulated GPUs

echo "== KWOK (fake nodes)"
kubectl apply -f "https://github.com/kubernetes-sigs/kwok/releases/download/${KWOK_VERSION}/kwok.yaml"
kubectl apply -f "https://github.com/kubernetes-sigs/kwok/releases/download/${KWOK_VERSION}/stage-fast.yaml"
# The platform ends simulated jobs at their modelled duration; KWOK must not complete Job pods instantly.
kubectl delete stage pod-complete --ignore-not-found

echo "== fake-gpu-operator (simulated GPUs on KWOK nodes)"
VALUES=${GPU_VALUES:-$(mktemp)}   # GPU_VALUES=gpu.yaml (from `pact k8s gpu-values`) to use your platform's node shapes
if [[ -z "${GPU_VALUES:-}" ]]; then
cat > "$VALUES" <<'YAML'
environment:
  resourceReservationNamespace: kai-resource-reservation   # KAI's namespace, or fractional pods never bind
topology:
  nodePoolLabelKey: run.ai/simulated-gpu-node-pool
  migStrategy: none
  nodePools:   # one pool per node shape (GPU model x count), as labelled by the platform
    pact-a100-80-pcie-x8: {gpuProduct: NVIDIA-A100-80GB-PCIe, gpuCount: 8, gpuMemory: 81920}
    pact-h100-sxm-x4: {gpuProduct: NVIDIA-H100-80GB-SXM, gpuCount: 4, gpuMemory: 81920}
devicePlugin: {enabled: false}
runtimeClass: {enabled: false}
migFaker: {enabled: false}
kwokGpuDevicePlugin: {enabled: true}
YAML
fi
helm upgrade -i gpu-operator oci://ghcr.io/run-ai/fake-gpu-operator/fake-gpu-operator -n gpu-operator --create-namespace \
  --version "$FGO_VERSION" -f "$VALUES" --wait
[[ -z "${GPU_VALUES:-}" ]] && rm -f "$VALUES"

if [[ "${1:-}" == "--monitoring" ]]; then
  echo "== kube-prometheus-stack (Prometheus + Grafana)"
  helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null
  helm upgrade -i monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace \
    --set alertmanager.enabled=false --wait   # Grafana admin password: secret monitoring-grafana
fi

echo "== PACT RBAC for the platform controller"
kubectl apply -f platform-rbac.yaml

cat <<EOF

Cluster ready (context k3d-$CLUSTER). Next:
  1. In the PACT console or CLI create simulated nodes in a pool, e.g.
       pact nodes simulate dgx-a --pool twin --gpu-model a100-80-pcie --count 8
  2. Tell the platform which pools KAI schedules (all other pools keep the embedded scheduler):
       pact settings set cluster 'kubernetes_pools=["twin"]' kube_context=k3d-$CLUSTER
  3. The controller now syncs queues/namespaces/KWOK nodes and submits workloads in that pool as Jobs to KAI.
     Inspect with:  kubectl get queues; kubectl get pods -A -l pact.io/workload; kubectl describe pod ... (KAI events)
  4. Render everything the platform would apply:  GET /api/v2/k8s/manifests  (status: GET /api/v2/k8s/status)
EOF
