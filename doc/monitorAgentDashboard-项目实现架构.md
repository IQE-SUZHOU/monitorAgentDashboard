# monitorAgentDashboard 项目实现架构

> 版本：V1.0（2026-12-22）
> 性质：正式版本的实现架构文档。综合上游《MonitorAgent Business Requirements》《Database Design》（数据库设计以此为准）《Database接口说明》与评估阶段全部已拍板决定（D1–D14，见 `doc/MonitorAgent数据库评估-结论与决定.md`）。
> 关系：预览版 `monitoragent-dashboard-preview` 保留不动，仅作功能与交互参考；本文档描述正式版本 `monitorAgentDashboard` 的实现方案。

---

## 1. 项目定位

为 IQE 每日 CI 巡检（RSL Daily CI）提供正式版本的 MonitorAgent Dashboard：

- **上游（A 团队 / LAI-A）**：Jenkins 采集、Agent 失败分析、数据入库（通过统一 schema 与 StorageAPI 交付数据）。
- **我方（C 团队）**：Dashboard 呈现、筛选、证据导航、人工审查写入、用户管理。
- 数据链路：**自动测试结果 → AI 分析 → 人工审查 → Dashboard 展示**，关联核心 `jenkins_case_executions.case_execution_id`。

MVP 范围（对齐上游业务需求 §3.1/§4）：多分支监控展示、Trigger/Job/用例层级钻取、失败详情与 Agent 分析展示、人工审查、基础统计。Known Issue 匹配、回归识别（V1.1）、智能复核建议（V2.0）不在本期。

## 2. 输入文档（均备份于 `doc/`）

| 文档 | 作用 |
|---|---|
| MonitorAgent Business Requirements.md / 中文版 | 上游业务需求 V1.0：范围、版本规划、验收标准 |
| Database Design.md / Database Design-中文版.md | 统一数据库 schema（13 表/视图）——**数据库设计文档以此两份为准**（旧《Monitoring Agent Database Design》系列已于 2026-12-22 移除） |
| Database接口说明.md | 上游 `src/storage` StorageAPI 用法（PostgreSQL + SQLAlchemy） |
| MonitorAgent数据库评估-结论与决定.md | 评估结论 + 决定 D1–D14 + 实现要点 |
| 设计文档.md / 接口说明.md / 操作说明.md | 预览版功能参考（交互形态、页面结构、接口契约） |

## 3. 总体架构

```
┌─────────────────────────────────────────────────────────────┐
│ Jenkins（上游，唯一真实数据来源；采集由 A 团队负责）            │
└──────────────────────────┬──────────────────────────────────┘
                           │ A 团队采集器写入
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ PostgreSQL（Docker 容器部署，本地开发用）                      │
│   上游统一 schema：13 表/视图（jenkins_* / agent_analysis_*  │
│     / manual_review_* / issue_categories / v_dashboard_*）   │
│   + D11 自定义字段（branch/commit_sha/biz_version/trigger_run_id）│
│   + 我方额外表：用户管理（user_groups / users / sessions）     │
└──────────────────────────┬──────────────────────────────────┘
                           │ 访问层接缝（D12）
                           │   STORAGE_BACKEND=api → 上游 StorageAPI
                           │   STORAGE_BACKEND=direct → SQLAlchemy 直连（backup）
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 后端 FastAPI（D13）                                          │
│   src/storage/  访问层（api_impl / direct_impl + 接缝接口）    │
│   src/app/      路由、页面渲染、JSON 交互接口、鉴权            │
│   聚合读取层：格子聚合、状态映射、按天缓存                     │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTML（Jinja2 服务端渲染）+ JSON（交互）
                           ▼
┌─────────────────────────────────────────────────────────────┐
│ 前端 Jinja2 模板 + 少量 JS（D13）                             │
│   页面主体服务端渲染；审查提交/矩阵按钮/热图钻取走 JSON 接口    │
│   i18n 在模板/请求层处理                                      │
└─────────────────────────────────────────────────────────────┘
```

## 4. 技术栈（D13 / D14）

