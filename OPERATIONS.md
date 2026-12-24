# monitorAgentDashboard 部署与运维操作文档

本文档说明工程目录结构及各文件作用、部署方式（本地开发 / 服务器单机 / k8s 镜像）、
数据库部署、自动化部署脚本、对外访问端口与 IP、运行日志管理、环境变量、自检与常见排障。
详细功能与操作说明见 `USAGE.md`（简介见 `README.md` / `README.zh-CN.md`）；
架构、数据库口径与决定记录（D1–D14）独立于仓库维护（不随仓库分发）。

---

## 1. 目录结构与作用

```
.
├── Dockerfile                  应用镜像（python:3.12-slim；只拷 src/ 与 requirements.txt；
│                               非 root uid 10001；监听 8767）
├── .dockerignore / .gitignore  镜像排除项 / 版本库排除项（secrets、var/、.venv 等）
├── requirements.txt            Python 依赖
├── README.md / README.zh-CN.md 功能、部署说明、配置与自检
├── OPERATIONS.md               本文件：部署与运维操作文档
├── USAGE.md                    功能与使用说明（账号权限、页面操作、数据口径、日志、接口）
├── deploy/
│   ├── start-db.sh             本地开发：docker 起 monitoragent-postgres
│   │                           （空数据卷首次启动才自动执行 init SQL）
│   ├── stop-db.sh              停容器；--purge 删除容器与数据卷
│   ├── deploy_db.sh            服务器侧数据库部署脚本（实例 / 结构 / 数据三层，
│   │                           MODE=auto（默认）/ local-docker / remote-sql / status / dry-run）
│   ├── start-app.sh            启动 Web 服务（默认 0.0.0.0:8767，日志 var/log/app.log，端口占用即报错）
│   ├── stop-app.sh             按 APP_PORT 找监听进程并校验命令后停止（默认 8767）
│   ├── init-schema.sql         上游 schema：12 表 + 索引 + 视图 + 触发器（幂等）
│   ├── init-extra.sql          我方额外表：users / user_groups / sessions（幂等）
│   ├── migrate-20261222-kernel-fields.sql  D11 kernel 三字段增量迁移
│   ├── build_image.sh          构建应用镜像并推 Harbor（不接触集群）
│   ├── deploy_image.sh         把 Harbor 里的镜像部署到 k8s（可一并幂等建 role/库/表）
│   ├── secrets.env.example     CI/部署凭据模板（复制为 deploy/secrets.env，已 gitignore）
│   ├── k8s/                    命名空间与 Deployment/Service 清单模板
│   │                           （__IMAGE__ / __NODE_PORT__ 占位符，只经 deploy_image.sh 渲染）
│   └── jenkins/                两个 Jenkins 任务脚本（build-image / deploy-image）
├── scripts/
│   ├── seed_full.py            全规模演示数据（相对“今天”生成）
│   ├── seed_demo.py            紧凑演示数据（单实例形态，验证各项展示）
│   ├── seed_users.py           空库创建唯一默认管理员 adm / admin123（幂等）
│   ├── check_storage.py        访问层自检（18 项，自带临时数据清理）
│   └── smoke_routes.py         全路由冒烟（129 项，需服务在跑，自带清理）
├── src/
│   ├── access/                 访问层接缝（D12）：interface + direct（SQLAlchemy 直连）
│   │                           + api（上游 StorageAPI）+ config（环境变量）
│   ├── app/                    FastAPI 应用：main（路由）、reads（页面载荷装配）、
│   │                           aggregation（聚合口径与按天缓存）、auth（账号/会话/权限）、
│   │                           i18n、logging_conf（运行日志配置）
│   ├── static/                 CSS（css/base.css）/ JS（js/app.js）
│   └── templates/              Jinja2 模板（页面 + 宏/页头/Job 卡片段 + 修改密码页）
├── tests/README.md             自检与测试说明（单元测试预留）
└── var/demo-blobs/             演示保留对象（console / artifact 正文；由 seed 生成，
                                不入库，可用 DEMO_BLOB_DIR 改址）
```

部署职责分三层，别混：

| 职责 | 归谁 |
| --- | --- |
| 起数据库实例 | `deploy/start-db.sh`（本地开发）/ `deploy/deploy_db.sh`（服务器单机，docker 或已有实例）/ `deploy/deploy_image.sh SETUP=1`（k8s 共享库上建 role/库） |
| 建表 / 视图 / 迁移 | `deploy/init-schema.sql`、`deploy/init-extra.sql`、`deploy/migrate-*.sql`（全部幂等） |
| 灌演示数据 | `scripts/seed_full.py` / `scripts/seed_demo.py`（只有演示环境该跑）；`scripts/seed_users.py` 只补默认管理员 |
| 起停应用 | `deploy/start-app.sh` / `deploy/stop-app.sh`（本地或服务器裸机）；k8s 由 Deployment 管理 |

