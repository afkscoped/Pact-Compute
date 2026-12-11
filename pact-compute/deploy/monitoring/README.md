# Prometheus and Grafana for the GPU platform (task H6)

`GET /api/v2/metrics` serves the latest sample of every GPU in the organisation, in Prometheus text format, with the
metric names of NVIDIA's dcgm-exporter (`DCGM_FI_DEV_GPU_UTIL`, `DCGM_FI_DEV_POWER_USAGE`, `DCGM_FI_DEV_GPU_TEMP`,
`DCGM_FI_DEV_FB_USED`, ...). Labels: `gpu`, `UUID`, `Hostname`, `modelName` and `provenance` (`real` or `simulated`).

| File | What it is |
|---|---|
| `prometheus.yml` | A scrape job for the PACT API, authenticated with a bearer token read from a file |
| `grafana-pact-gpus.json` | A Grafana dashboard: GPUs reporting, total power, utilisation, power, temperature, memory, clocks, XID errors |

**Status:** checked by `tests/test_monitoring_assets.py` (every metric the dashboard queries is one the API emits, the
scrape path and auth match the route, and a read-only auditor token can scrape it). It has **not** been run against a
live Prometheus or Grafana: that needs Docker (the dev cluster's `-Monitoring` option) or a separate install.

## 1. A read-only account and token for the scraper

`/api/v2/metrics` needs an admin, operator or auditor. Use a dedicated auditor (read-only role) with a token that has
only the `read` scope. From `pact-compute/`, as an administrator:

```powershell
.\scripts\pact.ps1 users create metrics-reader --role auditor --name "Prometheus scraper"   # prints a temporary password once
```

Then sign in as that account and create the token (replace the password placeholder; keep the token out of git):

```bash
curl -c jar.txt -H 'Content-Type: application/json' -d '{"username":"metrics-reader","password":"<temporary password>"}' http://127.0.0.1:8765/api/v2/auth/login
curl -b jar.txt -H 'Content-Type: application/json' -d '{"name":"prometheus","scopes":["read"],"days":365}' http://127.0.0.1:8765/api/v2/me/tokens
```

Save the `token` value from the answer (it is shown once) in the file `prometheus.yml` names, for example
`/etc/prometheus/pact-metrics-token`, readable only by Prometheus. Delete `jar.txt`.

## 2. Prometheus

Copy `prometheus.yml` (or its `pact-gpus` job) into your Prometheus configuration. Set `targets` to the API's host and
port and `scheme: https` when the API is behind TLS. In Prometheus → Status → Targets the job should be **UP**.

## 3. Grafana

Dashboards → New → Import → upload `grafana-pact-gpus.json` and pick your Prometheus data source. The *Provenance*
filter separates real GPUs from simulated ones: simulated values are modelled, not measured, and must not be reported as
measurements.

On the Kubernetes dev cluster (`deploy/k8s/dev-cluster.ps1 -Monitoring`), Prometheus runs inside the cluster and the
PACT API runs on the host, so point `targets` at an address the cluster can reach (for example `host.docker.internal:8765`).