| 项 | 选择 | 说明 |
|---|---|---|
| 后端 | FastAPI + uvicorn | 同步接口放线程池，兼容上游同步 StorageAPI |
| 前端渲染 | Jinja2 模板（服务端渲染） | 每页只查所需数据，配合范围查询；废弃预览版"全量 bootstrap + SPA" |
| 交互 | 少量原生 JS | 审查提交、矩阵快捷按钮、热图抽屉等动态动作调 JSON 接口 |
| 数据库 | PostgreSQL（D14 已确认） | Docker 容器部署，开发完成后可整体删除 |
| ORM/驱动 | SQLAlchemy + psycopg | 与上游 StorageAPI 同风格；直连 backup 用 |
| i18n | 模板/请求层处理 | 中英切换（预览版为 DOM 文本替换，机制改造） |

## 5. 数据库设计

### 5.1 上游统一 schema（13 表/视图，A 团队维护）

| 表/视图 | 用途 | 本项目读写 |
|---|---|---|
| jenkins_instances | Jenkins 实例注册 | 读 |
| jenkins_jobs | Job 源注册 | 读 |
| jenkins_builds | 构建当前投影 | 读 |
| jenkins_build_causes | 构建原因（Trigger→下游关系来源） | 读 |
| jenkins_fetch_runs | 采集批次 | 读 |
| jenkins_source_snapshots | 不可变源观察 | 读 |
| jenkins_case_executions | 用例执行（关联核心） | 读 |
| jenkins_environment_snapshots | 环境投影（asic/os/sku/device） | 读 |
| jenkins_resource_observations | 可达性观察 | 读 |
| agent_analysis_results | Agent 分析（JOB/TESTCASE 级） | 读 |
| manual_review_results | 人工审查（append-only） | **写**（追加）+ 读 |
| issue_categories | 问题分类字典 | 读 |
| v_dashboard_case_results | Dashboard 只读视图 | 读 |

### 5.2 D11 自定义字段（jenkins_builds 上；字段名上游 2026-12-22 已定）

| 字段 | 类型 | 说明 |
|---|---|---|
| kernel_branch | TEXT | 分支（原自定义名 branch） |
| kernel_osdb_build_id | INTEGER | 业务版本 / OSDB 构建号（原自定义名 biz_version） |
| kernel_commit_id | TEXT | commit（原自定义名 commit_sha） |
| trigger_run_id | INTEGER（可空） | 所属 Trigger 的 build_id（我方扩展，保留） |

批次属性填充口径：**写入方把该批次的 kernel 信息冗余填到每个 build 行**（不只 Trigger 行）。
原因：执行记录挂在下游 build 上，视图 `v_dashboard_case_results` 关联的是执行所属 build；
若只有 Trigger 行有值，视图里这三列将永远为 NULL，与上游"view 里可直接查询"的意图矛盾。
索引 `(kernel_branch, kernel_osdb_build_id)`、`(kernel_commit_id)` 供搜索。
字段名集中在映射层；字段缺失兜底读 `parameters_json`。类型为本项目本地 schema 先行定义
（上游附件原文未含这三字段表格行，依据口头确认），待上游文档正式版核对。

### 5.3 我方额外表：用户管理（我方建表维护，`init-extra.sql`）

沿用预览版 `backend/auth.py` 的成熟设计，迁移到 PG：

| 表 | 字段（PG 类型） | 说明 |
|---|---|---|
| user_groups | id SERIAL PK; name TEXT UNIQUE; perms JSONB/TEXT 默认 `[]` | 用户组与权限 |
| users | id SERIAL PK; username TEXT UNIQUE; pw_hash TEXT; group_id INT FK→user_groups; created_at TIMESTAMPTZ | 用户 |
| sessions | token_hash TEXT PK; user_id INT FK→users; created_at; expires_at TIMESTAMPTZ | 服务端会话 |

机制（照搬预览版验证过的实现）：
- 密码：pbkdf2-hmac-sha256 + 随机盐，格式 `pbkdf2_sha256$iter$salt$hash`，不存明文；
- 会话：服务端 sessions 表，cookie 只放 token（HttpOnly、SameSite=Lax），退出吊销，活跃滑动续期（7 天）；
- 权限项：`review`（提交人工审查）、`manage_users`（用户/组/权限管理）；写侧接口服务端校验；
- 防锁死：不能移除自己所在组的管理权限；不能删除当前登录账号。

