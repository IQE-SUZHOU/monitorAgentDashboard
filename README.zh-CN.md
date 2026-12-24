# monitorAgentDashboard

[English](README.md) | **中文**

Monitoring Agent 测试看板：把 Jenkins 自动测试结果 → AI 分析 → 人工审查 → 看板展示
串成一条链路，供团队每日查看各测试分支的失败分布、批次进展与失败详情。

当前为内部开发阶段，**未授予开源许可**（保留所有权利）。

## 功能

- **每日概览**：日期 / 分支 / 业务版本筛选 + 快捷 chips；可展开分支卡（结论徽章 +
  Trigger 汇总表）；近 14 天失败热图（ASIC/OS 双维切换、今天蓝框、色阶分级），
  点格子打开当日该平台失败清单抽屉
- **批次概览 / 测试矩阵 / 异常汇总**：下游 Job 进度、用例×平台矩阵（含整格人工审查
  快捷操作）、失败与 Job 异常、报告缺失汇总；Job 卡与异常卡可打开 **Job 级 Jenkins
  控制台日志**（右侧抽屉，带行号，来自 `console` 源快照）
- **失败详情**：失败摘要、Agent 分析、执行信息、人工审查（确认通过 / 确认不通过 /
  回退到机器结果，append-only 追加历史）；证据标签（junit / consoleText / dmesg.txt /
  rocm-smi.txt）由真实源快照与分析引用生成，**没有快照就不显示**
- **用户与权限**：空库只创建一个默认管理员（`adm / admin123`），其余账号由管理员在
  用户管理页创建；用户名只允许英文和数字；管理员可添加任意用户组（任意权限组合）的
  用户、调整用户组权限、删除账号、为忘记密码的用户重置密码；所有用户（含管理员）
  可在「修改密码」页修改本人密码（改密会吊销该账号其他会话）；非管理员界面只有
  修改密码与退出登录，没有用户管理入口
- **运行日志**：控制台 + 可选按大小轮转文件（`LOG_DIR` / `LOG_LEVEL` /
  `LOG_MAX_BYTES` / `LOG_BACKUP_COUNT`）；HTTP 访问日志跳过静态资源与 `/healthz`
- **中英切换**：cookie 记忆，UI 标签全量翻译（数据叙述保持中文源语言）
- **全局搜索**：固定在顶栏屏幕水平中央，支持用例 / 分支 / commit / 构建号 / 报错文本

生效结果口径：`effective_result = COALESCE(最新人工审查结果, 机器结果)`；
失败计数为配置口径（每 suite×case×asic 最新执行），重跑不重复计数，人工放行不计入。
完整功能操作说明见 [USAGE.md](USAGE.md)。

## 技术栈

- 后端：Python 3.12 / FastAPI + Jinja2 服务端渲染（少量 JS 调 JSON 接口）
- 数据库：PostgreSQL 16（本地 Docker / 已有 PostgreSQL 实例 / k8s 共享库），
  schema 依据项目《Database Design》文档
- 访问层双后端：`STORAGE_BACKEND=direct`（SQLAlchemy + psycopg3 直连，默认、已可用）/
  `api`（上游 StorageAPI 适配器已写在代码中，依赖上游 `src.storage` 包，当前仓库未包含，
  需上游运行环境联合验证）

## 部署说明

部署分数据库与应用两部分；详细操作、安全闸门、排障见 [OPERATIONS.md](OPERATIONS.md)。

### 本地开发 / 演示

依赖：Python 3.12+、Docker。

```bash
# 1. 启动本地 PostgreSQL（空数据卷首次启动自动建表，幂等）
./deploy/start-db.sh

# 2. Python 环境
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3.（可选）灌演示数据
.venv/bin/python scripts/seed_full.py --force   # 全规模 mock：Trigger/执行/分析/审查
.venv/bin/python scripts/seed_users.py          # 空库时创建默认管理员（应用启动也会自动执行）

# 4. 启动服务（脚本默认监听 0.0.0.0:8767，日志写 var/log/app.log）
bash deploy/start-app.sh
# 只给本机访问：APP_HOST=127.0.0.1 bash deploy/start-app.sh
```

