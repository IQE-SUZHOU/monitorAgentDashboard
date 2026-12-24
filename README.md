# monitorAgentDashboard

**English** | [中文](README.zh-CN.md)

Monitoring Agent test dashboard: connects Jenkins automated test results → AI
analysis → manual review → dashboard display, so the team can check daily the
failure distribution, batch progress and failure details of each test branch.

Currently at internal development stage. **No open-source license is granted**
(all rights reserved).

## Features

- **Daily overview**: date / branch / business-version filters + quick chips;
  expandable branch cards (conclusion badge + trigger summary table); 14-day
  failure heatmap (ASIC/OS dimension toggle, today outlined, color scale);
  click a cell to open a drawer with that day's failed configs for the platform
- **Batch overview / test matrix / issue summary**: downstream job progress,
  case × platform matrix (with whole-cell manual review shortcuts), failure /
  job-anomaly / missing-report summaries; job cards and anomaly cards can open
  the **job-level Jenkins console log** in a right-side drawer (numbered lines,
  served from `console` source snapshots)
- **Failure detail**: failure summary, agent analysis, execution info, manual
  review (confirm pass / confirm fail / revert to machine result, append-only
  history); evidence tags (junit / consoleText / dmesg.txt / rocm-smi.txt) are
  generated from real source snapshots and analysis references — **no snapshot,
  no tag**