### 5.4 known_issues（上游提供，本期不建表）

- Known Issue 数据与匹配由**上游在 V1.1 提供**（Azure 集成，业务需求 §6.9），不在 MVP 交付范围；
- 我方**不建 known_issues 表**（修正评估阶段 D10 中"我方补表"的设想）；
- Dashboard 的 Known Issue 展示区域（失败详情匹配卡、列表徽章）**保留占位，显示"暂未接入"**；
- 上游 V1.1 交付后，按上游提供的数据形态接入，不阻塞本期。

## 6. 数据访问层（D12）

```
src/access/           ← 注意：包名用 access 不用 storage，避免与上游统一包
                        src.storage 同名冲突（上游实现位置就是 src/storage）
├── interface.py      ← 接缝接口：本项目唯一依赖的查询函数签名
├── api_impl.py       ← 实现一：上游 StorageAPI（主）；上游 API 未覆盖的
                        能力（D11 字段/日期/模糊搜索）以 Session SQL 回退
├── direct_impl.py    ← 实现二：SQLAlchemy + psycopg 直连（backup），表结构
                        从数据库反射，不重复维护 DDL
├── config.py         ← STORAGE_BACKEND=api|direct 切换（环境变量）
└── __init__.py       ← get_backend() 工厂
```

要求：
- 业务代码只依赖 `interface.py` 的函数签名，切换实现不改业务代码；
- 两实现的**聚合口径与字段口径必须一致**（尤其"取最新审查/分析"：审查按 `reviewed_at DESC, review_id DESC`，分析按 `analysis_version DESC`）；
- 直连实现建表沿用上游统一 schema（+ D11 字段），保证结构同源；
- `manual_review_results` / `jenkins_resource_observations` 只追加，不用 update/delete；视图只读；
- 主用 API 的场景：正常开发运行；直连的场景：StorageAPI 不可用 / 依赖装不上 / 临时排障查数。

## 7. 后端设计（FastAPI）

### 7.1 页面路由（Jinja2 服务端渲染）

| 路由 | 页面 | 数据来源 |
|---|---|---|
| `GET /` | 每日概览（日期/分支筛选、分支卡、近 14 天热图） | 按天聚合查询 |
| `GET /run/{build_id}` | 批次概览（Trigger fan-out、状态卡、采集信息） | build + causes + 聚合 |
| `GET /run/{build_id}/matrix` | 测试矩阵 | 该批次执行记录聚合 |
| `GET /run/{build_id}/issues` | 异常汇总（用例失败/Job 异常/报告缺失） | 聚合 + 审查生效结果 |
| `GET /run/{build_id}/case/{...}` | 失败详情（Agent 分析、审查卡、证据） | case_execution + 分析 + 审查 |
| `GET /admin/users` | 用户管理（需 manage_users 权限） | 我方用户表 |
| `GET /login` `POST /login` `/logout` | 登录态 | 我方 sessions 表 |

### 7.2 JSON 交互接口（少量 JS 调用）

| 接口 | 用途 |
|---|---|
| `POST /api/reviews` | 提交人工审查（执行级绑定；放行展开策略见 D8；回退=追加 NULL 结果记录，D7） |
| `GET /api/search` | 全局搜索（含 D11 字段列查询） |
| `GET /api/log` | 日志查看（摘录 + blob 引用） |
| `POST /api/admin/users` 等 | 用户管理写操作 |

### 7.3 聚合读取层（D2 / D9）

- **格子聚合**：用例×平台组合由执行记录现算（取最新、重跑去重、审查放行不计失败）；不建 cells 表；
- **状态映射**：原始值（PASSED/FAILED、is_building、快照可用性）→ 界面状态 pass/fail/running/skip/missing；**notrun 已砍掉（D9）**，矩阵只显示实际跑过的组合；
- **missing 判定**：构建已完成 + 无 junit 报告快照（构建级事实判断，不依赖计划清单）；
- **按天缓存**：聚合结果按"天"缓存，采集写入与审查写入两个入口各刷各的那天；低频钻取（弹窗、历史）直接查库；
- **范围查询**：废的全量 bootstrap；每页按日期/分支/批次范围取数。

