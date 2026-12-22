# MonitorAgent 数据库评估 —— 结论与决定

> 生成时间：2026-12-21（Asia/Shanghai），最后更新 2026-12-22
> 用途：评估上游《Monitoring Agent Database Design》能否承载当前 Dashboard 项目的完整结论与已拍板决定（D1–D13），供其他会话直接接续使用。
> 状态：**评估阶段，未对项目和数据库做任何修改。**

---

## 1. 背景与对象

| 项 | 位置 |
|---|---|
| 本文件正式位置 | `/home/amd/monitoragent-dashboard-preview/doc/MonitorAgent数据库评估-结论与决定.md`（原名"数据库设计评估-会话快照.md"，2026-12-22 更名并移入 `doc/`） |
| 被评估的设计文档 | `doc/Monitoring Agent Database Design.md`（已备份；原始附件：`/home/amd/.dsh/attachments/v1/files/e4/e49d27e7acdeee29aada15dc8b54ab949712fef211f5483eec85d45c26dbced5/Monitoring Agent Database Design.md`） |
| 上游数据库 API 说明 | `doc/Database接口说明.md`（已备份；原始附件：`/home/amd/.dsh/attachments/v1/files/d6/d6e8ef286a8c3f7abe2385955d77bdead58e801a44f1f3a6a3141c255d293f90/Database接口说明.md`）——`src/storage` 的 `StorageAPI` 用法，文档写明 PostgreSQL + SQLAlchemy |
| 上游业务需求文档 | `doc/MonitorAgent Business Requirements.md`（英文原版，LAI-A/IQE V1.0 草案 2026-12-16）+ `doc/MonitorAgent 业务需求-中文版.md`（2026-12-22 翻译备份）。上游实现方案，需我方配合；与我们决定相互印证：§6.3 重跑计数规则（配置口径/执行口径分开）、§6.12 Raw Results 与 Reviewed Results 分离（对应 D6 机器结果不覆盖）、Known Issue 匹配属 V1.1（对应 D10 延后）、§10.2 对账规则（91 配置/93 执行）与 cells 聚合口径一致 |
| 当前项目 | `/home/amd/monitoragent-dashboard-preview`（Python 标准库后端 + 原生前端 + SQLite `monitor.db`） |
| 当前项目数据表 | 结果侧 `runs / jobs / cells / executions`；身份侧 `reviews`；另有 `users / user_groups / sessions` |
| 项目内参考文档 | 现居 `doc/`：`设计文档.md`、`接口说明.md`、`操作说明.md`、`Monitoring Agent 数据库设计-中文版.md`（2026-12-22 从项目根目录移入 `doc/`，根目录原件已删除，避免重复；文档间《文件名》互引不受影响） |

文档设计的链路：**自动测试结果 → AI 分析 → 人工审查 → Dashboard 展示**，关联核心是 `jenkins_case_executions.case_execution_id`。共 13 张表/视图：jenkins_instances、jenkins_jobs、jenkins_builds、jenkins_build_causes、jenkins_fetch_runs、jenkins_source_snapshots、jenkins_case_executions、jenkins_environment_snapshots、jenkins_resource_observations、agent_analysis_results、manual_review_results、issue_categories、v_dashboard_case_results（视图）。

## 2. 总体结论

**文档设计可以承载当前项目：存储层基本够用且更规范，缺口集中在展示层（读取/聚合/搜索）和两处小的表结构补充。**

- 执行记录、Agent 分析（JOB 级/用例级、版本化）、日志摘录与 blob 引用、采集入库模型、用户权限体系：文档全覆盖，直接采用。
- Trigger 批次：Trigger 就是一条 pipeline（普通 Jenkins build），下游关系由 `jenkins_build_causes` 推导，不需要单独的"批次表"。
- 矩阵聚合格（cells）：文档无对应表，采用"读取时现算"方案（见 §4.1），不建表。

## 3. 已拍板的决定（用户确认过）