- **Users & permissions**: an empty database creates only one default admin
  (`adm / admin123`); all other accounts are created by the admin on the user
  management page; usernames allow letters and digits only; the admin can add
  users to any group, adjust group permissions, delete accounts and reset
  forgotten passwords; every user (including the admin) can change their own
  password (changing it revokes that account's other sessions); non-admin UIs
  only show change-password and logout, with no user-management entry
- **Runtime logging**: stdout plus optional size-rotating file (`LOG_DIR` /
  `LOG_LEVEL` / `LOG_MAX_BYTES` / `LOG_BACKUP_COUNT`); HTTP access logs skip
  static assets and `/healthz`
- **zh/en switching**: cookie-based, all UI labels translated (data narratives
  keep the Chinese source language)
- **Global search**: fixed at the horizontal center of the screen; supports
  cases / branches / commits / build numbers / error text

Effective result: `effective_result = COALESCE(latest manual review, machine
result)`; failure counts are per-config (latest execution per suite × case ×
asic), reruns are not double-counted, manual waivers are excluded.
See [USAGE.md](USAGE.md) for detailed feature and usage instructions (Chinese).

## Tech stack

- Backend: Python 3.12 / FastAPI + Jinja2 server-side rendering (a little JS
  calling JSON APIs)
- Database: PostgreSQL 16 (local Docker / existing PostgreSQL instance / shared
  k8s database), schema per the project's Database Design document
- Dual storage backends: `STORAGE_BACKEND=direct` (SQLAlchemy + psycopg3
  direct connection, default, ready) / `api` (upstream StorageAPI adapter is
  implemented in code but imports the upstream `src.storage` package, which is
  not bundled in this repository and needs joint verification with upstream)

## Deployment

Deployment covers both the database and the app; see [OPERATIONS.md](OPERATIONS.md)
for details, safety gates and troubleshooting.

### Local development / demo

Requirements: Python 3.12+, Docker.

```bash
# 1. Start local PostgreSQL (auto-creates schema on an empty volume, idempotent)
./deploy/start-db.sh

# 2. Python environment
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. (Optional) seed demo data
.venv/bin/python scripts/seed_full.py --force   # full mock: triggers/executions/analyses/reviews
.venv/bin/python scripts/seed_users.py          # creates the default admin on an empty DB (startup does this too)

# 4. Start the service (script listens on 0.0.0.0:8767 by default, logs to var/log/app.log)
bash deploy/start-app.sh
# Local-only access: APP_HOST=127.0.0.1 bash deploy/start-app.sh
```

Open `http://127.0.0.1:8767` (same machine) or `http://server-ip:8767` (other machines).
**The only default account is the admin `adm / admin123`**; all other accounts are
created by the admin under User Management. Change the default password right
after the first login.

Stop the service: `bash deploy/stop-app.sh`; stop the database: `./deploy/stop-db.sh`;
full cleanup (removes the data volume): `./deploy/stop-db.sh --purge`.

### Single-server deployment (docker-built or pre-built database)

`deploy/deploy_db.sh` defaults to `MODE=auto`, detects the database source and
idempotently adds missing tables; write mode requires `CONFIRM=yes` and
`MONITORAGENT_DB_PASSWORD`:

```bash
# Show the plan (read-only)
MODE=dry-run bash deploy/deploy_db.sh

# docker-built or existing instance: auto picks the path, audits first, adds missing tables only,
# and skips mock data when data already exists
MONITORAGENT_DB_PASSWORD='db-password' CONFIRM=yes bash deploy/deploy_db.sh

# Point at a pre-built PostgreSQL (role and database already exist)
MONITORAGENT_DB_PASSWORD='db-password' CONFIRM=yes \
  MONITORAGENT_DB_HOST=10.0.0.20 MONITORAGENT_DB_PORT=5432 \
  MONITORAGENT_DB_ROLE=monitoragent MONITORAGENT_DB=monitoragent \
  bash deploy/deploy_db.sh

# Start the app (default 0.0.0.0 for external access; override APP_PORT if needed)
APP_HOST=0.0.0.0 APP_PORT=8767 bash deploy/start-app.sh
```

- **Port**: the app listens on `0.0.0.0:8767` by default. If the port is in use
  the script fails instead of picking another one; check with
  `ss -ltnp 'sport = :8767'` and choose another with `APP_PORT=...`.
- **External access**: do not use `127.0.0.1` as the address other machines use;
  use the server's external / LAN IP (`hostname -I` or `ip addr`), and make sure
  the host firewall and cloud security group allow the port (e.g.
  `sudo ufw allow 8767/tcp` or
  `sudo firewall-cmd --add-port=8767/tcp --permanent && sudo firewall-cmd --reload`).
  The database binds `127.0.0.1:5432` by default and should not be exposed.
- **k8s cluster**: `deploy/build_image.sh` builds and pushes to Harbor;
  `deploy/deploy_image.sh` deploys into namespace `monitor-agent` with a NodePort
  Service (default `30105`, range 30000–32767), reachable at any node IP:30105.
  Jenkins job scripts live in `deploy/jenkins/`. See [OPERATIONS.md](OPERATIONS.md) §5.

### Direct database access vs. API access

- **Direct (ready, default)**: `STORAGE_BACKEND=direct`, configured only by
  `DATABASE_URL`, e.g. `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent`
  (explicit `postgresql+psycopg://...` also works). Users, groups and sessions
  always use `DATABASE_URL` directly. For a remote/existing PostgreSQL, set the
  actual host/port/password and make sure the app host can reach the DB port.
- **API (adapter in code, unverified)**: `STORAGE_BACKEND=api` selects
  `ApiBackend`, which imports the upstream `src.storage` package (StorageAPI /
  session_scope / models). That package is not bundled here; enabling api mode
  raises `StorageError` explaining the missing upstream StorageAPI. Provide the
  upstream package and verify jointly before using api mode.

### Runtime logs

The app always writes to stdout; when `LOG_DIR` is set it also writes
`<LOG_DIR>/app.log` with size-based rotation (`deploy/start-app.sh` defaults to
`LOG_DIR=var/log`). Containers/k8s leave `LOG_DIR` unset and collect stdout.
HTTP access logs come from an app middleware (skips `/static/` and `/healthz`,
never logs request bodies or passwords).

## Configuration (environment variables)

| Variable | Default | Description |
| --- | --- | --- |
| `STORAGE_BACKEND` | `direct` | `direct` = SQLAlchemy direct; `api` = upstream StorageAPI (unverified) |
| `DATABASE_URL` | `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent` | app and auth connection string; local Docker PG dev default |
| `TRIGGER_JOB_NAMES` | empty | comma-separated trigger job names; preferred over this list when the `trigger_run_id` field is available |
| `DEMO_BLOB_DIR` | `var/demo-blobs` | demo retained-object directory (console / artifact bodies, not tracked in git) |
| `APP_HOST` | `0.0.0.0` | `deploy/start-app.sh` listen address; use `127.0.0.1` for local-only |
| `APP_PORT` | `8767` | `deploy/start-app.sh` listen port; fails if occupied |
| `LOG_LEVEL` | `INFO` | `DEBUG / INFO / WARNING / ERROR / CRITICAL` |
| `LOG_DIR` | empty (console only) | directory for the rotating log file; `start-app.sh` defaults to `var/log` |
| `LOG_MAX_BYTES` | `10485760` | max log file size in bytes |
| `LOG_BACKUP_COUNT` | `5` | rotated log files kept |

## Self-check

```bash
.venv/bin/python scripts/check_storage.py   # 18 checks: write → view effective result → read path → evidence snapshots → cleanup

# Route/contract smoke (129 checks, needs the server running and seeded demo data):
# auth, every page route, JSON API status codes, zh/en rendering, frontend
# contracts, review loop, user management and password loop; write rows are cleaned up
.venv/bin/python scripts/smoke_routes.py
```

## Project layout

```
deploy/    database scripts (init-schema/init-extra/migration), start/stop scripts (start/stop-db, start/stop-app),
           image build/deploy scripts (build_image/deploy_image) and Jenkins jobs
scripts/   demo data seeding (seed_demo/seed_full/seed_users), storage self-check and route smoke
src/
  access/  storage layer: StorageBackend interface + direct/api implementations + config
  app/     FastAPI app: routes, aggregation rules, read payloads, auth, i18n, logging_conf
  static/  CSS / JS
  templates/ Jinja2 templates (including password and user-management pages)
var/       runtime data: demo retained objects (generated by seeders, not in git) and default var/log
tests/     reserved for unit tests (self-check lives in scripts/check_storage.py and scripts/smoke_routes.py)
```

## Documentation

- [USAGE.md](USAGE.md): detailed features and usage (Chinese: accounts and permissions,
  every page, data rules, logs, API quick reference)
- [OPERATIONS.md](OPERATIONS.md): deployment and operations guide (database deployment
  options, automation scripts, ports and external access, logging, config and troubleshooting)
- Project documentation is maintained outside the repository (not distributed with it):
  - `monitorAgentDashboard-项目实现架构.md` (implementation architecture, decisions D1–D14, progress)
  - `Database Design.md` / `Database Design-中文版.md` (database design, authoritative)
  - `MonitorAgent 业务需求-中文版.md` / `MonitorAgent Business Requirements.md`
  - `Database接口说明.md`
  - `MonitorAgent数据库评估-结论与决定.md`
