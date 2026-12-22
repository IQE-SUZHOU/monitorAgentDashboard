# Database Design（数据库设计·中文版备忘）

> 译自上游《Database Design.md》（2026-12-22 收到；旧《Monitoring Agent Database Design》系列内容与此一致，已移除，本文档与英文原件为数据库设计唯一依据）。
> **2026-12-22 上游更新备忘**：按评估决定 D11（分支/commit/业务版本提为一等字段）的落地结果，
> `jenkins_builds` 新增三个字段并同步进 `v_dashboard_case_results` 视图，可直接通过视图查询：
>
> | 新增字段 | 含义 | 对应原自定义草案 |
> |---|---|---|
> | kernel_branch | 分支 | branch |
> | kernel_osdb_build_id | 业务版本（OSDB 构建号） | biz_version |
> | kernel_commit_id | commit | commit_sha |
>
> 我方扩展字段 `trigger_run_id`（Trigger 关联）上游未包含，保留为我方扩展（见架构文档 §4.4）。
> 注意：收到的附件原文中未包含这三个字段的表格行，以上字段定义依据上游口头确认（2026-12-22），类型为本项目本地 schema 先行定义（kernel_branch TEXT / kernel_osdb_build_id INTEGER / kernel_commit_id TEXT），待上游文档正式版核对。

**关联中心：** **jenkins_case_executions.case_execution_id**。自动测试结果**只**存储在这张表里；旧版 **case_results 表不予保留**。采集器（fetcher）只写 Jenkins 事实层；分析与复核写各自的旁支表；Dashboard 只做读取 join。

# 表与关系

## ER 图

