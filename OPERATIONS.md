# monitorAgentDashboard 部署与运维操作文档

本文档说明工程目录结构及各文件作用、三种部署方式（本地开发 / 服务器单机 / k8s 镜像）、
环境变量、自检与常见排障。功能说明见 `README.md` / `README.zh-CN.md`；
架构、数据库口径与决定记录（D1–D14）独立于仓库维护（不随仓库分发）。

---

## 1. 目录结构与作用

```
.
├── Dockerfile                  应用镜像（python:3.12-slim；只拷 src/ 与 requirements.txt；
│                               非 root uid 10001；监听 8767）
├── .dockerignore / .gitignore  镜像排除项 / 版本库排除项（secrets、var/、.venv 等）
├── requirements.txt            Python 依赖
├── README.md / README.zh-CN.md 功能、快速开始、配置与自检
├── OPERATIONS.md               本文件：部署与运维操作文档
├── deploy/
│   ├── start-db.sh             本地开发：docker 起 monitoragent-postgres
│   │                           （空数据卷首次启动才自动执行 init SQL）
│   ├── stop-db.sh              停容器；--purge 删除容器与数据卷
│   ├── deploy_db.sh            服务器侧数据库部署脚本（实例 / 结构 / 数据三层，
│   │                           MODE=auto（默认）/ local-docker / remote-sql / status / dry-run）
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
│   ├── seed_users.py           演示账号（幂等）
│   ├── check_storage.py        访问层自检（18 项，自带临时数据清理）
│   └── smoke_routes.py         全路由冒烟（78 项，需服务在跑，自带清理）
├── src/
│   ├── access/                 访问层接缝（D12）：interface + direct（SQLAlchemy 直连）
│   │                           + api（上游 StorageAPI）+ config（环境变量）
│   ├── app/                    FastAPI 应用：main（路由）、reads（页面载荷装配）、
│   │                           aggregation（聚合口径与按天缓存）、auth、i18n
│   ├── static/                 CSS（css/base.css）/ JS（js/app.js）
│   └── templates/              Jinja2 模板（页面 + 宏/页头/Job 卡片段）
├── tests/README.md             自检与测试说明（单元测试预留）
└── var/demo-blobs/             演示保留对象（console / artifact 正文；由 seed 生成，
                                不入库，可用 DEMO_BLOB_DIR 改址）
```

部署职责分三层，别混：

| 职责 | 归谁 |
| --- | --- |
| 起数据库实例 | `deploy/start-db.sh`（本地开发）/ `deploy/deploy_db.sh`（服务器单机，docker 或已有实例）/ `deploy/deploy_image.sh SETUP=1`（k8s 共享库上建 role/库） |
| 建表 / 视图 / 迁移 | `deploy/init-schema.sql`、`deploy/init-extra.sql`、`deploy/migrate-*.sql`（全部幂等） |
| 灌演示数据 | `scripts/seed_full.py` / `scripts/seed_demo.py` / `scripts/seed_users.py`（只有演示环境该跑） |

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

# 3. （可选）灌演示数据与演示账号
.venv/bin/python scripts/seed_full.py --force   # 或 scripts/seed_demo.py --force
.venv/bin/python scripts/seed_users.py

# 4. 启动服务（端口 8767）
.venv/bin/uvicorn src.app.main:app --host 127.0.0.1 --port 8767
```

- 浏览器打开 <http://127.0.0.1:8767>；演示账号：`amd / admin123`（管理员，`review` + `manage_users`）、
  `张三 / test123`、`李四 / test123`（`review`）。
- 停库：`./deploy/stop-db.sh`（数据保留）；彻底清理：`./deploy/stop-db.sh --purge`。
- 停服务：别用 `pkill -f uvicorn`（会把执行它的 shell 一起杀掉），按端口取 pid：
  `ss -tlnp | grep ':8767' | grep -oP 'pid=\K[0-9]+' | xargs -r kill`。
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
.venv/bin/uvicorn src.app.main:app --host 127.0.0.1 --port 8767
```

