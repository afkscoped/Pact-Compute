# Run PACT-Compute on Kubernetes with Helm

The chart `deploy/helm/pact` installs PACT as one pod (API, console, controller and research worker) next to a
PostgreSQL that **you** provide. Tested on 16 December 2026 on the local dev cluster (k3s v1.35.11, KAI v0.19.2) with
**simulated** GPUs only; not tested on a hosted cluster or with real GPUs. For one machine, Docker Compose
([COMPOSE.md](COMPOSE.md)) is simpler.

## Why one pod (OWNER: please review)

The plan (`HANDOFF_TEAMMATE_B.md` §7) asked for separate API and controller Deployments with several API replicas. The
chart deliberately uses **one pod with one replica**, because parts of PACT live in the memory or on the disk of one process:

| What | Where | With separate pods |
|---|---|---|
| Live GPU telemetry | `inventory.HUB` | Agents report to the API, but the controller judges each 10 seconds of GPU time **once** and charges only `verified` time (`metering.meter`). It would depend on summaries the API may not have written yet, so real GPU time could stay unverified. Charts of simulated GPUs, whose data is never stored, would be empty |
| Controller and Kubernetes status | `controller.STATUS`, `k8s/backend.py` | The API would report that nothing runs |
| Digital-twin runs, log tails | `twin/service.py`, `logs.py` | Visible only on the replica that has them |
| Stored files, logs, datasets | `/data` | Need a volume that several pods can write, or S3 for all of them |

This follows from the code; a split installation was not tried. **Before the chart can be split:**

1. Keep telemetry where every process can read it (the database or Redis), and judge an interval only when its telemetry
   has arrived or a deadline has passed. This touches metering, so the owner has to decide it.
2. Store controller, Kubernetes and twin status in the database.
3. Put artifacts, logs and twin results in shared storage.
4. Only then: an API Deployment with `PACT_CONTROLLER=0` and a controller Deployment with exactly one replica.

Until then do not scale the Deployment; the chart refuses `replicaCount`. The price is a short outage at every upgrade.

## What you need

- A PostgreSQL 16 database that already exists. With `database.tls: true` (the default) its certificate must be valid.
- The image with `kubectl`, built from the repository root: `docker build --target cluster -t pact-compute:<tag> .`
  (Compose uses the same Dockerfile without `--target`, and without kubectl.)
- A Secret in the release's namespace. The chart never contains or creates one, and stops with a message if the Secret or a key is missing.

| Key | |
|---|---|
| `PACT_DATABASE_URL` | `postgresql+pg8000://<user>:<password>@<host>:5432/<database>` |
| `PACT_ADMIN_PASSWORD` | Password of `admin`, read when the database is first used |
| `PACT_SIGNING_SECRET` | Long random value |
| `PACT_RUNNER_TOKEN` | Long random value |
| `PACT_K8S_WEBHOOK_KEY`, `GROQ_API_KEY`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Optional |

```
kubectl create namespace <namespace>
kubectl -n <namespace> create secret generic <secret> --from-literal=PACT_DATABASE_URL=<...> --from-literal=PACT_ADMIN_PASSWORD=<...> --from-literal=PACT_SIGNING_SECRET=<...> --from-literal=PACT_RUNNER_TOKEN=<...>
helm upgrade --install pact deploy/helm/pact -n <namespace> --set existingSecret=<secret> --set image.repository=<...> --set image.tag=<...> --wait
```

Always use `upgrade --install`: the same command installs, upgrades, and tries again after a failure. All settings are
explained in [values.yaml](helm/pact/values.yaml). `helm lint` and `helm template` need no cluster.

## Try it on the local dev cluster

PowerShell, from the repository root, with Docker Desktop running and about 2 GB of free memory. Nothing is installed:
helm runs in the container that `dev-cluster.ps1` uses. The passwords are random and are not shown.