| # | 事项 | 决定 |
|---|---|---|
| D1 | Trigger 批次 | 不单独建表；Trigger = 一条 pipeline，分支/commit/业务版本存构建参数 JSON |
| D2 | 矩阵聚合格（cells） | 不建表，读取层现算 + 按天缓存（方案 B） |
| D3 | 审查绑定粒度 | 按文档：审查记录绑定单条执行（`case_execution_id`），不绑定"格子" |
| D4 | 审查留痕 | 按文档：只增不删（append-only），改结果 = 追加新记录，取最新 |
| D5 | "待重新审查"机制 | **废弃**。exec_sig 签名机制整个不要；重跑 = 新执行记录无审查，自然显示机器结果 |
| D6 | 审查结果写法 | 采用方案 A：机器原始结果（`case_status`）永不覆盖；生效结果 = COALESCE(最新审查的 `reviewed_result`, 机器结果)，由视图 `v_dashboard_case_results.effective_result` 提供 |
| D7 | 一键回退到原始结果 | 追加一条 `reviewed_result = NULL` 的审查记录（带 reviewer_id / reviewed_at / review_comment 说明回退原因）；回退本身也是留痕的更改，不是"空废记录" |
| D8 | "放行整格"的展开策略（只改最新一次 / 全部 / 指定历史某次） | 属 Dashboard 实现策略，由项目方自定，**与数据库设计无关，不进确认清单** |
| D9 | "未运行（notrun）"状态 | **砍掉**。计划清单无法提供，不再判定"计划安排了但没跑"；矩阵只显示实际跑过的组合。"缺失（missing）"保留，用文档自带机制判定：构建已完成 + 无 junit 报告快照（`source_snapshots` 无 source_kind=junit 记录或可用性为 missing） |
| D10 | Known Issue 暂缺 | Known Issue 由**上游在 V1.1 提供**（Azure 集成，业务需求 §6.9），不在 MVP 范围；**我方不建 known_issues 表**（2026-12-22 修正：原设想"下一阶段我方补表"取消）。Known Issue 展示区域（失败详情匹配卡、列表徽章）**保留占位，显示"暂未接入"**；预留接口 `/api/known-issues/link` 保持 501。注意：放行（人工审查）机制与 Known Issue 正交，不受其缺失影响 |
| D11 | 分支/commit/业务版本提字段 | **已确认会提为一等字段**（上游同意），但具体字段名未定 → **本项目先自定义**，后续对齐上游。自定义草案见 §4.4 |
| D12 | 数据库访问方式 | **主用上游提供的 API**（`src/storage` 的 `StorageAPI`，SQLAlchemy Session + `session_scope()`，见《Database接口说明.md》），**同时保留直连数据库的能力作为 backup**。要求访问层做接缝抽象，见 §4.5 |
| D13 | 技术栈 | **FastAPI（后端）+ Jinja2（前端渲染）**，混合形态：页面主体由 Jinja2 服务端渲染（每页只查所需数据，与"范围查询"决定吻合）；交互动作（审查提交、矩阵按钮、热图钻取）由少量 JS 调 JSON 接口。代价：现有 `web/js/` SPA 前端推翻重写；i18n 从"DOM 文本替换"改为模板/请求层处理；新增依赖 fastapi / uvicorn / jinja2（数据库侧 sqlalchemy + psycopg） |
| D14 | 数据库种类 | **已确认：PostgreSQL**（与上游文档一致，MySQL 可能性排除）。直连 backup 驱动定为 psycopg；建表脚本按 PG 方言（UUID 主键、TIMESTAMPTZ、JSONB 可用）。注意：当前预览项目 `monitor.db` 是 SQLite——预览/demo 阶段是否继续用 SQLite 灌 mock 数据，还是直接连 PG，实施时定（不影响 schema 口径） |

### 审查表（manual_review_results）字段与需求的对应（已验证可满足）

| 需求 | 字段 | 结论 |
|---|---|---|
| 审的是哪次运行 | `case_execution_id`（必填 FK） | ✅ |
| 审查后认定的结果 | `reviewed_result`（PASS/FAIL；NULL=不做判断，回退用） | ✅ |
| 是否阻塞 | `blocking_decision` | ✅ |
| 问题归类 | `category_id` → issue_categories | ✅ |
| 更改理由 | `review_comment` | ✅ |
| 谁 / 何时 | `reviewer_id` / `reviewed_at` | ✅ |
| 针对哪条 Agent 分析 | `reviewed_agent_analysis_id`（可空，预留） | ✅ |

生命周期示例：机器 FAILED → 审查① PASS（显示 PASS）→ 审查② NULL+备注"回退"（显示 FAILED）→ 审查③ PASS（显示 PASS）。历史全留痕。

## 4. 实现层要点（不需要设计方确认，项目方自定）