---

## 2. 部署方式总览

部署 = 数据库（实例 + 结构 + 数据）+ 应用（进程或镜像）。**数据库有两种来源**，
环境部署时必须都考虑：

1. **docker 自建**：本机用 docker 起 PostgreSQL 16 容器；
2. **已构建好的数据库**：宿主机/共享实例上已有的 PostgreSQL（role、库、表可能都已就绪，
   甚至已有数据）——不重建、不清空、有数据不灌 mock。

| 场景 | 数据库 | 应用 | 入口 |
| --- | --- | --- | --- |
| 本地开发 / 演示 | docker 起的本地 PG | 本机 venv + uvicorn | §3 |
| 服务器（单机/裸机） | `deploy/deploy_db.sh`：docker 自建 **或** 已构建好的 PostgreSQL（`MODE=auto` 自动判定） | 本机 venv + uvicorn（或容器） | §4 |
| k8s 集群 | `infra-database` 共享 PostgreSQL（已存在；部署脚本幂等建 role/库/表） | Harbor 镜像 → Deployment + NodePort Service | §5 |

---

## 3. 方式一：本地开发快速起（docker 库 + venv 服务）

依赖：Python 3.12+、Docker。

```bash
# 1. 启动本地 PostgreSQL（空数据卷首次启动自动建表；容器已存在则只启动）
./deploy/start-db.sh

# 2. Python 环境
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3. （可选）灌演示数据（默认管理员随应用启动自动创建）
.venv/bin/python scripts/seed_full.py --force   # 或 scripts/seed_demo.py --force
.venv/bin/python scripts/seed_users.py

# 4. 启动服务（默认 0.0.0.0:8767，日志写 var/log/app.log；只给本机用就加 APP_HOST=127.0.0.1）
bash deploy/start-app.sh
```

- 浏览器打开 `http://127.0.0.1:8767`（本机）或 `http://服务器IP:8767`（其他机器，见 §10）。
- **默认账号只有唯一管理员 `adm / admin123`**（用户组「管理员」，权限 `review` + `manage_users`）。
  空库首次启动（或跑 `scripts/seed_users.py`）时自动创建；首次登录后请立即在用户菜单
  「修改密码」改掉。其余用户由管理员在 `/admin/users` 添加，用户名只允许英文和数字。
- 停服务：`bash deploy/stop-app.sh`（按端口找到进程并校验命令，默认 8767；换端口就带同一 `APP_PORT`）。
  别用 `pkill -f uvicorn`（会把执行它的 shell 一起杀掉）。
- 停库：`./deploy/stop-db.sh`（数据保留）；彻底清理：`./deploy/stop-db.sh --purge`。
- 注意：`start-db.sh` 的自动建表只在**空数据卷首次启动**时执行（`docker-entrypoint-initdb.d`）；
  数据卷已存在时改了 schema 不会自动补，需用 §4 的 `deploy_db.sh` 或手工执行 SQL。

---

## 4. 方式二：服务器侧数据库部署（`deploy/deploy_db.sh`）

脚本按三层执行：**先盘点再动手**，已存在的容器 / 库 / 表 / 数据一律复用，不重建、不清空。

| 层 | 做什么 |
| --- | --- |
| 实例层 | 本机 docker 容器（默认 `monitoragent-postgres`）或已有 PostgreSQL 实例的 role / 库；已存在就复用，不改已有 role 口令 |
| 结构层 | 按盘点结果增量建表 / 升级：缺失表 → 跑 `init-schema.sql` + `init-extra.sql`；旧版列结构（如缺 `kernel_branch`）→ 先跑 `migrate-*.sql` 补列再建表；已齐 → 什么都不跑 |
| 数据层 | `scripts/seed_full.py` / `seed_demo.py` / `seed_users.py`；默认不灌，**只要库里已有业务数据就不灌 mock** |

### 4.1 MODE：数据库是 docker 的还是已构建好的

| MODE | 用途 |
| --- | --- |
| `auto`（默认） | 先探测环境再选路径，判定顺序：① 已有容器 `monitoragent-postgres` → 按 local-docker 复用；② 应用连接串能直连目标库（**已构建好的库**：role/库就绪）→ 按 remote-sql 只补缺失结构，不需要管理员连接串；③ `MONITORAGENT_ADMIN_URL` 可连 → 按 remote-sql 幂等建 role/库/表；④ 以上都没有且本机有 docker → 按 local-docker 新建容器；⑤ 都没有 → 报错并给出做法 |
| `local-docker` | 强制在本机 docker 起/复用 PostgreSQL 16 容器（容器不存在但数据卷存在 → 用同一卷重建容器，数据保留；本地已有镜像不 pull） |
| `remote-sql` | 强制使用已有的 PostgreSQL 实例：应用连接串可直连时跳过建 role/库；连不上时用 `MONITORAGENT_ADMIN_URL` 幂等建 role/库后再补结构 |
| `status` | 只读盘点/体检，不写任何东西 |
| `dry-run` | 只报计划（含 `auto` 会选哪条路径），能连上时顺带只读盘点，不写 |