浏览器打开 `http://127.0.0.1:8767`（同一台机器）或 `http://服务器IP:8767`（其他机器）。
**默认账号只有唯一管理员 `adm / admin123`**；其余账号由管理员登录后在「用户管理」创建，
首次登录后请立即修改默认密码。

停止服务：`bash deploy/stop-app.sh`；停止数据库：`./deploy/stop-db.sh`；
彻底清理（删数据卷）：`./deploy/stop-db.sh --purge`。

### 服务器单机部署（数据库可能是 docker 自建或已构建好）

`deploy/deploy_db.sh` 默认 `MODE=auto` 自动判定数据库来源并幂等补表，写库需要
`CONFIRM=yes` 与 `MONITORAGENT_DB_PASSWORD`：

```bash
# 看计划（只读）
MODE=dry-run bash deploy/deploy_db.sh

# docker 自建或已有实例：auto 自动选路，先盘点再建缺失表，已有数据不灌 mock
MONITORAGENT_DB_PASSWORD='你的库密码' CONFIRM=yes bash deploy/deploy_db.sh

# 指向已构建好的 PostgreSQL（role 与库已就绪）
MONITORAGENT_DB_PASSWORD='你的库密码' CONFIRM=yes \
  MONITORAGENT_DB_HOST=10.0.0.20 MONITORAGENT_DB_PORT=5432 \
  MONITORAGENT_DB_ROLE=monitoragent MONITORAGENT_DB=monitoragent \
  bash deploy/deploy_db.sh

# 应用启动（对外暴露用默认 0.0.0.0，必要时改 APP_PORT）
APP_HOST=0.0.0.0 APP_PORT=8767 bash deploy/start-app.sh
```

- **端口**：应用默认监听 `0.0.0.0:8767`。端口被占用时脚本直接报错退出，不会自动换端口；
  可用 `ss -ltnp 'sport = :8767'` 检查占用，用 `APP_PORT=其他端口` 指定。
- **对外访问**：IP 不能写 `127.0.0.1`——其他机器访问时要用**服务器对外 IP / 内网网卡 IP**
  （用 `hostname -I` 或 `ip addr` 查），并确认主机防火墙与云安全组已放行该端口
  （例如 `sudo ufw allow 8767/tcp` 或
  `sudo firewall-cmd --add-port=8767/tcp --permanent && sudo firewall-cmd --reload`）。
  数据库默认只绑定 `127.0.0.1:5432`，不建议对外暴露。
- **k8s 集群**：`deploy/build_image.sh` 构建并推 Harbor，`deploy/deploy_image.sh` 部署到
  `monitor-agent` 命名空间，Service 为 NodePort（默认 `30105`，范围 30000–32767），
  通过任意节点 IP:30105 访问；Jenkins 两个任务脚本在 `deploy/jenkins/`。详见
  [OPERATIONS.md](OPERATIONS.md) §5。

### 数据库直连与接口访问

- **直连（已做好，默认）**：`STORAGE_BACKEND=direct`，配置 `DATABASE_URL` 即可，例如
  `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent`
  （或显式 `postgresql+psycopg://...`）。用户/用户组/会话始终走 `DATABASE_URL` 直连。
  连远程/已有 PostgreSQL 时把主机、端口、口令换成实际值，并确保应用主机能访问数据库端口。
- **接口访问（代码已预留，未验证）**：`STORAGE_BACKEND=api` 使用 `ApiBackend`，依赖上游
  `src.storage` 包（StorageAPI / session_scope / models）；当前仓库不包含该包，启用时会抛
  `StorageError` 提示缺少上游 StorageAPI。需要接口访问时须先在运行环境提供上游包并联合验证。