图例：**||** 恰好一个；**o|** 零个或一个；**o{** 零到多个。

## 表总览

|**表**|**粒度 / 主键与唯一约束**|**主要内容**|**归属方**|
|---|---|---|---|
|jenkins_instances|instance_id；canonical_base_url 唯一|HTTP(S) 实例（含 context path），不含凭据|fetcher/writer|
|jenkins_jobs|job_id；(instance_id, job_full_name) 与 source_id 唯一|完整 folder/job 名；source_id 保留原 monitor 哈希|fetcher/writer|
|jenkins_builds|build_id；(job_id, build_number) 唯一|result/building、UTC 开始时间、毫秒级耗时、builtOn、参数、元数据|fetcher/writer|
|jenkins_build_causes|build_cause_id；(build_id, cause_index) 唯一|原始 cause 及可空的上游外键|fetcher/writer|
|jenkins_fetch_runs|fetch_run_id；request_key 唯一|版本、请求哈希、起止时间、partial/failed/coverage|fetcher/writer|
|jenkins_source_snapshots|source_snapshot_id；(fetch_run_id, source_kind, source_path) 唯一|源观测与摘要、截断、HTTP 状态、blob URI|fetcher/writer|
|jenkins_case_executions|case_execution_id；(source_snapshot_id, suite_index, case_index) 唯一|所有执行状态、计划匹配、错误、有界 stdout/stderr；**分析与复核的关联键**|fetcher/writer|
|jenkins_environment_snapshots|environment_snapshot_id；fetch_run_id 唯一|原始硬件/软件键、查询投影、Docker 声明|fetcher/writer|
|jenkins_resource_observations|resource_observation_id；仅追加的观测|job/build/path 的可达性历史|fetcher/writer|
|agent_analysis_results|agent_analysis_id；唯一约束见第 11 节|Agent 针对 JOB 或 TESTCASE 产出的分析版本与结论|analyzer|
|manual_review_results|review_id；仅追加的事件|IQE 人工复核；可关联到某条分析|review UI|
|issue_categories|category_id；category_name 唯一|问题分类字典|配置/共享|
|v_dashboard_case_results（VIEW）|每个 case_execution_id 一行|自动执行 ⊕ 最新 TESTCASE 分析 ⊕ 最新人工复核；只读，见第 14 节|Dashboard|

**逻辑关联不伪装成外键：** resource_observations.build_number 允许观测未注册或已删除的构建，因此刻意不带 build_id 外键；upstream_build_id 可空，但一旦填写就必须精确指向同一实例中的上游构建；environment.provenance_json 与 evidence_refs 内部的快照与路径引用由 writer 校验，不作为 DDL 硬外键强制。

# jenkins_instances —— 实例注册表（4 字段）

|**字段**|**SQLite 类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|instance_id|INTEGER，主键|内部实例代理键；不是 IP 地址，也不是 Jenkins 业务 ID|
|canonical_base_url|TEXT，必填，无|UNIQUE；来自可信配置的规范化 HTTP(S) 实例，保留 context path 与非默认端口；禁止凭据、query、fragment|
|display_name|TEXT，可空，无|人类可读的展示名；绝不作为身份或 join 键|
|created_at|TEXT，必填，无|writer 产生的本地注册时间（UTC）；不是 Jenkins 的创建时间|

# jenkins_jobs —— Job 源注册表（5 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|job_id|INTEGER，主键|内部 job 代理键|
|instance_id|INTEGER，必填，无|FK → instances.instance_id；同名 job 按实例隔离|
|job_full_name|TEXT，必填，无|完整 folder/job 名，保留大小写，如 folder/test；与 instance_id 共同构成 UNIQUE|
|source_id|TEXT，必填，无|UNIQUE；sha256(JSON[规范实例, job])，沿用兼容 monitor 的算法；不得用业务 task_id 替代|
|first_seen_at|TEXT，必填，无|writer 首次观测到该 job 的 UTC 时间；注册后永不重写|

# jenkins_builds —— 当前构建投影（12 字段 + 上游 2026-12-22 新增 3 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|build_id|INTEGER，主键|内部构建代理键；JOB 级 agent_analysis_results 可引用它|
|kernel_branch|TEXT，可空（上游新增）|分支名。批次属性，由写入方冗余填充到该批次每个构建行（视图执行行可直接查询；D11 落地）|
|kernel_osdb_build_id|INTEGER，可空（上游新增）|业务版本（OSDB 构建号）。批次属性，冗余填充到该批次每个构建行（D11 落地）|
|kernel_commit_id|TEXT，可空（上游新增）|commit。批次属性，冗余填充到该批次每个构建行（D11 落地）|
|job_id|INTEGER，必填，无|FK → jobs.job_id；与 build_number 共同构成 UNIQUE|
|build_number|INTEGER，必填，无|CHECK > 0；Jenkins 构建号，不是软件版本号|
|build_result|TEXT，可空，无|Jenkins 原始 result 值，如 SUCCESS/FAILURE/ABORTED/UNSTABLE/NOT_BUILT；刻意不做封闭枚举，以便插件扩展；运行中或未知时为 NULL|
|is_building|INTEGER，可空，无|CHECK 0/1；Jenkins building 标志；NULL 表示来源缺失，与 0 不同|
|started_at|TEXT，可空，无|Jenkins timestamp 由毫秒换算为 UTC；不得用 first_seen_at 替代|
|duration_ms|INTEGER，可空，无|CHECK ≥ 0；Jenkins duration，是构建耗时，不是采集耗时|
|node_name|TEXT，可空，无|Jenkins builtOn 值的原样投影；不是硬件序列号或全局节点身份|
|parameters_json|TEXT，可空，无|json_valid；由 actions.parameters 派生的对象；原始 actions 保留在元数据快照中；重复参数名策略遵循采集层并须披露|
|metadata_json|TEXT，可空，无|json_valid；最新可信构建元数据的便捷投影；审计依赖不可变快照|
|first_seen_at|TEXT，必填，无|本地首次观测时间（UTC）；固定不变|
|last_observed_at|TEXT，必填，无|本地最近一次有效观测时间（UTC）；更新必须单调，晚到的旧值绝不覆盖更新的投影|

# jenkins_build_causes —— 当前构建原因投影（7 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|build_cause_id|INTEGER，主键|内部 cause 代理键|
|build_id|INTEGER，必填，无|FK → builds.build_id；被解释的下游构建|
|cause_index|INTEGER，必填，无|CHECK ≥ 0；在当前 actions.causes 展开中的位置；(build_id, cause_index) UNIQUE，不是永久源 ID|
|upstream_job_full_name|TEXT，可空，无|cause.upstreamProject；非上游 cause 时为 NULL|
|upstream_build_number|INTEGER，可空，无|CHECK > 0；cause.upstreamBuild，绝不从邻近数字推断|
|upstream_build_id|INTEGER，可空，无|FK → builds.build_id；仅当同一实例、完整上游 job 名与构建号精确匹配且该构建已注册时才填写；否则留 NULL 直到采集到|
|raw_json|TEXT，必填，无|json_valid；完整原始 cause 对象，含 _class、description 等字段|

本表是最新投影。当 cause 顺序变化时，该构建的投影在同一事务内重建；不可变的历史 actions 保留在元数据源快照中；cause_index 不承诺跨采集运行稳定。

# jenkins_fetch_runs —— 采集批次（11 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|fetch_run_id|TEXT，必填主键，无|主机生成的 UUID 文本；PG 用 UUID；不是 Jenkins 执行 ID|
|build_id|INTEGER，必填，无|FK → builds.build_id；一个批次绑定恰好一个显式构建|
|request_key|TEXT，必填，无|UNIQUE；主机可信的幂等键，建议 ≤ 255 字符；全库唯一，调用方命名空间属于键内部|
|request_sha256|TEXT，必填，无|CHECK 长度 64；可信规范请求的摘要；同键不同哈希由 writer 拒绝，而非靠 UNIQUE 比较|
|collector_version|TEXT，必填，无|实际采集软件版本，如 0.1.0；不是数据库 schema 版本|
|started_at|TEXT，必填，无|本地采集开始时间（UTC）|
|finished_at|TEXT，可空，无|本地采集结束时间（UTC）；运行中为 NULL；终态时必填且必须 ≥ started_at，由 writer 校验|
|fetch_state|TEXT，必填，无|CHECK running/complete/partial/failed/cancelled；complete 仅覆盖当前请求范围，不保证完整历史|
|coverage_json|TEXT，可空，无|json_valid；源可用性与错误，加上范围、截断与缺失数据说明；partial 运行必须给出明确原因|
|error_code|TEXT，可空，无|稳定的机器可读错误码；原始 HTTP 数字与业务结论不得混入|
|error_message|TEXT，可空，无|有界诊断文本，写入前脱敏；无错误时为 NULL|

# jenkins_source_snapshots —— 不可变源观测（15 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|source_snapshot_id|INTEGER，主键|内部源快照代理键|
|fetch_run_id|TEXT，必填，无|FK → fetch_runs.fetch_run_id|
|source_kind|TEXT，必填，无|CHECK metadata/junit/plan/summary/hw_info/sw_info/console/artifact；表示显式来源，不是分析结果|
|source_path|TEXT，必填，无|请求的 REST 或 artifact 相对路径；(fetch_run_id, source_kind, source_path) UNIQUE；路径规范化由 writer 校验|
|captured_at|TEXT，必填，无|实际源捕获时间（UTC）；不是数据库插入时间，也不是 JUnit 执行时间|
|http_status_code|INTEGER，可空，无|CHECK 100–599；无 HTTP 响应时为 NULL；绝不伪造 200|
|availability_state|TEXT，必填，无|CHECK available/missing/forbidden/error/unknown；独立于 build_result|
|original_sha256|TEXT，可空，无|CHECK 长度 64；实际完整源字节的哈希；仅在完整获取时填写；无法从摘录重建|
|retained_sha256|TEXT，可空，无|CHECK 长度 64；实际保留字节的哈希；序列化 JSON 与 HTTP 字节不同时，provenance 必须说明|
|original_bytes|INTEGER，可空，无|CHECK ≥ 0；仅在已知完整源字节数时填写；绝不估算|
|retained_bytes|INTEGER，可空，无|CHECK ≥ 0；实际保留的字节数；两者均知时 CHECK retained ≤ original；仅当两者描述同一字节时才可比|
|is_truncated|INTEGER，必填，0|CHECK 0/1；保留内容是否被截断；unknown/error 状态的缺失内容不得借此布尔值伪装为完整|
|payload_json|TEXT，可空，无|json_valid；源 JSON 或派生 JSON（表示层必须说明）；CSV 与日志不得强行转成 JSON 原文|
|blob_uri|TEXT，可空，无|实际提交的不可变对象 URI；不是 Jenkins 实时 URL 或下载命令；未归档时为 NULL|
|error_code|TEXT，可空，无|源获取或校验的错误码|

原始字节与派生表示绝不共用哈希或字节数字段。当前 fetcher 尚未提供原始 HTTP 响应，因此未来的 writer 不得猜测这些值。

# jenkins_case_executions —— 单快照内的执行（22 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|case_execution_id|INTEGER，主键|内部执行代理键；**agent_analysis_results（TESTCASE）与 manual_review_results 必须引用此键**|
|source_snapshot_id|INTEGER，必填，无|FK → source_snapshots.source_snapshot_id；writer 必须确认 source_kind = junit，这是普通 FK 无法强制的跨表语义|
|suite_index|INTEGER，必填，无|CHECK ≥ 0；在 JUnit suites[] 中的位置|
|case_index|INTEGER，必填，无|CHECK ≥ 0；在该 suite 的 cases[] 中的位置；三元组 (snapshot, si, ci) UNIQUE，重复名称不合并|
|source_execution_id|TEXT，必填，无|采集层源标识 collection:build:junit:si:ci，仅在快照内稳定；刻意不设全局 UNIQUE|
|suite_name|TEXT，可空，无|完整 case.className 或 suite.name，保留 SUT 前缀；缺失时为 NULL|
|case_name|TEXT，可空，无|JUnit case.name 原样；不是计划索引|
|case_status|TEXT，可空，无|JUnit 原始状态，如 PASSED/FAILED/REGRESSION/SKIPPED，插件可扩展；NULL 绝不意味着 PASS；除非人工复核覆盖，否则这是自动化的原始状态|
|duration_seconds|REAL，可空，无|CHECK ≥ 0；JUnit 时长（秒），不是构建毫秒|
|execution_started_at|TEXT，可空，无|与可信 summary startAt 唯一匹配后换算为 UTC；时间缺失或有歧义时为 NULL|
|execution_finished_at|TEXT，可空，无|endAt 同理；writer 校验顺序，绝不用 duration 虚构时间|
|plan_index|INTEGER，可空，无|CHECK ≥ 0；唯一匹配时 plan.tests[] 中的索引；有歧义时为 NULL|
|plan_match_state|TEXT，可空，无|CHECK unique_plan/ambiguous_plan/unmatched_plan；未尝试匹配时为 NULL|
|plan_candidates_json|TEXT，可空，无|json_valid；候选索引数组；空数组与 NULL（未检查）不同|
|execution_parameters_json|TEXT，可空，无|json_valid；JUnit 执行参数对象；未提供时为 NULL|
|plan_parameters_json|TEXT，可空，无|json_valid；唯一匹配计划的参数；有歧义时不得取第一项|
|error_details|TEXT，可空，无|原始 JUnit errorDetails，不做根因分析|
|error_stack_trace|TEXT，可空，无|原始 JUnit errorStackTrace|
|stdout_excerpt|TEXT，可空，无|stdout 的有界首尾摘录（UTF-8），当前每串 ≤ 16 KiB；不是连续完整日志|
|stderr_excerpt|TEXT，可空，无|stderr 同理；空字符串表示原本为空，与 NULL（来源缺失）不同|
|output_capture_json|TEXT，可空，无|json_valid；原始长度/保留长度/省略/哈希/截断/策略，遵循 monitor_output_capture 结构|
|raw_case_json|TEXT，必填，无|json_valid；采集层保留的 case 对象，可能已截断 stdout/stderr；原始名称不保证完整原始 HTTP 字节|

# jenkins_environment_snapshots —— 每批次环境投影（11 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|environment_snapshot_id|INTEGER，主键|内部环境快照键|
|fetch_run_id|TEXT，必填，无|UNIQUE FK → fetch_runs.fetch_run_id；每批次零或一条记录|
|hardware_json|TEXT，可空，无|json_valid；同一构建 hw_info.csv 的键值内容，保留原始键名|
|software_json|TEXT，可空，无|json_valid；sw_info.csv；Firmware 字面量 br → LF 行为必须披露|
|declared_docker_image|TEXT，可空，无|plan.tests.params.DOCKER_IMAGE 中的单一声明；存在多个镜像或变量未解析时为 NULL；不是实际运行内容的证明|
|docker_sources_json|TEXT，可空，无|json_valid；每 plan 用例一条的 suite/name/image/artifact 来源数组；不同镜像绝不合并|
|provenance_json|TEXT，必填，无|json_valid；hw/sw/plan 路径、快照引用、映射版本/缺失/错误；内部 JSON 引用须由 writer 校验；不是 DDL 外键|
|asic_name|TEXT，可空，无|团队确认的硬件 ASIC 名投影；字段映射绝不猜测|
|os_name|TEXT，可空，无|确认的 OS 名投影；绝不从 Jenkins 节点名推断|
|sku_name|TEXT，可空，无|确认的 SKU；跨历史比较需要可信来源|
|device_name|TEXT，可空，无|确认的设备名；不是生成的序列号或全局设备 ID|

# jenkins_resource_observations —— 仅追加的可达性观测（9 字段）

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|resource_observation_id|INTEGER，主键|观测事件代理键；仅追加，绝不覆盖|
|job_id|INTEGER，必填，无|FK → jobs.job_id；确立实例来源|
|build_number|INTEGER，可空，无|CHECK > 0；NULL 表示 job 级观测；未注册或已删除的构建号予以保留，因此刻意不设 build 外键|
|source_path|TEXT，必填，无|被检查的 REST 或 artifact 路径|
|checked_at|TEXT，必填，无|实际检查时间（UTC）；历史快照时间不得冒充实时检查|
|http_status_code|INTEGER，可空，无|CHECK 100–599；传输失败时为 NULL|
|availability_state|TEXT，必填，无|CHECK available/missing/forbidden/error/unknown；404 为 missing，401/403 为 forbidden，传输错误与 5xx 为 error|
|error_code|TEXT，可空，无|稳定诊断码|
|fetch_run_id|TEXT，可空，无|FK → fetch_runs.fetch_run_id；独立探测不属于采集批次时为 NULL|

当 fetch_run_id 非 NULL 时，writer 必须校验该 run 所属构建的 job 等于 job_id，且任何 build 级观测的编号匹配；普通外键只能证明各引用存在，不能证明它们在实例与构建上一致。

# agent_analysis_results —— Agent 分析结果

表名为 **agent_analysis_results**（由 analysis_results 更名）。TESTCASE 分析挂在 case_execution_id 上；JOB 分析挂在 build_id 上，此时 case_execution_id 必须为 NULL。

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|agent_analysis_id|INTEGER，主键|主键（原为 BIGINT）|
|agent_analysis_scope|TEXT，必填，无|CHECK JOB / TESTCASE。MonitorAgent 在创建记录时，Jenkins job 失败设为 JOB，测试用例失败设为 TESTCASE|
|case_execution_id|INTEGER，可空，无|FK → jenkins_case_executions.case_execution_id。**TESTCASE 必填**；JOB 必须为 NULL|
|build_id|INTEGER，可空，无|FK → jenkins_builds.build_id。**JOB 必填**；TESTCASE 可选（可由执行记录推导）或冗余填写以便过滤。Writer 校验：JOB 时 case_execution_id 必须为 NULL；TESTCASE 时必须非 NULL，若同时填写 build_id 则必须与该执行所属构建一致|
|analysis_version|INTEGER，必填，无|从 1 开始，同一 job 或测试用例运行的每次新分析递增。每次运行唯一：TESTCASE 为 (case_execution_id, analysis_version) UNIQUE；JOB 为 (build_id, analysis_version) UNIQUE|
|analysis_status|TEXT，必填，无|CHECK pending / running / completed / failed。用 agent_analysis_id 在任务记录中查错误详情|
|created_at|TEXT，必填，无|创建时间（UTC）（原为 TIMESTAMP；以 UTC 文本存储以匹配 Jenkins 层，PG 可用 TIMESTAMPTZ）|
|finished_at|TEXT，可空，无|结束时间（UTC）。完成时应填写且必须 ≥ created_at|
|analyzer_version|TEXT，必填，无|本次分析使用的规则、prompt 与模型版本|
|category_id|INTEGER，可空，无|FK → issue_categories.category_id。完成时：无法分类则用 Unknown 分类。分析失败则留 NULL|
|summary|TEXT，可空，无|完成时：观测到的失败简述|
|failure_stage|TEXT，可空，无|失败发生的阶段（可选）|
|reasoning_basis|TEXT，可空，无|完成时：支撑分类的证据与可能原因。区分观测与假设|
|next_action|TEXT，可空，无|完成时：建议的排查步骤|
|evidence_refs|TEXT，必填，无|json_valid；证据来源、位置、摘录与访问状态的 JSON 数组。无证据时用 []。优先引用已存储的 source_snapshot_id / case_execution_id / blob_uri；实时 URL 只是展示便利，不是长期身份|
|missing_evidence|TEXT，可空，无|证据缺失或结论不确定时：缺失的信息或不确定的原因|

## 示例

```json
[
  {
    "agent_analysis_id": 802,
    "agent_analysis_scope": "JOB",
    "case_execution_id": null,
    "build_id": 7934,
    "analysis_version": 1,
    "analysis_status": "completed",
    "created_at": "2026-12-17T01:30:00Z",
    "finished_at": "2026-12-17T01:30:12Z",
    "analyzer_version": "rules-1.0/prompt-3/mock-model-v1",
    "category_id": 2,
    "summary": "The job timed out while downloading dependencies during setup. No tests ran.",
    "failure_stage": "Dependency download",
    "reasoning_basis": "Three consecutive connection attempts timed out before testing began. The node may have a connectivity issue reaching the package repository.",
    "next_action": "Check the node's proxy settings and test connectivity to the package repository.",
    "evidence_refs": [
      {
        "type": "console_log",
        "url": "https://jenkins.example/job/rocm/7934/console",
        "line_start": 1250,
        "line_end": 1255,
        "excerpt": "Attempt 3/3: connection timed out",
        "availability": "available"
      }
    ],
    "missing_evidence": "The test node's proxy settings at the time of failure are unavailable."
  },
  {
    "agent_analysis_id": 801,
    "agent_analysis_scope": "TESTCASE",
    "case_execution_id": 501,
    "build_id": null,
    "analysis_version": 1,
    "analysis_status": "completed",
    "created_at": "2026-12-17T01:30:00Z",
    "finished_at": "2026-12-17T01:30:12Z",
    "analyzer_version": "rules-1.0/prompt-3/mock-model-v1",
    "category_id": 2,
    "summary": "A request to the test service timed out during the test run.",
    "failure_stage": "Test execution",
    "reasoning_basis": "Three consecutive requests to the test service timed out, suggesting a possible network issue.",
    "next_action": "Check the node's proxy settings and test connectivity to the test service.",
    "evidence_refs": [
      {
        "type": "case_log",
        "url": "https://jenkins.example/job/rocm/7940/artifact/test.log",
        "line_start": 1250,
        "line_end": 1255,
        "excerpt": "Attempt 3/3: connection timed out",
        "availability": "available"
      }
    ],
    "missing_evidence": "The test node's proxy settings at the time of failure are unavailable."
  }
]
```

# manual_review_results —— IQE 人工复核

每条 jenkins_case_executions 行追加一次人工复核；历史行绝不覆盖。

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|review_id|INTEGER，主键|主键（原为 BIGINT）|
|case_execution_id|INTEGER，必填，无|FK → jenkins_case_executions.case_execution_id|
|reviewed_agent_analysis_id|INTEGER，可空，NULL|预留外键。默认 NULL。启用时引用同一测试用例运行的 agent_analysis_results.agent_analysis_id。Writer 校验：非 NULL 时，该分析的 case_execution_id 必须与本行一致且 agent_analysis_scope = TESTCASE|
|category_id|INTEGER，可空，无|确认或变更分类时：FK → issue_categories.category_id|
|review_comment|TEXT，可空，无|除非初次复核原样接受 Agent 的分类：否则给出复核决定或变更原因|
|reviewer_id|TEXT，必填，无|复核人账号 ID（原为 VARCHAR）|
|reviewed_at|TEXT，必填，无|复核时间（UTC）。每次变更追加一条记录。按 reviewed_at、review_id 排序|
|blocking_decision|TEXT，可空，无|CHECK Blocking / Non-blocking / Needs Review，或扩展枚举。NULL 表示无决定|
|reviewed_result|TEXT，可空，无|CHECK PASS / FAIL。NULL 保留 jenkins_case_executions.case_status 的原始状态。若生效结果为 PASS，则 blocking_decision 必须为 NULL|

## 示例

```json
{
  "review_id": 901,
  "case_execution_id": 501,
  "reviewed_agent_analysis_id": null,
  "category_id": 3,
  "review_comment": "The node was using a retired proxy address. The same request succeeded after the proxy settings were corrected, so I classified the failure as Environment.",
  "reviewer_id": "iqe-example",
  "reviewed_at": "2026-12-17T02:00:00Z",
  "blocking_decision": null,
  "reviewed_result": null
}
```

# issue_categories —— 问题分类字典

|**字段**|**类型 / 可空性 / 默认值**|**约束、含义与来源**|
|---|---|---|
|category_id|INTEGER，主键|主键（原为 BIGINT）|
|category_name|TEXT，必填，无|英文分类名。全表唯一（原为 VARCHAR UNIQUE）|
|description|TEXT，必填，无|分类的英文定义及适用场景|
|is_active|INTEGER，必填，1|CHECK 0/1；默认 true/1。停用分类会保留历史引用（原为 BOOLEAN）|

## 示例

```json
[
  {
    "category_id": 1,
    "category_name": "Infrastructure",
    "description": "Covers failures in shared CI services, such as unavailable build agents or scheduler outages.",
    "is_active": true
  },
  {
    "category_id": 2,
    "category_name": "Network",
    "description": "Covers connection timeouts, link outages, and other network failures. Use Environment when the cause is a confirmed node configuration error.",
    "is_active": true
  },
  {
    "category_id": 3,
    "category_name": "Environment",
    "description": "Covers failures caused by incorrect proxy settings, environment variables, or dependency configuration on a test node.",
    "is_active": true
  },
  {
    "category_id": 4,
    "category_name": "Unknown",
    "description": "Analysis is complete, but the available evidence is insufficient to determine the technical category.",
    "is_active": true
  }
]
```

# v_dashboard_case_results —— Dashboard 只读视图

|**列**|**来源**|**说明**|
|---|---|---|
|case_execution_id|e|关联键|
|suite_name / case_name / case_status|e|自动执行结果|
|duration_seconds|e||
|error_details|e|原始报错文本，不做根因分析|
|build_id / build_number / build_result|b||
|kernel_branch / kernel_osdb_build_id / kernel_commit_id|b|上游 2026-12-22 新增进视图，可直接查询（写入方需把批次 kernel 信息冗余填到每个构建行，否则执行行为 NULL）|
|job_id / job_full_name|j||
|instance_id / canonical_base_url|i||
|asic_name / os_name / sku_name / device_name|env|可空|
|agent_analysis_id|a|最新已完成的 TESTCASE 分析；无则为 NULL|
|analysis_version / analysis_status|a||
|agent_category_id|a.category_id||
|summary / failure_stage / next_action|a||
|review_id|r|最新复核；无则为 NULL|
|reviewed_agent_analysis_id|r|可空|
|review_category_id|r.category_id||
|review_comment / reviewer_id / reviewed_at|r||
|blocking_decision / reviewed_result|r||
|effective_category_id|COALESCE(r.category_id, a.category_id)|Dashboard 分类|
|effective_result|COALESCE(r.reviewed_result, e.case_status)|Dashboard 结果；reviewed_result 为 PASS/FAIL 文本，展示层需对照 case_status 枚举归一化|

> （注：原文档注明部分内容由豆包工作 AI 生成）