写库模式（`auto` / `local-docker` / `remote-sql`）必须同时给 `MONITORAGENT_DB_PASSWORD` 和
`CONFIRM=yes`，否则直接拒绝。

psql 通道优先级：显式 `MONITORAGENT_PSQL` → 宿主机 `psql` → 已有容器内 `docker exec`。
**连已有（非 docker 自建）的库需要宿主机 psql 客户端或 `MONITORAGENT_PSQL`。**

### 4.2 典型命令

```bash
# 看计划（不写）：auto 会选哪条路径 + 只读盘点
MODE=dry-run bash deploy/deploy_db.sh

# 只读体检
MODE=status MONITORAGENT_DB_PASSWORD='***' bash deploy/deploy_db.sh

# 情况 A：本机没有现成 PG，用 docker 自建（auto 自动判定为 local-docker）
MONITORAGENT_DB_PASSWORD='***' CONFIRM=yes bash deploy/deploy_db.sh

# 情况 B：数据库已经构建好（宿主机 / 共享 PostgreSQL，role + 库已就绪）——只给应用连接信息
MONITORAGENT_DB_PASSWORD='***' CONFIRM=yes \
  MONITORAGENT_DB_HOST=10.x.x.x MONITORAGENT_DB_PORT=5432 \
  MONITORAGENT_DB_ROLE=monitoragent MONITORAGENT_DB=monitoragent \
  MONITORAGENT_PSQL=/usr/bin/psql bash deploy/deploy_db.sh

# 情况 C：已有 PostgreSQL 实例，但 role / 库还没建 —— 给管理员连接串幂等创建
MONITORAGENT_DB_PASSWORD='***' CONFIRM=yes MODE=remote-sql \
  MONITORAGENT_ADMIN_URL=postgresql://postgres:***@10.96.75.0:5432/postgres bash deploy/deploy_db.sh

# 空库才灌演示数据
SEED=auto CONFIRM=yes MONITORAGENT_DB_PASSWORD='***' bash deploy/deploy_db.sh
```

> 演示数据两套互斥（`seed_full` / `seed_demo` 用同一演示实例 URL，`--force` 会互相清掉）；
> 在**非默认演示库**上灌数必须同时给 `DEMO_BLOB_DIR`（如 `DEMO_BLOB_DIR=var/xxx-blobs`），
> 只换库不换 blob 目录会覆盖默认演示库的保留对象 —— 脚本检测到这种情况会直接失败。

### 4.3 安全闸门与行为（脚本不会替你做危险决定）

- 写库必须 `CONFIRM=yes` + `MONITORAGENT_DB_PASSWORD`；口令走环境变量或 `deploy/secrets.env`，
  脚本不内置口令。
- **已有数据就不灌 mock**：`jenkins_builds / jenkins_case_executions / jenkins_source_snapshots /
  agent_analysis_results` 任一有行 → `SEED=none|auto|full|demo` 全部跳过；强行覆盖要
  `SEED_OVERRIDE=yes`（seed 带 `--force`，会先删旧行）。
- **有数据的库默认不迁移**：检测到结构漂移（缺关键列 / 有废弃列，迁移会 DROP 旧列并重建视图）且
  库里已有数据 → 拒绝执行并给出 `MONITORAGENT_DB_ALLOW_DATA=yes` 的完整命令。
- `source_kind` CHECK 旧版（不含 `console`）：`CREATE TABLE IF NOT EXISTS` 不会修补已有约束 →
  默认只报告；加 `MONITORAGENT_DB_REPAIR_CHECK=yes` 才放宽约束（只放宽取值，不改行）。
- 迁移后仍缺关键列 → 退出码 1，不报“完成”。
- 已有 role 不改口令（防止打挂挂在旧口令上的应用）；已有容器不重建
  （要改端口/配置用 `RECREATE_CONTAINER=yes`，**保留数据卷**）。
- 离线环境：本地已有 `postgres:16` 镜像就跳过 pull（`PULL_IMAGE=auto` 默认）；
  `PULL_IMAGE=never` 要求自己预先 `docker pull` / `docker load`。