## 8. 前端设计（Jinja2 + 少量 JS）

页面结构与交互形态**对齐预览版已验证的功能清单**（设计文档 §4）：每日概览、批次概览（fan-out 图）、测试矩阵（Suite 展开、环境 chips、重跑 chips）、执行弹窗、用例历史、失败详情、热图钻取抽屉、全局搜索、中英切换。

差异点（相对预览版）：
- SPA 渲染 → 服务端渲染，hash 路由 → 真实 URL；
- `exec_sig` / 待重新审查机制**废弃**（D5）：审查绑定执行记录，重跑即新记录无审查，自然显示机器结果；
- 审查交互：矩阵格 ✓/✕/回退按钮 → JSON 接口；放行展开策略由我方实现层定（D8）；
- Known Issue 区域占位"暂未接入"（§5.4）；
- 去掉 notrun 状态（D9）。

## 9. 关键机制汇总

| 机制 | 方案 | 依据 |
|---|---|---|
| Trigger 批次 | 不建批次表；Trigger=一条 pipeline，下游关系从 `jenkins_build_causes.upstream_build_id` 推；批次属性（kernel_branch/kernel_osdb_build_id/kernel_commit_id）冗余填充到批次内每个 build 行（D11 字段，视图执行行可直接查询） | D1/D11 |
| 矩阵聚合格 | 读取层现算 + 按天缓存 | D2 |
| 人工审查 | 绑定单条执行；append-only；生效结果=视图 `effective_result`（COALESCE 最新审查与机器结果）；机器结果永不覆盖 | D3/D4/D6 |
| 一键回退 | 追加 `reviewed_result=NULL` 审查记录（含 reviewer/时间/原因），回退本身留痕 | D7 |
| 重跑 | 无"待重新审查"机制；新执行无审查即显示机器结果 | D5 |
| notrun | 砍掉；missing 用"构建完成+无 junit 快照"判定 | D9 |
| Known Issue | 上游 V1.1 提供；本期占位 | D10/§5.4 |
| 数据库访问 | StorageAPI 主 + SQLAlchemy 直连 backup，配置切换 | D12/D14 |
| 技术栈 | FastAPI + Jinja2 + PG（Docker） | D13/D14 |

## 10. 部署方案

### 10.1 目录结构

```
monitorAgentDashboard/
├── doc/                        ← 全套文档（与预览版 doc/ 同源）
├── .venv/                      ← Python 虚拟环境（fastapi/uvicorn/jinja2/sqlalchemy/psycopg）
├── requirements.txt            ← 依赖清单
├── src/
│   ├── access/                 ← 访问层接缝（interface / api_impl / direct_impl / config）
│   ├── app/                    ← FastAPI：路由、鉴权、聚合读取层
│   ├── templates/              ← Jinja2 模板
│   └── static/                 ← 少量 JS/CSS
├── deploy/
│   ├── start-db.sh             ← 一键起库（纯 docker 命令，本机无 compose 插件）
│   ├── stop-db.sh              ← 停止；--purge 删容器+数据卷（开发完彻底清理）
│   ├── init-schema.sql         ← 上游统一 schema + D11 字段（上游/DBA 侧口径）
│   └── init-extra.sql          ← 我方额外表：用户管理三表（我方执行）
├── scripts/
│   └── check_storage.py        ← 访问层自检（灌临时数据→逐方法验证→清理）
└── tests/
```

### 10.2 部署脚本边界（重要）

| 脚本 | 内容 | 执行方 |
|---|---|---|
| init-schema.sql | 上游 13 表/视图 + D11 字段（PG 方言：UUID、TIMESTAMPTZ、JSONB） | 上游 / DBA |
| init-extra.sql | **我方建表维护的表：user_groups / users / sessions**（幂等，IF NOT EXISTS） | **我方** |

两个脚本分开、各自幂等：上游 schema 变更与我方扩展互不影响。known_issues **不在我方脚本中**（上游 V1.1 提供）。

### 10.3 Docker 数据库管理

