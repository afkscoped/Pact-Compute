# Run PACT-Compute with Docker Compose

One machine, one command: the API (console, controller, research worker) and its own PostgreSQL 16. Only Docker is
needed. Run everything from the repository root (the folder with `docker-compose.yml`). The commands are for Windows
PowerShell; the `docker` commands are the same on Linux and macOS.

## First start

1. Create `deploy/compose.env` with generated secrets (once per installation; it never overwrites an existing file):

   ```powershell
   powershell -ExecutionPolicy Bypass -File deploy\new-compose-env.ps1
   ```

   On Linux or macOS, copy `deploy/compose.env.example` to `deploy/compose.env` and fill in the `<placeholders>` as its
   header explains. The file is gitignored. Keep a copy in your password manager and never commit it.

2. Start, and wait until both services are `healthy` (the first build downloads packages and takes a few minutes):

   ```powershell
   docker compose up -d --build
   docker compose ps
   ```

3. Check `http://127.0.0.1:8765/api/health`: `"status": "ok"`, `"database": "postgresql"`, `"migrations": "current"`.

4. Open `http://127.0.0.1:8765`, choose the workspace **Operations and research**, and sign in as `admin` with the
   `PACT_ADMIN_PASSWORD` from `deploy/compose.env`. The console has no page for
   changing your own password or turning on MFA yet; the API does (`POST /api/v2/me/password`, `/api/v2/me/mfa/begin`).

| If you see | Do this |
|---|---|
| `env file ...\deploy\compose.env not found` | Step 1 has not been done |
| `Read timed out` or `EOF` while building or pulling | The download dropped; run the same command again |
| `port is already allocated` | Another program uses 8765 (perhaps a local uvicorn); stop it |
| "Cross-site write denied" in the console | Open exactly the address in `PACT_URL` |
| `api` keeps restarting | `docker compose logs api` |

## Demo data (optional)

This adds a demo organisation with 12 **simulated** GPUs and prints temporary passwords for its three users. Use it
on a fresh installation only, never on the team's hub. It needs the Python environment from `HANDOFF.md` §3.1:

```powershell
cd pact-compute; .\.venv\Scripts\python.exe scripts\platform_demo.py --server http://127.0.0.1:8765; cd ..
```

## Stop, start, upgrade, remove

```powershell
docker compose down              # stop and free the memory; the data stays in the volumes
docker compose up -d             # start again with the same data
git pull; docker compose build; docker compose up -d      # upgrade; migrations run at start. Back up first.
docker compose down -v           # DELETES this installation's database and files for good
```

The services restart by themselves with Docker unless you stopped them.

## Where the data is, and backups

| Volume | Contents |
|---|---|
| `pact-compute_pact-pg` | The PostgreSQL database |
| `pact-compute_pact-prometheus`, `pact-compute_pact-grafana` | Collected metrics and Grafana settings (monitoring only; no backup needed) |
| `pact-compute_pact-data` | Artifacts, workload logs, dataset snapshots, and the secrets saved on the first start |

`pact-pg` and `pact-data` belong together: back up and restore both, as described in [BACKUP_RESTORE.md](../BACKUP_RESTORE.md#docker-compose).

**First-start values.** `POSTGRES_USER`, `POSTGRES_PASSWORD`, `PACT_ADMIN_PASSWORD`, `PACT_SIGNING_SECRET` and
`PACT_RUNNER_TOKEN` are read when the volumes are empty and then kept in them. Editing them later has no effect, and
changing the database password in `compose.env` alone stops the API from connecting. Change the admin password
through the API (`POST /api/v2/me/password`). Deleting `compose.env` while keeping the volumes locks the API out of its database, so keep the copy.

## Security

* Every port is published on `127.0.0.1` only, and the database has no published port. To reach it from other machines,
  put HTTPS in front (for example `tailscale serve`), set `PACT_URL` to that address and `PACT_SECURE_COOKIE=1`.
* `docker compose config` and `docker inspect` print the secrets. Use `docker compose config -q` to validate.
* The compose file takes no `${VARIABLES}`, so neither a `.env` file in the repository root nor a variable in your
  terminal can point this stack at another database.

## Monitoring (Prometheus and Grafana, optional)

Prometheus reads `/api/v2/metrics` as a dedicated read-only auditor. With the stack running, do this once. It asks for
the PACT `admin` password, creates the account `metrics-reader` and saves a 365-day, read-only token in the gitignored
file `pact-compute/deploy/monitoring/secrets/pact-token`, without showing it:

```powershell
$admin = (Get-Credential -UserName admin -Message 'PACT administrator').GetNetworkCredential().Password
$api = 'http://127.0.0.1:8765/api/v2'; $json = @{ Method = 'Post'; ContentType = 'application/json' }
$null = Invoke-RestMethod "$api/auth/login" @json -Body (@{ username = 'admin'; password = $admin } | ConvertTo-Json) -SessionVariable a
$user = Invoke-RestMethod "$api/users" @json -Body (@{ username = 'metrics-reader'; role = 'auditor'; full_name = 'Prometheus scraper' } | ConvertTo-Json) -WebSession $a
$null = Invoke-RestMethod "$api/auth/login" @json -Body (@{ username = 'metrics-reader'; password = $user.temporary_password } | ConvertTo-Json) -SessionVariable m
$token = (Invoke-RestMethod "$api/me/tokens" @json -Body '{"name":"prometheus","scopes":["read"],"days":365}' -WebSession $m).token
$file = "$PWD\pact-compute\deploy\monitoring\secrets\pact-token"
$null = New-Item -ItemType Directory -Force (Split-Path $file); [IO.File]::WriteAllText($file, $token)
```

If your admin account uses MFA, add `code = '<6-digit code>'` to the first sign-in. If you are not on Windows, create
the account and token as in [the monitoring README](../pact-compute/deploy/monitoring/README.md) and save the token in
the same file; on Linux it must be readable by the Prometheus container's user (uid 65534). Then:

```powershell
docker compose --profile monitoring up -d
```

* Prometheus: `http://127.0.0.1:9090/targets` must show the job `pact-gpus` as **UP**. It has no sign-in, so keep it on
  loopback.
* Grafana: `http://127.0.0.1:3000`, user `admin`, password `GF_SECURITY_ADMIN_PASSWORD` from `deploy/compose.env`. The
  dashboard **PACT-Compute GPUs** is already there. Which panels stay empty, and why, is in the monitoring README.
* An installation whose `compose.env` is older than this section needs one more line, `GF_SECURITY_ADMIN_PASSWORD=`
  and a random value.
* Stop only the monitoring: `docker compose --profile monitoring stop prometheus grafana`. Stop everything:
  `docker compose --profile monitoring down`.

## Not included

* **MinIO / object storage.** The planned `storage` profile is skipped: the official MinIO images are no longer
  available. Artifacts are kept in the `pact-data` volume.
* **The GPU agent.** It runs on the GPU machine itself: [pact-compute/deploy/agent/README.md](../pact-compute/deploy/agent/README.md).