### 4.4 环境变量

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `MODE` | `auto` | `auto` / `local-docker` / `remote-sql` / `status` / `dry-run` |
| `CONFIRM` | `no` | 写库模式必须 `yes` |
| `MONITORAGENT_DB_PASSWORD` | 无 | 业务 role 口令（写库模式必填，可从 `deploy/secrets.env` 载入） |
| `MONITORAGENT_ADMIN_URL` | 无 | `remote-sql` 建 role/库用的管理员连接串（role/库已就绪时可省） |
| `MONITORAGENT_DB_HOST` / `MONITORAGENT_DB_PORT` | `127.0.0.1` / `5432` | 应用侧连接地址；指向已构建好的库改这里 |
| `MONITORAGENT_DB_ROLE` / `MONITORAGENT_DB` | `monitoragent` / `monitoragent` | 业务 role / 库名 |
| `MONITORAGENT_DB_IMAGE` / `_CONTAINER` / `_VOLUME` | `postgres:16` / `monitoragent-postgres` / `monitoragent-pgdata` | docker 模式容器配置 |
| `MONITORAGENT_DB_BIND` | `127.0.0.1` | docker 对外监听地址（默认只本机；放开才写 `0.0.0.0`） |
| `PULL_IMAGE` | `auto` | `auto`（本地没有才 pull）/ `always` / `never` |
| `RECREATE_CONTAINER` | `no` | `yes` = 删除已有容器并用同数据卷重建 |
| `MONITORAGENT_PSQL` | 自动 | psql 客户端路径（宿主机没有 psql 时用） |
| `SEED` | `none` | `none` / `auto`（空库才灌）/ `full` / `demo` |
| `SEED_OVERRIDE` | `no` | `yes` = 明知有数据仍强行灌演示数据 |
| `MONITORAGENT_DB_ALLOW_DATA` | `no` | `yes` = 明知有数据仍允许跑迁移 |
| `MIGRATIONS` | `auto` | `auto`（仅检测到列漂移时跑）/ `force` / `skip` |
| `MONITORAGENT_DB_REPAIR_CHECK` | `no` | `yes` = 放宽已有表的 `source_kind` CHECK（只放宽，不改行） |

> `deploy/secrets.env` 存在时脚本会自动载入其中变量（`MONITORAGENT_DB_PASSWORD` /
> `MONITORAGENT_ADMIN_URL`）。自定义了 `MONITORAGENT_DB_CONTAINER` 时，
> `deploy/stop-db.sh` 只认默认容器名，容器请自行 `docker stop/rm`。

---

## 5. 方式三：k8s 镜像部署（Harbor + k8s + Jenkins）

k8s 路径的数据库是 `infra-database` 命名空间里**已存在的共享 PostgreSQL**
（库 `monitoragent`、独立 role），属于“已构建好的数据库”：部署脚本只在其上幂等建
role/库/表，不新建数据库实例。

两步脚本（谁做什么，别混）：

1. **`deploy/build_image.sh`** —— 只构建镜像并推 Harbor，不碰集群：
   - tag 形如 `<YYYYmmdd-HHMM>-<git短sha>[-dirty]`，每次构建唯一（避免节点镜像缓存不更新）；
   - 构建后做镜像内自检（`import src.app.main`），推送 `172.31.0.3:7777/monitoragent/dashboard`；
   - 产出机器可读行 `##IMAGE= / ##TAG= / ##DIGEST= / ##GIT_SHA= / ##PUSHED=`，
     并写 `deploy/.last_build`（gitignored）供部署段取用；
   - `PUSH=0` 只构建不推送。
2. **`deploy/deploy_image.sh`** —— 把 Harbor 里的镜像部署到 k8s：
   - `MODE=status`（默认，只读）看现状 / 当前镜像 / Harbor tag；
   - `MODE=dry-run IMAGE_TAG=20261223-1530-f9324d31 bash deploy/deploy_image.sh` 渲染清单 + `kubectl diff`（只读）；
   - `MODE=deploy IMAGE_TAG=20261223-1530-f9324d31 CONFIRM=yes bash deploy/deploy_image.sh` 真部署（缺 `CONFIRM=yes` 直接拒绝）；
   - `SETUP=1`（默认）：幂等建 role/库，执行 `init-schema.sql` → `init-extra.sql` →
     `migrate-20261222-kernel-fields.sql`，写 k8s Secret `monitoragent-db`；
     `SETUP=0`：只换镜像与清单（回滚用）；
   - 部署对象：命名空间 `monitor-agent`，Deployment `monitoragent-dashboard`，
     NodePort 默认 `30105`（UI `http://172.31.0.3:30105`），探针 `/healthz`；
     清单 `deploy/k8s/20-dashboard.yaml` 带 `__IMAGE__` / `__NODE_PORT__` 占位符，
     只经 `deploy_image.sh` 渲染；
   - 回滚 = 用旧 tag 再部署一次并 `SETUP=0`（旧 tag 见部署日志开头与 `MODE=status` 输出）。

凭据：`cp deploy/secrets.env.example deploy/secrets.env`（或放 `~/.secrets/monitoragent.env`）填
`HARBOR_USER / HARBOR_PASS / MONITORAGENT_DB_PASSWORD`。

Jenkins：`deploy/jenkins/monitorAgentDashboard_build-image.jenkinsfile`（监控 main，有变动自动
构建并交接部署任务）与 `deploy/jenkins/monitorAgentDashboard_deploy-image.jenkinsfile`
（`MODE` / `IMAGE_TAG` / `CONFIRM` / `SETUP` 参数，同样守 `CONFIRM=yes` 闸门）。