容器化运行：镜像内工作目录 `/app`，入口 `uvicorn src.app.main:app --host 0.0.0.0 --port 8767`，
非 root uid 10001；`DATABASE_URL` 等用 `-e` 注入（k8s 清单即如此，见 `deploy/k8s/20-dashboard.yaml`）。

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `STORAGE_BACKEND` | `direct` | `direct` = SQLAlchemy 直连；`api` = 上游 StorageAPI |
| `DATABASE_URL` | `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent` | 应用连接串；本地开发默认值；连已有库/共享库时覆盖它 |
| `TRIGGER_JOB_NAMES` | 空 | Trigger job 名清单（逗号分隔）；`trigger_run_id` 字段可用时优先用它识别 |
| `DEMO_BLOB_DIR` | `var/demo-blobs` | 演示保留对象目录（console / artifact 正文）；seed 与读取层共用同一锚点，目录不入库 |

健康检查：`GET /healthz` 返回 `{"ok":true,"backend":…}`。常用页面路由见 `README.md`
（概览 `/`、批次 `/run/{id}`、矩阵 `/run/{id}/matrix`、异常汇总 `/run/{id}/issues`、
用例详情 `/run/{id}/case/{suite}/{case}/{asic}`、用户管理 `/admin/users`、`/login`）。

---

## 7. 数据与自检

```bash
# 演示数据（相对“今天”重灌；会清掉手工审查与保留对象）
.venv/bin/python scripts/seed_full.py --force   # 全规模
.venv/bin/python scripts/seed_demo.py --force   # 紧凑演示（会清掉 seed_full 的数据）
.venv/bin/python scripts/seed_users.py          # 演示账号（幂等）

# 改动后必跑
.venv/bin/python scripts/check_storage.py       # 18 项 StorageAPI 口径检查（访问层）
.venv/bin/python scripts/smoke_routes.py        # 78 项全路由冒烟（需服务在跑 8767）
```

- 两套演示数据的保留对象分前缀存放：`seed_full` 写 `builds/<job>/<number>/…`，
  `seed_demo` 写 `demo-compact/builds/<job>/<number>/…`；`--force` 只清自己那份前缀。
- **临时库验证灌数脚本**：必须同时换 `DATABASE_URL` 与 `DEMO_BLOB_DIR`
  （只换库不换 blob 目录会覆盖默认演示数据的保留对象）。
- 可自查保留对象一致性：把 `jenkins_source_snapshots.blob_uri / original_bytes` 与
  磁盘文件 `stat -c %s` 逐个比对，不一致说明灌数出过事。

---

## 8. 常见问题排查

| 现象 | 原因与处理 |
| --- | --- |
| `local-docker` 报宿主机 `127.0.0.1:5432` 已被占用 | 已有一套 PostgreSQL（旧的容器或宿主机/共享实例）→ 用 `MODE=auto`/`remote-sql` 并设置 `MONITORAGENT_DB_HOST/PORT/ROLE/DB/PASSWORD` 指向它，或换 `MONITORAGENT_DB_PORT` |
| `role ... 连不上 ...` | role 已存在时脚本不改口令：核对 `MONITORAGENT_DB_PASSWORD` / 主机端口库名；必要时人工 `ALTER ROLE` |
| 建表时报 `column "kernel_branch" does not exist` | 旧版表缺 D11 列，`init-schema.sql` 的索引引用它 → 脚本 auto 已按“先迁移补列再建表”处理；手工执行时也须同顺序 |
| `source_kind CHECK 仍不含 console` | 已有表约束不会被 `CREATE TABLE IF NOT EXISTS` 修补 → `MONITORAGENT_DB_REPAIR_CHECK=yes` 放宽约束（不改行） |
| 有数据时迁移被拒（退出码 1） | migrate 会 DROP 旧列并重建视图 → 确认无妨后加 `MONITORAGENT_DB_ALLOW_DATA=yes` |
| 容器在但想改端口/配置 | `RECREATE_CONTAINER=yes` 删容器并用同一数据卷重建（数据不丢） |
| Job 日志接口 404 | 该 build 没有 `console` 快照属正常降级；镜像/k8s 环境还没挂保留对象卷（见 §5 已知限制） |
| 两套演示数据互相覆盖异常 | 保留对象被另一套 seed 覆盖：确认灌数时 `DATABASE_URL` 与 `DEMO_BLOB_DIR` 成对设置 |
| 停服务把当前 shell 也杀了 | 别用 `pkill -f uvicorn`，按 §3 的端口 pid 方式停 |
| 改了 CSS/JS 浏览器仍是旧样式 | 静态资源版本号取 css/js 最新 mtime → 重启服务，必要时强制刷新 |