```powershell
docker start pact-k3s      # first time ever: .\pact-compute\deploy\k8s\dev-cluster.ps1
$env:KUBECONFIG = "$HOME\.pact\pact-dev.kubeconfig"; kubectl config current-context     # must say pact-dev
function helm { docker run --rm --network container:pact-k3s -v "$HOME\.pact:/k:ro" -e KUBECONFIG=/k/pact-dev.internal.kubeconfig -v "${PWD}\deploy\helm:/helm:ro" alpine/helm:3.19.0 @args }

# The image, and PostgreSQL's, go straight into the cluster; no registry
docker build --target cluster -t pact-compute:h7 .
docker save -o "$env:TEMP\h7.tar" pact-compute:h7 postgres:16-alpine
docker cp "$env:TEMP\h7.tar" pact-k3s:/var/lib/h7.tar; docker exec pact-k3s ctr -n k8s.io images import /var/lib/h7.tar
docker exec pact-k3s rm /var/lib/h7.tar; Remove-Item "$env:TEMP\h7.tar"

function New-Value { $b = New-Object byte[] 24; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); -join ($b | ForEach-Object { $_.ToString('x2') }) }
kubectl create namespace pact-h7
$db = New-Value
kubectl -n pact-h7 create secret generic pact-h7-db "--from-literal=POSTGRES_PASSWORD=$db"
kubectl -n pact-h7 create secret generic pact-h7 "--from-literal=PACT_DATABASE_URL=postgresql+pg8000://pact:$db@h7-postgres:5432/pact" "--from-literal=PACT_ADMIN_PASSWORD=$(New-Value)" "--from-literal=PACT_SIGNING_SECRET=$(New-Value)" "--from-literal=PACT_RUNNER_TOKEN=$(New-Value)"
kubectl -n pact-h7 apply -f deploy\helm\test\postgres.yaml
kubectl -n pact-h7 rollout status deploy/h7-postgres

helm upgrade --install pact-h7 /helm/pact -n pact-h7 -f /helm/test/values-dev.yaml --wait
kubectl -n pact-h7 port-forward svc/pact-h7 8765:8765     # 127.0.0.1 only; keep it open
```

Open `http://127.0.0.1:8765` and choose the workspace **Operations and research**, user `admin`. To copy the password to the clipboard:
`[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String((kubectl -n pact-h7 get secret pact-h7 -o jsonpath='{.data.PACT_ADMIN_PASSWORD}'))) | Set-Clipboard`

## Upgrades, failures and rollback

- **Back up the database first** ([BACKUP_RESTORE.md](../BACKUP_RESTORE.md)), then run the same `helm upgrade --install` with the new tag.
- A Job migrates the database before anything else changes; the app itself never migrates. During an upgrade the old
  version keeps running meanwhile, so a migration that the old version cannot live with needs
  `kubectl scale deploy/<release> --replicas=0` first.
- **If the migration fails,** PostgreSQL undoes it completely, Helm reports the failure and the old version keeps running.
  Read `kubectl logs job/<release>-migrate`, fix the cause and run the same command again. Nothing needs deleting.
- `helm rollback <release> <revision>` restores the app and its settings, never the database. Pick a revision that
  `helm history` does not show as `failed`. If the database is newer than the app, `/api/health` says `"migrations": "ahead"`.
- A changed Secret takes effect after `kubectl rollout restart deploy/<release>`. Exception (known issue): the first
  `PACT_SIGNING_SECRET` stays in `/data/local-credentials.json` and wins over a new value.
- If the database is away, the pod becomes "not ready" and recovers by itself; it is not restarted. A pod that starts meanwhile waits for it.

## Uninstall

`helm uninstall <release> -n <namespace>` removes the app and its permissions. **It keeps** your Secret, the database and
the volume claim `<release>-data`. Once the old pod is gone (up to 30 seconds), installing again with the same name
uses them again. To delete the files for good: `kubectl -n <namespace> delete pvc <release>-data`.

With Kubernetes pools in use, objects that PACT created for its projects also stay: namespaces (`pact-<project>`, or your
prefix), KAI queues (`dept-<...>`, `proj-<...>`), simulated nodes and the `pact-*` priority classes. Other PACT
servers on the same cluster may use the priority classes.

Everything from the trial: `helm uninstall pact-h7 -n pact-h7`, then `kubectl delete namespace pact-h7`.

## Security

- The pods run as user 10001 without extra privileges. System files are read-only; only `/data` and `/tmp` are writable.
- The Service is reachable inside the cluster only. `ingress.enabled` is off; with it, set `url` to the exact https address.
- `kubernetes.enabled` is off. Turn it on only for Kubernetes pools: the pod then gets the rights of
  `pact-compute/deploy/k8s/platform-rbac.yaml`. They do not include reading Secrets directly, but they allow creating Jobs in **any** namespace,
  and a Job can use the Secrets of its namespace. Treat PACT administrators as cluster administrators then.
- In the pod, leave the setting `cluster.kube_context` empty: kubectl uses the pod's own ServiceAccount.