### 运行日志

应用输出同时写 stdout；设置 `LOG_DIR` 时写 `<LOG_DIR>/app.log` 并按大小轮转
（`scripts/start-app.sh` 默认 `LOG_DIR=var/log`）。容器/k8s 默认不设 `LOG_DIR`，由平台收集 stdout。
HTTP 访问日志由应用中间件输出（跳过 `/static/` 与 `/healthz`，不记录请求体与密码）。

## 配置（环境变量）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `STORAGE_BACKEND` | `direct` | `direct` = SQLAlchemy 直连；`api` = 上游 StorageAPI（未验证） |
| `DATABASE_URL` | `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent` | 应用与鉴权连接串；本地 Docker PG 开发默认值 |
| `TRIGGER_JOB_NAMES` | 空 | 逗号分隔的 Trigger job 名；`trigger_run_id` 字段可用时优先用它识别 |
| `DEMO_BLOB_DIR` | `var/demo-blobs` | 演示保留对象目录（console / artifact 正文，不入库） |
| `APP_HOST` | `0.0.0.0` | `deploy/start-app.sh` 监听地址；只给本机用设 `127.0.0.1` |
| `APP_PORT` | `8767` | `deploy/start-app.sh` 监听端口；被占用直接报错退出 |
| `LOG_LEVEL` | `INFO` | `DEBUG / INFO / WARNING / ERROR / CRITICAL` |
| `LOG_DIR` | 空（仅控制台） | 写轮转日志文件的目录；`start-app.sh` 默认 `var/log` |
| `LOG_MAX_BYTES` | `10485760` | 单日志文件上限（字节） |
| `LOG_BACKUP_COUNT` | `5` | 轮转历史文件保留数 |

## 自检

```bash
.venv/bin/python scripts/check_storage.py   # 18 项：写入→视图生效结果→读取链路→证据快照→清理

# 全路由冒烟（129 项，需服务在跑与演示数据）：鉴权 / 页面路由 / JSON 接口 /
# 中英渲染 / 前端契约 / 审查闭环 / 用户管理与密码闭环；写库记录收尾自动清理
.venv/bin/python scripts/smoke_routes.py
```

## 目录结构

```
deploy/    数据库脚本（init-schema/init-extra/迁移）、启停脚本（start/stop-db、start/stop-app）、
           镜像构建/部署脚本（build_image/deploy_image）与 Jenkins 任务
scripts/   演示数据灌入（seed_demo/seed_full/seed_users）、存储自检与全路由冒烟
src/
  access/  访问层：StorageBackend 接口 + direct/api 两实现 + 配置
  app/     FastAPI 应用：路由、聚合口径、读取载荷、认证、i18n、日志配置（logging_conf）
  static/  CSS / JS
  templates/ Jinja2 模板（含修改密码页、用户管理页）
var/       运行时数据：演示保留对象（由 seed 生成，不入库）与默认日志目录 var/log
tests/     预留单元测试（自检见 scripts/check_storage.py 与 scripts/smoke_routes.py）
```

## 文档

- [USAGE.md](USAGE.md)：详细功能与使用说明（账号权限、各页面操作、数据口径、日志、接口速查）
- [OPERATIONS.md](OPERATIONS.md)：部署与运维操作文档（数据库部署方式、自动化部署脚本、
  端口与对外访问、日志管理、配置与排障）
- 项目文档独立于仓库维护（不随仓库分发）：
  - `monitorAgentDashboard-项目实现架构.md`（实现架构、D1–D14 决定、实施进度）
  - `Database Design.md` / `Database Design-中文版.md`（数据库设计，以此为准）
  - `MonitorAgent 业务需求-中文版.md` / `MonitorAgent Business Requirements.md`
  - `Database接口说明.md`
  - `MonitorAgent数据库评估-结论与决定.md`