已知限制：应用镜像只拷了 `src/`（`.dockerignore` 排除了 `scripts/` `deploy/` `var/`），
k8s 清单里也没有保留对象卷与 `DEMO_BLOB_DIR` → 那种部署下演示用 Job 日志必然 404
（诚实降级，不崩）；接真数据时需挂卷并改 `blob_uri`（目前读取层只认 `file://` 且必须在
保留对象根目录内）。

---

## 6. 应用运行与配置

```bash
# 本机 / 服务器裸机（venv 已装 requirements.txt）
bash deploy/start-app.sh                              # 默认 0.0.0.0:8767，日志 var/log/app.log
APP_HOST=127.0.0.1 bash deploy/start-app.sh           # 只监听本机
APP_PORT=9000 APP_HOST=0.0.0.0 bash deploy/start-app.sh   # 换端口（停时带同一 APP_PORT）
bash deploy/stop-app.sh                               # 停止 8767 上的服务
```

`deploy/start-app.sh` 校验端口合法且未被占用（被占用直接失败，不会自动换端口）、
检查 `.venv/bin/uvicorn` 存在，然后以 `--no-access-log` 前台启动（访问日志由应用中间件统一输出）。
后台常驻可用 `nohup bash deploy/start-app.sh > /tmp/mad-server.log 2>&1 &` 或 systemd。

容器化运行：镜像内工作目录 `/app`，入口
`uvicorn src.app.main:app --host 0.0.0.0 --port 8767 --no-access-log`，非 root uid 10001；
`DATABASE_URL` 等用 `-e` 注入（k8s 清单即如此，见 `deploy/k8s/20-dashboard.yaml`）。

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `STORAGE_BACKEND` | `direct` | `direct` = SQLAlchemy 直连；`api` = 上游 StorageAPI（未验证，见 §11） |
| `DATABASE_URL` | `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent` | 应用连接串；本地开发默认值；连已有库/共享库时覆盖它 |
| `TRIGGER_JOB_NAMES` | 空 | Trigger job 名清单（逗号分隔）；`trigger_run_id` 字段可用时优先用它识别 |
| `DEMO_BLOB_DIR` | `var/demo-blobs` | 演示保留对象目录（console / artifact 正文）；seed 与读取层共用同一锚点，目录不入库 |
| `APP_HOST` | `0.0.0.0` | `start-app.sh` 监听地址；对外暴露用默认值，只给本机用设 `127.0.0.1` |
| `APP_PORT` | `8767` | `start-app.sh` 监听端口；被占用直接报错退出 |
| `LOG_LEVEL` | `INFO` | `DEBUG / INFO / WARNING / ERROR / CRITICAL`；非法值启动即报错 |
| `LOG_DIR` | 空（仅控制台） | 写轮转日志文件的目录（相对仓库根或绝对路径）；`start-app.sh` 默认 `var/log`；容器/k8s 不设 |
| `LOG_MAX_BYTES` | `10485760` | 单个日志文件大小上限（字节），须为正整数 |
| `LOG_BACKUP_COUNT` | `5` | 轮转历史日志保留数量，须为正整数 |

健康检查：`GET /healthz` 返回 `{"ok":true,"backend":"DirectBackend"}`（不写访问日志）。
常用页面路由（详见 `USAGE.md`）：登录 `/login`、概览 `/`、批次 `/run/{id}`、
矩阵 `/run/{id}/matrix`、异常汇总 `/run/{id}/issues`、
用例详情 `/run/{id}/case/{suite}/{case}/{asic}`、修改密码 `/account/password`、用户管理 `/admin/users`。

默认管理员：空库首次启动时 `auth.ensure_default_admin()` 只创建 `adm / admin123`（管理员组），
启动日志会打印一次性警告提示改密；`users` 表已有任意用户时不做任何改动。

---

## 7. 数据与自检

```bash
# 演示数据（相对“今天”重灌；会清掉手工审查与保留对象）
.venv/bin/python scripts/seed_full.py --force   # 全规模
.venv/bin/python scripts/seed_demo.py --force   # 紧凑演示（会清掉 seed_full 的数据）
.venv/bin/python scripts/seed_users.py          # 空库时补建默认管理员（幂等）

# 改动后必跑
.venv/bin/python scripts/check_storage.py       # 18 项 StorageAPI 口径检查（访问层）
.venv/bin/python scripts/smoke_routes.py        # 129 项全路由冒烟（需服务在跑 8767）
```

`smoke_routes.py` 覆盖：未登录跳转/401、登录与全部页面路由、JSON 接口、中英渲染、
前端契约、审查闭环（单条/整格/回退并清理）、用户管理与密码闭环（建号、非法用户名、
非管理员菜单与 403、本人改密吊销其他会话、管理员重置密码、组调整、自锁保护、删号与清理）。
写库记录收尾全部自动清理。