- 单容器 PG 16，数据卷持久化；容器名、端口（默认 5432）、库名、账号全部写在 compose 文件；
- `stop-db.sh` 一键清理（容器 + 数据卷），满足"开发完成后删除"的管理需求；
- 应用通过 `DATABASE_URL=postgresql://...` 连接，与上游环境一致。

## 11. 实施路线

| 阶段 | 内容 |
|---|---|
| P1 基础设施 | 建目录、拷文档、docker-compose 起 PG、init-schema.sql + init-extra.sql 建表验证 |
| P2 访问层 | interface.py 接缝 + api_impl（联调上游 StorageAPI）+ direct_impl（直连验证口径一致） |
| P3 后端骨架 | FastAPI + 鉴权（用户管理表迁移）+ 路由框架 + 聚合读取层（格子/状态映射/按天缓存） |
| P4 页面实现 | Jinja2 模板逐页实现（概览→批次→矩阵→失败详情→管理页），交互 JSON 接口 |
| P5 数据联调 | mock 数据灌入（新 schema），预览版功能逐项对齐验证 |
| P6 收尾 | i18n、搜索、缓存失效验证、清理脚本、文档更新 |

## 12. 决定记录（D1–D14 摘要）

| # | 决定 |
|---|---|
| D1 | Trigger 不建批次表，从 causes 推下游关系 |
| D2 | cells 不建表，读取层现算 + 按天缓存 |
| D3 | 审查绑定单条执行记录 |
| D4 | 审查 append-only，改结果=追加新记录 |
| D5 | 废弃"待重新审查"/exec_sig 机制 |
| D6 | 机器结果永不覆盖；生效结果=视图 effective_result |
| D7 | 一键回退=追加 NULL 结果审查记录，留痕 |
| D8 | 放行展开策略由我方实现层自定 |
| D9 | 砍掉 notrun；missing 用构建级事实判定 |
| D10 | Known Issue 本期不做，UI 占位（上游 V1.1 提供，我方不建表） |
| D11 | branch/commit/biz_version 提为一等字段；上游 2026-12-22 定名 kernel_branch/kernel_osdb_build_id/kernel_commit_id，并同步进视图；批次信息冗余填充到每个 build 行 |
| D12 | 数据访问：StorageAPI 主 + 直连 backup，配置切换 |
| D13 | FastAPI + Jinja2 混合渲染 |
| D14 | 数据库 PostgreSQL（Docker 部署） |

详细论证见 `doc/MonitorAgent数据库评估-结论与决定.md`。

---

## 13. 实施进度（随开发更新）

### P1 基础设施 ✅（2026-12-22）
- 目录建立，文档拷入 `doc/`；venv + requirements.txt（fastapi/uvicorn/jinja2/sqlalchemy/psycopg）。
- Docker PG 16 容器 `monitoragent-postgres`（纯 docker 命令，本机无 compose 插件）；
  `deploy/start-db.sh` 起库、`stop-db.sh [--purge]` 停/彻底清理。
- `init-schema.sql`（12 表 + 视图 + D11 字段 + 索引）与 `init-extra.sql`（用户管理三表 + 初始用户组）
  首次启动自动执行；15 表 + 1 视图验证通过。
- 端到端冒烟（事务回滚不留痕）：全链路写入 + 视图生效结果（审查 PASS → 生效 PASS；回退 NULL → 恢复 FAILED）通过。

### P2 访问层 ✅（2026-12-22）
- `src/access/`（包名避开上游 `src.storage`）：interface / api_impl / direct_impl / config / get_backend()。
- 口径约定写入 interface：最新分析/最新审查排序、审查只追加、机器结果不覆盖、UTC 时间。
- api_impl：上游 API 原生能力优先，未覆盖（D11 字段/日期/模糊搜索）以 Session SQL 回退，待上游对齐后替换。
- `scripts/check_storage.py` 17 项自检全过。
- 重要口径修正：**branch/biz_version/日期是 Trigger（批次）属性**，按批次过滤执行记录须
  同时覆盖"直接匹配"与"经 trigger_run_id 归并的下游 build"两条路径（两实现已同步）。

### P3 后端骨架 ✅（2026-12-22）
- `src/app/`：main.py（FastAPI 入口）、auth.py（预览版迁移：pbkdf2/会话/组权限，适配 PG）、
  aggregation.py（状态映射、格子聚合、按天缓存骨架）。
