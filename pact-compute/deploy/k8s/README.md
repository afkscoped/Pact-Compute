# Kubernetes backend: k3s + KAI Scheduler + KWOK (all free, open source)

PACT keeps identity, grants, credits, verification and the audit chain. For the pools you choose, it hands placement
to the **KAI Scheduler**, NVIDIA Run:ai's open-source scheduler. KAI handles quota borrowing, reclaim, gang
scheduling and GPU fractions. All other pools (teammates' bridge nodes, simulated capacity) keep the embedded scheduler,
which implements the same queue semantics. That makes the platform **hybrid**. You can start with no cluster at all
and move pools to Kubernetes one at a time.

| Piece | Role |
| --- | --- |
| [k3s](https://k3s.io) via [k3d](https://k3d.io) | Lightweight Kubernetes in Docker (WSL2 or Linux) |
| [KAI Scheduler](https://github.com/kai-scheduler/KAI-Scheduler) | Queues (`scheduling.run.ai/v2`), PodGroups (`v2alpha2`), `gpu-fraction`, reclaim, gangs |
| [KWOK](https://kwok.sigs.k8s.io) | Fake nodes, so a laptop can model a 64-GPU cluster |
| [fake-gpu-operator](https://github.com/run-ai/fake-gpu-operator) | Advertises simulated GPUs on KWOK nodes with DCGM-style metrics |
| kube-prometheus-stack (optional) | Prometheus and Grafana for the cluster; scrape job and GPU dashboard for the PACT API in `deploy/monitoring/` |

## 1. Start a development cluster

### Windows with Docker Desktop only (tested 11 December 2026)

Needs only Docker Desktop running. `kubectl` ships with it; k3s and helm run as containers, so nothing is installed.
First run pulls about 1 GB of images and takes about 2 minutes.

```powershell
cd pact-compute
.\deploy\k8s\dev-cluster.ps1                  # container pact-k3s + KAI v0.19.2 + KWOK v0.7.0 + fake-gpu-operator 0.2.1 + RBAC
.\deploy\k8s\dev-cluster.ps1 -Monitoring      # the same plus Prometheus/Grafana
.\deploy\k8s\dev-cluster.ps1 -Delete          # remove the container, its volume and the kubeconfig
$env:KUBECONFIG = "$HOME\.pact\pact-dev.kubeconfig"   # context pact-dev; ~/.kube/config is not touched
```

Docker Desktop's own Kubernetes does not need to be enabled. The script leaves other containers alone.

### WSL2 Ubuntu or Linux

Needs Docker (Docker Engine in WSL, or Docker Desktop with WSL integration), `kubectl`, `helm` and `k3d`. The script
checks for them and prints user-level install commands (into `~/.local/bin`). It installs nothing system-wide.

```bash
cd pact-compute
bash deploy/k8s/dev-cluster.sh                # k3d cluster pact-dev + KAI + KWOK + fake GPUs + PACT RBAC
bash deploy/k8s/dev-cluster.sh --monitoring   # the same plus Prometheus/Grafana
bash deploy/k8s/dev-cluster.sh --delete       # remove the cluster
```

The cluster publishes its API on `127.0.0.1:6550`; the kube context is `k3d-pact-dev` (bash) or `pact-dev`
(PowerShell). Settings that a live cluster showed to be necessary, all set by both scripts:

* KAI with `gpuSharingMode=NonMemoryEnforced` and an empty `admission.gpuFractionRuntimeClassName`. Simulated GPUs
  have no nvidia RuntimeClass, and without the empty value fractional pods are rejected.
* fake-gpu-operator with `environment.resourceReservationNamespace: kai-resource-reservation`. Without it, KAI's GPU
  reservation pods never get a fake GPU, and fractional pods stay in `BindingError`.
* fake-gpu-operator node pools are per node shape (GPU model × count, e.g. `pact-h100-sxm-x4`), because the operator
  gives every node of a pool the same GPUs. Pods select the platform pool through `pact.io/pool`. After adding a
  simulated node of a new shape, refresh the operator with
  `.\scripts\pact.ps1 k8s gpu-values > gpu.yaml; .\deploy\k8s\dev-cluster.ps1 -GpuValues gpu.yaml`
  (bash: `GPU_VALUES=gpu.yaml bash deploy/k8s/dev-cluster.sh`).
* KWOK's `pod-complete` stage is deleted: the platform ends a simulated job when its modelled work is done (then
  deletes the Job), so jobs do not "succeed" the moment they are placed.
`platform-rbac.yaml` creates the namespace `pact-system` and a least-privilege ClusterRole for the controller
(Namespaces, ResourceQuotas, NetworkPolicies, KAI Queues and PodGroups, Jobs, Pods read and delete, KWOK Nodes).

## 2. Point the platform at it

The PACT server shells out to `kubectl` (so it honours kubeconfig and contexts) on the machine where the API runs.
Run the API inside the same WSL distribution, or make sure Windows `kubectl` has the `k3d-pact-dev` context.

```bash
./scripts/pact.sh login --server http://127.0.0.1:8765 -u admin --admin
./scripts/pact.sh nodes simulate dgx-a --pool twin --gpu-model a100-80-pcie --count 8
./scripts/pact.sh settings set cluster 'kubernetes_pools=["twin"]' kube_context=k3d-pact-dev
```

Or set `backend=kubernetes` in the `cluster` settings group to send every pool to the cluster. Check what the
controller sees with `GET /api/v2/k8s/status` (kubectl found, server version, last sync, errors).

Or use the console: **Control room → Cluster builder** (`#/control/builder`, administrators and operators) puts nodes in
a pool, sets how GPUs are shared and the project quotas, shows the YAML first, and can hand the pool to Kubernetes.

Before each cycle the controller asks the cluster which nodes, namespaces and queues it has (one `kubectl get`, outside
the database transaction). What is missing is created again, so a failed apply or a recreated cluster repairs itself.
If the cluster does not answer, nothing is assumed or applied and the check is repeated after 5 to 60 seconds; pools
that do not use Kubernetes keep scheduling. Objects that PACT did not create (another field manager than
`pact-platform`) are never changed: a name clash is reported in `pact k8s` and on the page.

A node that is drained, in maintenance or retired is cordoned on the cluster, so KAI places nothing new there. A retired node stays
listed (`SchedulingDisabled`); PACT has no permission to delete nodes. PACT also undoes a manual `kubectl cordon` of its own nodes.

**Do not cancel a job that is still waiting in KAI:** PACT shows it as cancelled, but its Job stays on the cluster and KAI can still start it.

**Known limit:** jobs that were on a cluster that is recreated are *not* submitted again. PACT keeps showing them as
they were, and simulated ones that were running keep being charged until they finish. Cancel and resubmit them.

Each controller cycle then:

1. syncs a Namespace, NetworkPolicy and ResourceQuota per project, and the KAI Queue tree:
   department → project, plus one queue per active grant;
2. creates KWOK nodes for the platform's simulated nodes in Kubernetes pools;
3. submits pending workloads as Jobs, one per attempt. Gangs carry `kai.scheduler/batch-min-member`, so KAI's
   pod-grouper creates exactly one PodGroup (a hand-made PodGroup gets duplicated and ignored);
4. reads pods back. KAI's pending reason becomes the workload's "why waiting". Running pods give placement, and
   metering starts. Kubernetes reports only the node, so the platform numbers the GPUs: fractional pods that KAI
   packed together (same `runai-gpu-group`) share one GPU, and other pods take distinct GPUs. A pod evicted by reclaim is recreated by the Job, because `podFailurePolicy` ignores
   `DisruptionTarget`;
5. deletes Jobs of workloads being cancelled, expired or stopped for budget.

On KWOK nodes, pods never really run. PACT synthesises their telemetry and progress and labels them simulated,
exactly as for embedded simulated nodes.

`.\scripts\pact.ps1 k8s` shows the mode (embedded, hybrid or kubernetes), the cluster version, the pod count and the
last error. `pact k8s manifests` prints everything the platform applies.

**Verified on a live cluster (11 December 2026, k3s v1.35.11, KAI v0.19.2, KWOK v0.7.0, fake-gpu-operator 0.2.1):**

* The KAI queue tree was created with quotas, limits and weights.
* Whole, fractional (0.5 + 0.25 packed on one GPU) and gang jobs (2 and 4 pods) were scheduled, with one PodGroup each.
* KAI reclaimed GPUs from a project running over its quota when another project submitted in-quota work. The
  evicted job went back to waiting.
* Simulated jobs progressed at their modelled rate.

## 3. See what it does

```bash
kubectl get queues                                    # KAI queue tree with quotas, limits and weights
kubectl get pods -A -l pact.io/workload               # platform workloads
kubectl describe pod -n pact-<project> <pod>          # KAI scheduling events (reclaim, gang waiting, ...)
curl -s -b <session> http://127.0.0.1:8765/api/v2/k8s/manifests   # everything the platform would apply, as YAML
```

## Replay a real trace through KAI (S1)

```powershell
$env:PATH += ";C:\Program Files\Docker\Docker\resources\bin"     # if kubectl is not on PATH yet
.\.venv\Scripts\python.exe scripts\replay_openb_k8s.py --nodes 20 --projects 8 --speed 4      # about 20 minutes
.\.venv\Scripts\python.exe scripts\replay_openb_k8s.py --clean                                 # after an interrupted run
```

It samples the Alibaba openb trace, starts its own API with a throwaway database, and lets the real KAI scheduler place the jobs on simulated
nodes. Everything it creates is named `s1-replay` and removed at the end. It only accepts the context `pact-dev` on 127.0.0.1:6550. 100 nodes
(`--projects 16 --speed 1 --max-minutes 90`) need about 3 GB of free memory on top of the running cluster. Results, limits and credits:
`reports/s1/README.md`.

## 4. Optional admission webhook

The webhook keeps the cluster honest about what PACT decided. In `pact-*` namespaces it rejects:

* pods the platform did not create;
* pods of an attempt that is no longer current (stale fence);
* pods that name a queue other than the workload's active queue;
* pods of projects with no credits left.

At binding time it also checks the active placement rules, such as temperature or GPU-trust limits written in plain
English. The API server cannot send PACT's bearer tokens, so the webhook URL carries a secret path segment:

1. Set `PACT_K8S_WEBHOOK_KEY` (at least 24 random characters) in the API's environment. Without it, the endpoint
   returns 404.
2. Apply the `ValidatingWebhookConfiguration` from `GET /api/v2/k8s/manifests`, with your CA bundle and the key filled in.
   The API must be reachable from the cluster over HTTPS.

## 5. Real GPUs in the cluster

Real GPUs normally join as **bridge nodes** with the agent (`deploy/agent/README.md`), which works on Windows and WSL.
A teammate on native Linux can instead join as a k3s agent over Tailscale with the NVIDIA GPU Operator. Their pods
then run the workload image:

```bash
docker build -f deploy/k8s/Dockerfile.workloads -t pact-workloads:latest .   # from pact-compute/
k3d image import pact-workloads:latest -c pact-dev                            # for a local k3d cluster
```

The image (`pytorch/pytorch:2.7.1-cuda12.8-cudnn9-runtime`, several GB) contains only the workloads package and
runs as a non-root user. Set `cluster.image` if you push it to a registry under another name.

## Run the platform itself in the cluster

The Helm chart (`deploy/helm/pact`, guide `deploy/HELM.md`, both at the repository root) installs PACT in the cluster. Its
permissions are a copy of `platform-rbac.yaml`; change both together (`tests/test_helm_chart.py` compares them).

## Tests

`tests/test_platform_k8s.py` runs the whole reconcile loop against an in-memory double of the cluster (FakeKube):
the KAI manifests, queue sync, the Job lifecycle, KAI pending reasons, eviction and the webhook. To check a live
cluster, follow sections 1 to 3 and submit a workload in the `twin` pool. It should appear in `kubectl get pods` and
in the console with `KAI` as its backend.