- 两套演示数据的保留对象分前缀存放：`seed_full` 写 `builds/<job>/<number>/…`，
  `seed_demo` 写 `demo-compact/builds/<job>/<number>/…`；`--force` 只清自己那份前缀。
- **临时库验证灌数脚本**：必须同时换 `DATABASE_URL` 与 `DEMO_BLOB_DIR`
  （只换库不换 blob 目录会覆盖默认演示数据的保留对象）。
- 可自查保留对象一致性：把 `jenkins_source_snapshots.blob_uri / original_bytes` 与
  磁盘文件 `stat -c %s` 逐个比对，不一致说明灌数出过事。

---

## 8. 自动化部署脚本速查

| 脚本/任务 | 作用 | 关键参数与闸门 |
| --- | --- | --- |
| `deploy/start-db.sh` | 本地开发：启动 PostgreSQL 16 容器（空卷首次自动建表） | 容器名 `monitoragent-postgres`，端口 5432 |
| `deploy/stop-db.sh` | 停数据库容器；`--purge` 删容器与数据卷 | 默认只停，保留数据 |
| `deploy/deploy_db.sh` | 服务器侧数据库部署（实例 / 结构 / 数据三层自动判定） | `MODE=auto`（默认）/`local-docker`/`remote-sql`/`status`/`dry-run`；写库必须 `CONFIRM=yes` + `MONITORAGENT_DB_PASSWORD`；有数据不灌 mock、有数据默认不迁移 |
| `deploy/start-app.sh` | 启动应用（默认 `0.0.0.0:8767`、日志 `var/log/app.log`） | `APP_HOST` / `APP_PORT` / `LOG_DIR` / `LOG_LEVEL`；端口占用直接失败 |
| `deploy/stop-app.sh` | 按端口停止应用并校验进程命令 | `APP_PORT`（默认 8767） |
| `deploy/build_image.sh` | 构建应用镜像并推 Harbor，不碰集群 | `PUSH=0` 只构建不推；产出 `##IMAGE/TAG/DIGEST/GIT_SHA/PUSHED` 行与 `deploy/.last_build` |
| `deploy/deploy_image.sh` | 把 Harbor 镜像部署到 k8s，盯 Pod Ready 并验收 `/healthz` | `MODE=status/dry-run/deploy`；`deploy` 必须 `CONFIRM=yes` 且带 `IMAGE_TAG`；`SETUP=1` 默认幂等建库表写 Secret，回滚用 `SETUP=0` + 旧 tag |
| `deploy/jenkins/monitorAgentDashboard_build-image.jenkinsfile` | Jenkins 构建任务（监控 main 自动构建并交接部署） | 凭据从 controller 的 `jsd_key` 与 jsd `~/.github_tokens` 取 |
| `deploy/jenkins/monitorAgentDashboard_deploy-image.jenkinsfile` | Jenkins 部署任务 | 参数 `MODE` / `IMAGE_TAG` / `CONFIRM` / `SETUP` / `BRANCH` / `GIT_URL` / `LOCAL_REPO` / `NOTE`；守 `CONFIRM=yes` |
| `scripts/seed_full.py` / `seed_demo.py` | 演示数据（`--force` 重灌） | 保留对象按数据集分前缀；非默认演示库必须同时指定 `DEMO_BLOB_DIR` |
| `scripts/seed_users.py` | 空库补建默认管理员 `adm / admin123` | 已有用户则不改动 |
| `scripts/check_storage.py` / `smoke_routes.py` | 改动后回归（18 项 / 129 项） | 自带临时数据清理，smoke 需服务在跑 |

裸服务器可用 systemd 托管应用（示例路径按实际部署位置替换）：

```ini
[Unit]
Description=monitorAgentDashboard
After=network.target

[Service]
WorkingDirectory=/home/amd/monitorAgentDashboard
Environment=APP_HOST=0.0.0.0
Environment=APP_PORT=8767
Environment=LOG_DIR=var/log
ExecStart=/home/amd/monitorAgentDashboard/deploy/start-app.sh
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

---

## 9. 对外访问：端口、IP 与防火墙

- **端口怎么确定**：应用默认监听 `0.0.0.0:8767`（`deploy/start-app.sh` 默认值）或自定义
  `APP_PORT`。`start-app.sh` 启动前用 `ss -ltn "sport = :$APP_PORT"` 检查端口占用，
  被占用直接报错退出，不会自动换端口；查看占用：`ss -ltnp 'sport = :8767'`。
  容器内固定监听 8767；k8s Service 用 NodePort 对外暴露。
- **IP 不能用本地 IP**：`127.0.0.1` 只代表本机回环，其他机器访问必须使用服务器对外可达的 IP
  （内网网卡 IP 或公网 IP，可用 `hostname -I` / `ip addr` 查询），且应用监听地址必须是
  `0.0.0.0` 或该网卡 IP（不能只监听 `127.0.0.1`）。访问地址形如 `http://服务器IP:8767`。