- 模板：base / login / index（概览骨架：近 7 天 Trigger 列表，空库显示空态）。
- 已验证：未登录 307 跳登录；amd 登录（管理员）；概览页渲染；错误密码 401；
  用户管理 API（3 用户 3 组）；审查接口未登录 401。
- 审查接口 `POST /api/reviews`：执行级绑定（D3），reviewed_result=PASS/FAIL/null（回退，D7），
  review/manage_users 权限校验；缓存失效原为 invalidate_all，P6 已收窄为按天（见 P6 进展）。
- 运行方式：`.venv/bin/uvicorn src.app.main:app --host 127.0.0.1 --port 8767`
  （注意：8765 为预览版服务、8766 已被其他进程占用）。
- 已知待办：聚合层 compute_cells 已实现但未接页面数据流（P4）；missing 的构建级判定
  （构建完成+无 junit 快照）在 P4 批次页实现；D8 放行展开策略在 P4 前端交互时定。

### P4 页面实现 ✅（2026-12-22）
- `src/app/reads.py` 数据装配层：批次载荷（fan-out 卡片/格子聚合/报告缺失判定/Job 异常）、
  概览载荷（按天分支卡 + 近 14 天 ASIC 热图，配置口径）、失败详情装配。
- 报告缺失判定落地：构建完成 + 全部采集批次无 available junit 快照（`fetch_runs_for_build`
  为此新增到访问层接口，两实现同步）。
- 页面：`/`（概览+热图）、`/run/{id}`（批次 fan-out）、`/run/{id}/matrix`（矩阵+格级快捷审查按钮）、
  `/run/{id}/issues`（异常汇总三段）、`/run/{id}/case/{suite}/{case}/{asic}`（失败详情：
  执行信息/Agent 分析/人工审查卡+表单/本格执行历史）。
- JSON 接口：`/api/search`（含构建号匹配）、`/api/log`（摘录）、`/api/reviews`（执行级）、
  `/api/reviews/cell`（整格，D8 策略=写满该批次该格全部执行）。
- `scripts/seed_demo.py`：紧凑演示数据（Trigger #2116 + 3 下游 build + 10 执行 + 2 分析，
  含重跑对/报告缺失/Job 异常场景；--force 重建）。
- 验证通过：五个页面渲染正确；审查闭环（整格放行→异常汇总消失→回退→恢复）；
  单执行审查留痕；非法值 400；未登录 401。
- 修复的坑（记录备查）：① 执行挂在下游 build 上，凡按 Trigger 过滤执行/审查的接口
  必须先 `downstream_builds` 展开（case 路由与 cell 审查各修一次）；② 矩阵组装变量遮蔽；
  ③ CellReviewBody 误继承必填 case_execution_id；④ 新版 Starlette TemplateResponse
  签名（request 在首参）。
- 语义确认：详情页默认显示格子**最新**执行；审查绑定具体执行，故旧执行上的审查不会
  出现在最新执行详情页（执行级绑定的预期行为，D3/D5）。

### P4.5 kernel 三字段同步（2026-12-22）
- 上游更新：`jenkins_builds` 新增 kernel_branch / kernel_osdb_build_id / kernel_commit_id，
  视图 `v_dashboard_case_results` 同步暴露三字段（可直接经视图查询）。
- 本地同步：`deploy/init-schema.sql` 更新；迁移脚本 `deploy/migrate-20261222-kernel-fields.sql`
  （DROP 旧列 branch/commit_sha/biz_version → ADD kernel 三列 → 重建索引 →
  DROP + 重建视图；列序变化不能 CREATE OR REPLACE VIEW），已对运行库执行成功。
- 代码同步：访问层（direct/api）、reads、模板、演示数据全部改用新字段名；
  接口参数名 `branch`/`biz_version` 保留不变（是查询入参名，非列名）。
- 填充口径决定：批次 kernel 信息**冗余填充到批次内每个 build 行**（见 §5.2）。
  此前"仅 Trigger 行有值"导致视图执行行三列全 NULL，与"可直接经视图查询"矛盾，已修正。