### 4.1 cells 聚合（方案 B）
- 聚合规则（取最新、重跑去重、放行不计失败）现成逻辑在 `backend/mock_data.py`（`compute_cell_status` 等），搬到读取层。
- 缓存：沿用现有 `http_api.PAYLOAD` 模式，按"天"为粒度缓存聚合结果；**写哪天刷哪天**（两个失效入口：采集写入、审查写入）。
- 未命中缓存的低频钻取（执行弹窗、用例历史）直接查库。

### 4.2 规模估算（用户给定：每次 Trigger 拉起 100–200 条 pipeline，每天 1–2 次）
- 每次 Trigger ≈ 1–4 万条执行记录；每天几万条；**一年约 1000–1500 万条**（case_executions）。
- SQLite + 索引无压力；但**前端启动全量 bootstrap 必须废掉**，改为按日期/分支范围查询。
- 热图固定近 14 天、用例历史按用例查，均限量可现算。
- 将来若有跨长周期全局统计，再考虑加"按天汇总"物化表（增量演进，现在不决定）。

### 4.3 其他实现细节
- 状态词映射：库存原始值（PASSED/FAILED、is_building、快照可用性），界面状态 pass/fail/running/skip/missing 由读取层拼装（文档已明确归显示端）。**notrun 已砍掉（D9），矩阵只显示实际跑过的组合。**
- "缺失"判定：构建已完成 + 无 junit 报告快照 → missing（构建级事实判断，不依赖计划清单）。
- 全局搜索：分支/commit/业务版本将提为一等字段（D11），搜索直接查列 + 索引，不再靠 JSON 提取。
- 审查表加索引 `(case_execution_id, reviewed_at)`，取"每条执行的最新审查"。
- mock 数据需改成按新 schema 灌入，保住"一键走通"演示形态。
- `store_results.py` 的灌数/查询/日志、bootstrap 装配需按新表重写；前端数据形态（格子+execs）由后端拼好，前端不大改。

### 4.4 分支 / commit / 业务版本的自定义字段草案（D11，待与上游对齐）

上游确认会提为一等字段，但字段名未定。**本项目先按下述自定义落地**，命名与类型都做成可替换（集中在一个映射/常量文件里），上游定了只改映射：

| 自定义字段名 | 位置 | 类型 | 来源 |
|---|---|---|---|
| `branch` | jenkins_builds（Trigger build 行） | TEXT | 构建参数中的分支 |
| `commit_sha` | jenkins_builds | TEXT | 构建参数 / metadata 中的 commit |
| `biz_version` | jenkins_builds | INTEGER | 业务版本号 |
| `trigger_run_id` | jenkins_builds | INTEGER（可空） | 所属 Trigger 的 build_id，便于按批次聚合 |

要点：
- 这三个字段**只有 Trigger 那条 build 有值**，下游 build 为 NULL；批次属性从 Trigger 行取。
- 加索引 `(branch, biz_version)`、`(commit_sha)` 供全局搜索与筛选。
- 若上游最终字段名不同，只改映射层，不改业务代码。
- 兜底：字段缺失时回退读 `parameters_json`，不阻塞搜索功能。

### 4.5 数据库访问层：上游 API 为主 + 直连 backup（D12）

**上游 API（主）**：`src/storage` 的 `StorageAPI`，绑定 SQLAlchemy Session。
- 用法：`with session_scope() as session: api = StorageAPI(session)`；接口内部只 flush，不 commit。
- 通用 CRUD：`create / create_many / get / list / count / update / delete`；跨表维度查询：`query / query_count`（参数如 `suite_name`、`case_name`、`build_number`、`job_full_name`、`asic_name`、`os_name`、`sku_name`、`device_name`、`case_status`）。
- Dashboard 读：`api.dashboard`（只读视图 `v_dashboard_case_results`，返回 dict），有 `get_by_case_execution_id` / `list` / `query` / `count` / `query_count`，额外支持 `case_statuses`（IN）、`failures_only`、`effective_result`、`effective_category_id`、`reviewed_after/before` 等过滤。
- 取最新分析/审查：`list(..., limit=1, order_by=...)`（分析按 `analysis_version DESC`，审查按 `reviewed_at DESC, review_id DESC`）。
- 环境：`DATABASE_URL=postgresql://...`（上游为 PostgreSQL）；`src/storage/db_init` 建表；`src/storage/db_insert` 可写示例流水线联调。
- 注意事项：`manual_review_results` / `jenkins_resource_observations` 业务上只追加；`jenkins_source_snapshots` 只创建与读取；视图不可写。