- **开放防火墙 / 安全组**：
  - ufw：`sudo ufw allow 8767/tcp`
  - firewalld：`sudo firewall-cmd --add-port=8767/tcp --permanent && sudo firewall-cmd --reload`
  - 云服务器还需在安全组入方向放行对应 TCP 端口。
- **k8s（NodePort）**：`deploy_image.sh` / Jenkins 部署任务默认 `NODE_PORT=30105`，
  必须在 Kubernetes NodePort 范围 30000–32767 内；Service 类型 NodePort，通过任意节点 IP
  访问 `http://节点IP:30105`（清单由 `deploy_image.sh` 渲染 `__NODE_PORT__`）。
  可自定义 `NODE_PORT`（部署任务里修改环境变量后渲染清单），集群侧需已放行该端口。
- **数据库不要对外暴露**：本地 docker 默认 `MONITORAGENT_DB_BIND=127.0.0.1`，仅本机可连；
  只有应用与数据库不在同一台机器时才需要让应用机器访问数据库端口，并配合 PostgreSQL
  `pg_hba.conf` 与防火墙限制来源 IP；不要把 5432 直接开放给公网。
- **登录态 cookie**：`ma_sid` 为 HttpOnly + SameSite=Lax，按主机名/IP 生效；换用不同 IP 或
  域名访问需重新登录属正常现象。对外提供服务建议前置反向代理 / HTTPS 网关。

---

## 10. 运行日志管理

- **配置入口**：`src/app/logging_conf.py` 的 `configure_logging()` 在应用导入时执行一次。
  - `LOG_LEVEL`：默认 `INFO`，支持 `DEBUG / INFO / WARNING / ERROR / CRITICAL`，非法值启动直接失败。
  - 控制台：始终输出到 stdout，格式 `时间 级别 logger 消息`。
  - 文件：设置 `LOG_DIR` 时写 `LOG_DIR/app.log`（相对路径基于仓库根解析），使用
    `RotatingFileHandler` 按大小轮转：`LOG_MAX_BYTES` 默认 10 MiB，`LOG_BACKUP_COUNT`
    默认保留 5 个历史文件（`app.log.1` …）；两者非正整数启动直接失败；目录不可写启动直接失败。
  - `deploy/start-app.sh` 默认 `LOG_DIR=var/log`（已 gitignore）；容器/k8s 默认不设 `LOG_DIR`，
    只写 stdout 交给平台日志收集。
- **访问日志**：应用中间件 `monitoragent.access` 记录 `方法 路径 状态码 耗时 客户端地址`，
  跳过 `/static/` 与 `/healthz`；状态码 >=500 记为 ERROR；不记录请求体、密码与 cookie。
  uvicorn 自带 access logger 已禁用（`--no-access-log` + `logging.getLogger("uvicorn.access").disabled`），
  避免重复行。
- **查看方式**：
  - 本机/服务器：`tail -f var/log/app.log`，或查看 `journalctl -u monitorAgentDashboard -f`（systemd）；
  - k8s：`kubectl -n monitor-agent logs deploy/monitoragent-dashboard -f`；
  - 容器：`docker logs -f monitoragent-postgres` 或应用容器对应命令。
- **启动日志锚点**：启动时输出 `服务启动完成：backend=... log_file=...`；空库首次创建默认管理员
  会输出一次性警告（含默认用户名与密码，登录后请立刻修改）。

---

## 11. 数据库直连与接口访问

### 11.1 直连（默认，已做好）

- 配置 `STORAGE_BACKEND=direct`（默认）与 `DATABASE_URL` 即可，使用 SQLAlchemy 2 + psycopg3
  直连 PostgreSQL。示例：
  `DATABASE_URL=postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent`；
  显式驱动写法 `postgresql+psycopg://...` 也支持（依赖已列在 `requirements.txt`）。
- 本地 Docker 默认连接串：主机 `127.0.0.1`、端口 `5432`、库 `monitoragent`、角色 `monitoragent`。
- 连已构建好的远程/共享库：把 `DATABASE_URL` 的主机、端口、口令、库名换成实际值，
  确认应用主机到数据库端口网络可达且 `pg_hba.conf` 允许该来源；应用用户需要业务表读写权限
  （`users / user_groups / sessions` 与上游业务表均走同一连接串）。
- 用户、用户组、会话（`src/app/auth.py`）始终经 `DATABASE_URL` 直连数据库，
  与 `STORAGE_BACKEND` 取值无关。
- 生效结果视图、人工审查追加、整格审查批量写入（单事务）均已通过直连实现；
  并发相关保护见 `USAGE.md` 与项目架构文档 §13。

### 11.2 接口访问（代码已预留，未验证）