- 中文备忘 `doc/Database Design-中文版.md` 同步更新（含"附件原文未含三字段表格行、
  类型本地先行定义、待上游正式版核对"的说明）。
- 验证：check_storage 17 项全过；视图 kernel 字段 10/10 行非 NULL；
  概览/批次（/run/17）/矩阵/异常汇总/case 详情/commit 搜索全部渲染正常。
- 备注：演示账号 amd/admin123 等见 `scripts/seed_users.py`；重灌演示数据后无需重灌用户
  （用户表不在 --force 清理范围）。

### P5 完整 mock 数据与功能对齐验证 ✅（2026-12-22）
- `scripts/seed_full.py`：对齐预览版规模的完整演示数据。实测灌入：**Trigger 70 个 /
  下游 build 226 个 / fetch_run 454 个 / 用例执行 5507 条 / TESTCASE 分析 666 条 /
  JOB 分析 18 条 / 人工审查 11 条**（预览版 monitor.db 对照：70/226/6288/10；执行数
  略低是 D9 砍掉 notrun 后"未跑 case 无执行行"的预期差异）。
- 结构映射：预览 run→Trigger build；job 实例→下游 build（双路径 causes）；
  cell/execs→fetch_run（每 build×asic 一个，带环境快照）+ junit 快照 + 执行；
  rawError→TESTCASE 分析（14 种失败原型）；核对结论→审查（整格放行/回退+恢复链/KI 豁免）。
- 场景对齐：featured 批次（commit 35841d3e，build_id 见灌数输出；UNSTABLE×3/环境异常/
  RUNNING/重跑对/整 asic 报告缺失）；失败簇日（dayIdx=6 失败率 0.30，特定 asic×case 0.85）；
  干净分支 release/rocm-6.4；今日 dev/main 运行中 job、feature/xdna 超时中止 job；
  随机 7% 环境异常 / 6% junit 缺失 / 7% case 未跑 / 18% 重跑对 / 4% 跳过。
- **上游语义修正（重要）**：agent_analysis_results 两 scope 的 FK 列互斥——
  TESTCASE 分析 `build_id=NULL`、JOB 分析 `case_execution_id=NULL`（上游文档 Example 明示）。
  此前 seed_demo/check_storage 给 TESTCASE 分析填了 build_id，单分析批次未暴露，
  多失败批次撞 `UNIQUE(build_id, analysis_version)`，已三处一并修正。
- **页面 bug 修复**：case 详情"执行信息"块原用原始表行（无 effective_result/build_id，
  显示"?"），改用视图行；视图（上游口径）不含 execution_started_at，主块开始时间从
  原始执行行补，历史表去掉开始时间列。
- 验证通过：check_storage 17 项；概览（14 天分支卡+热图 83 个非零格，0.1s）；
  featured 批次（5 job 状态齐全、报告缺失/Job 异常段）；失败簇日矩阵（30 fail/67 pass/6 skip）；
  异常汇总含分析摘要；case 详情（分析/审查/历史齐全，生效结果正确）；
  搜索（commit/case 名/分支名）；审查闭环全规模复测（整格放行→生效 PASS→回退→
  落回 FAILED→append-only 留痕 2 条，缓存即时刷新）。
- 文档维护：旧《Monitoring Agent Database Design》系列两份文档已移除，
  数据库设计文档以 `doc/Database Design.md` + `doc/Database Design-中文版.md` 为准；
  架构文档 §2/§5.2 与 init-schema.sql 头部注释同步更新。

### P6 收尾 ✅（2026-12-22）
- ✅ **按天缓存落地 + 审查失效收窄**：`reads.overview_payload` 拆为单日载荷
  `_day_payload`，经 `agg.get_day` 按天缓存（首次 0.20s → 命中 0.01s）；
  两个审查入口改为只失效"该批次所在天"（访问层新增 `case_execution_build_id`：
  执行 → 源快照 → 采集批次 → build，两实现同步；定位不到那天时 invalidate_all 兜底）。
