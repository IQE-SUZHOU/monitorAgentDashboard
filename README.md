# monitorAgentDashboard

**English** | [中文](README.zh-CN.md)

Monitoring Agent test dashboard: connects Jenkins automated test results → AI
analysis → manual review → dashboard display, so the team can check daily the
failure distribution, batch progress and failure details of each test branch.

Currently at internal development stage. **No open-source license is granted**
(all rights reserved).

## Features

- **Daily overview**: filter bar (date / branch / business version + quick
  chips), expandable branch cards (conclusion badge + trigger summary table),
  14-day failure heatmap (ASIC/OS dimension toggle, today outlined, color
  scale), click a cell to open a drawer with that day's failed configs for the
  platform
- **Batch overview / test matrix / issue summary**: downstream job progress,
  case × platform matrix (with whole-cell manual review shortcuts), failure
  and job-anomaly summaries; job cards and job-anomaly cards can open the
  **job-level Jenkins console log** in a right-side drawer (numbered lines,
  served from `console` source snapshots)
- **Failure detail**: execution info, raw error, log excerpt, AI analysis,
  manual review (waive / confirm / revert, append-only; revert = append a null
  review record); evidence tags (junit / consoleText / dmesg.txt / rocm-smi.txt)
  are generated from real source snapshots and analysis references —
  **no snapshot, no tag**
- **Users & permissions**: user/group management, `review` / `manage_users`
  permissions
- **zh/en switching**: cookie-based, all UI labels translated (data narratives
  keep the Chinese source language)
- **Global search**: cases / branches / commits / build numbers

Effective result: `effective_result = COALESCE(latest manual review, machine
result)`; failure counts are per-config (latest execution per suite × case ×
asic), reruns are not double-counted, manual waivers are excluded.

## Tech stack

- Backend: Python 3.12 / FastAPI + Jinja2 server-side rendering (a little JS
  calling JSON APIs)
- Database: PostgreSQL 16 (local Docker), schema per the project's Database
  Design document
- Dual storage backends: `STORAGE_BACKEND=direct` (SQLAlchemy direct, default)
  / `api` (upstream StorageAPI)

## Quick start

Requirements: Python 3.12+, Docker.

```bash
# 1. Start local PostgreSQL (auto-creates schema on first run, idempotent)
./deploy/start-db.sh

# 2. Python environment
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. (Optional) seed demo data and demo users
.venv/bin/python scripts/seed_full.py --force   # full mock: triggers/executions/analyses/reviews
.venv/bin/python scripts/seed_users.py          # demo users

# 4. Start the service
.venv/bin/uvicorn src.app.main:app --host 127.0.0.1 --port 8767
```

Open <http://127.0.0.1:8767> in a browser. Demo accounts:

| Username | Password | Permissions |
| --- | --- | --- |
| amd | admin123 | admin (review + manage_users) |
| 张三 | test123 | engineer (review) |
| 李四 | test123 | engineer (review) |

Stop the database: `./deploy/stop-db.sh`; full cleanup (removes the data
volume): `./deploy/stop-db.sh --purge`.

## Configuration (environment variables)

| Variable | Default | Description |
| --- | --- | --- |
| `STORAGE_BACKEND` | `direct` | `direct` = SQLAlchemy direct; `api` = upstream StorageAPI |
| `DATABASE_URL` | `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent` | local Docker PG dev default |
| `TRIGGER_JOB_NAMES` | empty | comma-separated trigger job names; preferred over this list when the `trigger_run_id` field is available |
| `DEMO_BLOB_DIR` | `var/demo-blobs` | demo retained-object directory (console / artifact bodies written by the seeder, read back by the app; not tracked in git) |

## Self-check

```bash
.venv/bin/python scripts/check_storage.py   # 18 checks: write → view effective result → read path → evidence snapshots → cleanup

# Route/contract smoke (needs the server running and seeded demo data):
# auth, every page route, JSON API status codes, zh/en rendering, frontend
# id/class contracts, review loop; review rows it writes are deleted again
.venv/bin/python scripts/smoke_routes.py
```

## Project layout

```
deploy/    database scripts (init-schema/init-extra/migration) and start/stop scripts
scripts/   demo data seeding (seed_demo/seed_full/seed_users), storage self-check and route smoke
src/
  access/  storage layer: StorageBackend interface + direct/api implementations + config
  app/     FastAPI app: routes, aggregation rules, read payloads, auth, i18n
  static/  CSS / JS
  templates/ Jinja2 templates
tests/     reserved for unit tests (self-check lives in scripts/check_storage.py and scripts/smoke_routes.py)
```

## Documentation

Project documentation is maintained outside the repository (not distributed
with it):

- `monitorAgentDashboard-项目实现架构.md` (implementation architecture,
  decisions D1–D14, progress)
- `Database Design.md` / `Database Design-中文版.md` (database design,
  authoritative)
- `MonitorAgent 业务需求-中文版.md` / `MonitorAgent Business Requirements.md`
- `Database接口说明.md`
- `MonitorAgent数据库评估-结论与决定.md`