**直连 backup（必须保留）**：
- 访问层做接缝抽象：本项目**只依赖自己定义的访问接口**（如 `store_results` 内的查询函数签名），底层有两个实现——`api_impl`（走 StorageAPI）与 `direct_impl`（直连 DB）。**直连实现定用 SQLAlchemy + psycopg，目标库为 PostgreSQL（D14 已确认）**；建表脚本按 PG 方言：UUID 主键（fetch_runs）、TIMESTAMPTZ、JSON/JSONB、UNIQUE 区分大小写。查询代码只写一份，方言差异集中在建表脚本与少量查询里。
- 通过配置切换（环境变量，如 `STORAGE_BACKEND=api|direct`），切换不改业务代码。
- 直连实现需自行实现聚合与"取最新审查/分析"的 SQL（因为不走视图封装），但**SQL 与字段口径必须与 API 实现保持一致**，否则 backup 期间会出现结果不一致。
- 直连的建表脚本沿用上游统一 schema（+ D11 自定义字段），保证两边结构同源。
- backup 触发场景：StorageAPI 不可用 / 依赖装不上 / 需要临时排障查数。

## 5. 待确认事项

**当前无阻塞项。** C1（Known Issue）→ D10 延后；C2（分支/commit/业务版本提字段）→ D11 已确认会提，字段名待定，本项目先自定义（§4.4）。

后续需要与上游对齐的（不阻塞开发）：
- §4.4 的自定义字段名与类型（上游定了改映射层即可）；
- 上游 StorageAPI 与本项目访问接口的映射是否有出入（尤其 `query` 维度参数是否覆盖本项目全部筛选需求）。

### 已关闭、不再讨论的曾列问题
- 审查"撤销/恢复"语义 → 已定（D7：追加 NULL 结果记录，留痕）。
- "放行整格"展开责任方 → 已定为实现策略（D8）。
- 待重新审查 / exec_sig → 已废弃（D5）。
- cells 表、Trigger 批次表 → 已定方案（D1、D2）。
- 计划清单 / "未运行"状态 → 已定（D9：砍掉 notrun；missing 用文档自带机制判定，不依赖计划清单）。
- Known Issue 表 → 已定（D10：上游 V1.1 提供，我方不建表；展示区域保留占位"暂未接入"；放行机制与其正交，不受影响）。原 C1 从待确认清单移出。
- 正式版实施 → 架构文档已出：`doc/monitorAgentDashboard-项目实现架构.md`（2026-12-22），正式项目目录 `/home/amd/monitorAgentDashboard`，部署脚本边界：init-schema.sql（上游 13 表+D11 字段）/ init-extra.sql（我方用户管理三表 user_groups/users/sessions）。
- 分支/commit/业务版本提字段 → 已定（D11：确认会提，字段名本项目先自定义，见 §4.4）。原 C2 关闭。
- 数据库种类 → 已确认（D14：PostgreSQL，MySQL 可能性排除；直连 backup 定 psycopg + PG 方言）。

## 6. 下一步（待用户指令）

1. 定义访问层接缝接口 + 两个实现（StorageAPI / 直连 backup），配置切换（§4.5）；
2. 落地 D11 自定义字段与映射层（§4.4）；
3. 按文档 schema 建表（Known Issue 表本阶段不建，D10；含 §4.4 字段）；
4. 重写读取层（格子聚合、状态映射、范围查询、按天缓存）；
5. mock 数据适配新 schema；
6. 后端改 FastAPI + Jinja2（D13）：页面主体服务端渲染（每页按范围查询取数）；交互动作走少量 JSON 接口（审查提交、矩阵按钮、热图钻取）；现有 `web/js/` SPA 推翻重写为 Jinja2 模板 + 少量 JS；i18n 改为模板/请求层处理；审查交互按执行级绑定 + 一键回退（D3/D7）；Known Issue 区域占位（D10）；去掉 notrun（D9）。

**再次强调：截至本快照生成，未修改任何项目代码与数据库；文件变动仅限文档整理（新建 `doc/` 目录，4 份项目文档移入并删除根目录重复原件，本快照移入）。**