- ✅ **i18n 中英切换（模板/请求层）**：`src/app/i18n.py` 字典（约 110 条 UI 标签，
  中文源语言，未收录回退不伪造）；cookie `ma_lang` + `POST /api/lang` 切换 +
  顶栏 EN/中文 按钮；模板经 `_tpl` 注入 `_()`/`lang`，全部标签包裹；
  `app.js` 客户端文本经 `jt()`（`window.__LANG__` 注入）。口径：只译 UI 标签，
  数据叙述（分析摘要/审查备注/分支名）保持中文；写库内容（审查备注）不随界面语言翻译；
  API error 消息保持中文。六个页面中英渲染均验证通过。
- ✅ **用户管理页面**：`GET /admin/users`（manage_users，无权限 403）+ 补齐写接口
  `PUT /api/admin/users/{id}`（改组/改密码）、`DELETE /api/admin/users/{id}`
  （不能删自己）、`PUT /api/admin/groups/{id}/perms`；auth 层 update/delete 补
  "用户不存在"校验（此前对不存在 uid 静默成功）。全生命周期验证通过
  （建→登录→改组→改密码→旧密码失效→组权限改/恢复→删→会话清除）。
- ✅ **清理脚本盘点**：演示数据清理内置于 `seed_demo.py`/`seed_full.py` 的 `--force`
  （按实例 URL 全量重建，不动用户/会话/分类字典）；数据库清理 `deploy/stop-db.sh --purge`；
  schema 脚本全部 IF NOT EXISTS 幂等。无额外脚本缺口。
- 修复的坑（记录备查）：Jinja 块标签必须 `{% endif %}` 带空格收尾——
  `{% endif}{%` 会被解析成未闭合标签报 `unexpected '}'`（batch.html 曾踩）。

### 概览页对齐预览版 ✅（2026-12-22）
用户反馈正式版概览与预览版显示差距大，按预览版 `web/js/overview.js` 语义重建：
- ✅ **筛选栏**：日期（近 7 天）/分支/业务版本 select（onchange 提交）+ 快捷 chips
  全部/有异常/未完成；筛选走查询参数 SSR 重渲染（`?day&branch&biz&quick`）。
- ✅ **可展开分支卡**：caret ▸ 展开收起、分支名 + 描述（`reads.BRANCH_DESC`）、
  结论徽章（有异常/进行中/未运行/正常）、meta "N 次 Trigger · X 失败用例 · 放行 Y"；
  默认展开第一个分支（对齐预览版）。
- ✅ **Trigger 表**：Trigger 链接（#build_number + job·自建）、触发时间、Commit、
  触发结果徽章、下游进度条（done/total + 运行中）、失败用例（阻塞/放行徽章）、Job 异常。
- ✅ **双维热图**：ASIC/OS chips 切换（默认 ASIC）、14 天列（旧→新）、今天蓝框、
  色阶 heat-0..4（1–2/3–5/6–9/≥10）+ heat-none 未测试 + 运行中脉冲点、图例。
  序列按"分支并集 × 每日"装配，某分支某日无 Trigger 补未测试格，保证列对齐。
- ✅ **热图抽屉**：点格子 → `GET /api/heat-fails`（branch/dim/row/day，401/400 校验）
  → 右侧抽屉失败清单：badge（阻塞/人工不通过·reviewer/Failed）、asic·os·批次链接、
  raw error 截断 160 字、"失败详情 →" 跳 case 页；Esc/遮罩/✕ 关闭。
- 口径：失败数 = 配置口径生效 fail（每 suite×case×asic 最新执行）；放行 = 机器 fail
  但生效 pass，不计入失败；运行中格只点不计数。
- 修复的坑：Jinja `==` 不隐式转类型，int option 与 str 查询参数比较须
  `v|string == state.biz`；`heat-cell` 计数校验时注意 class 与 data-action 各出现一次。
- 验证：5 分支卡默认态正确、热图 60 行×14 列对齐、格子数与抽屉 API 一致、
  biz/branch/quick 筛选、EN 渲染、check_storage 17 项、审查闭环（放行→回退）回归通过。

### 文档约定（2026-12-22 起）
- 本项目所有文档更新只写 `monitorAgentDashboard/doc/monitorAgentDashboard-项目实现架构.md`；
  预览项目 `monitoragent-dashboard-preview/doc/` 下的文档冻结不再改动。