- `STORAGE_BACKEND=api` 选择 `ApiBackend`（`src/access/api_impl.py`），它导入上游
  `src.storage` 包（StorageAPI / session_scope / models）。当前仓库不含该上游包，
  启用时会抛 `StorageError` 并提示缺少上游 StorageAPI。
- 已知缺口：上游 StorageAPI 没有日志正文取回方法；`ApiBackend.append_reviews` 走基类默认循环
  逐条追加（非单事务原子）；接口访问路径尚未与上游联调验证。
- 启用接口访问前：先在运行环境准备上游 `src.storage` 包，设置 `STORAGE_BACKEND=api`，
  并用 `scripts/check_storage.py` 与页面回归联合验证；用户与会话仍需可直连 `DATABASE_URL`。

---

## 12. 常见问题排查

| 现象 | 原因与处理 |
| --- | --- |
| 启动脚本报端口被占用 | `ss -ltnp 'sport = :8767'` 查看占用；换 `APP_PORT` 或先 `bash deploy/stop-app.sh` |
| 本机能开、其他机器打不开 | 监听地址是 `127.0.0.1`（应 `APP_HOST=0.0.0.0`）；或用了本地 IP 访问；或防火墙/安全组未放行端口；或 k8s NodePort 未放行 |
| 忘记密码 | 普通用户/访客由管理员在 `/admin/users` 重置密码（会吊销其会话）；管理员自己忘记可让另一名管理员重置，或用 `scripts/seed_users.py` 不生效时人工在库中更新口令哈希（已有用户不会自动重建 `adm`） |
| 新建用户报用户名非法 | 用户名只允许英文字母和数字；中文、空格、下划线、连字符都会被拒 |
| 非管理员看不到用户管理 | 正常设计：只有带 `manage_users` 权限的用户组显示入口，直接访问返回 403 |
| 改密后其他设备掉线 | 正常设计：本人改密保留当前会话、吊销该账号其他会话；管理员重置密码吊销全部会话 |
| 访问 `/api/...` 返回 401/403 | 401 未登录或会话过期；403 缺少对应权限（`review` / `manage_users`） |
| 日志文件不生成 | 检查 `LOG_DIR` 是否设置与目录可写；容器/k8s 默认只写 stdout；启动失败时看控制台报错（`LOG_LEVEL` / `LOG_MAX_BYTES` / `LOG_BACKUP_COUNT` 非法会直接退出） |
| 日志重复两行访问记录 | 确认启动带 `--no-access-log` 且应用加载了 `logging_conf`；不要手工再挂 uvicorn.access handler |
| 改密后旧页面提示接口 401 | 其他会话已被吊销，重新登录即可 |
| `local-docker` 报宿主机 `127.0.0.1:5432` 已被占用 | 已有一套 PostgreSQL（旧的容器或宿主机/共享实例）→ 用 `MODE=auto`/`remote-sql` 并设置 `MONITORAGENT_DB_HOST/PORT/ROLE/DB/PASSWORD` 指向它，或换 `MONITORAGENT_DB_PORT` |
| `role ... 连不上 ...` | role 已存在时脚本不改口令：核对 `MONITORAGENT_DB_PASSWORD` / 主机端口库名；必要时人工 `ALTER ROLE` |
| 建表时报 `column "kernel_branch" does not exist` | 旧版表缺 D11 列，`init-schema.sql` 的索引引用它 → 脚本 auto 已按“先迁移补列再建表”处理；手工执行时也须同顺序 |
| `source_kind CHECK 仍不含 console` | 已有表约束不会被 `CREATE TABLE IF NOT EXISTS` 修补 → `MONITORAGENT_DB_REPAIR_CHECK=yes` 放宽约束（不改行） |
| 有数据时迁移被拒（退出码 1） | migrate 会 DROP 旧列并重建视图 → 确认无妨后加 `MONITORAGENT_DB_ALLOW_DATA=yes` |
| 容器在但想改端口/配置 | `RECREATE_CONTAINER=yes` 删容器并用同一数据卷重建（数据不丢） |
| 设置 `STORAGE_BACKEND=api` 报 `StorageError` | 当前运行环境缺上游 `src.storage` 包；默认请用 `direct`，接口访问需先提供上游包并验证 |
| Job 日志接口 404 | 该 build 没有 `console` 快照属正常降级；镜像/k8s 环境还没挂保留对象卷（见 §5 已知限制） |
| 两套演示数据互相覆盖异常 | 保留对象被另一套 seed 覆盖：确认灌数时 `DATABASE_URL` 与 `DEMO_BLOB_DIR` 成对设置 |
| 停服务把当前 shell 也杀了 | 别用 `pkill -f uvicorn`，用 `bash deploy/stop-app.sh` |
| 改了 CSS/JS 浏览器仍是旧样式 | 静态资源版本号取 css/js 最新 mtime → 重启服务，必要时强制刷新 |
