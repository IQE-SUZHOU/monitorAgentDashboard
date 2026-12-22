# Database接口说明

本文档描述 `src/storage` 对统一 schema（见 unified\-database\-design\.md）暴露的读写接口。

- **实现位置**：`src/storage/crud/`

- **统一入口**：`StorageAPI`（绑定一个 SQLAlchemy `Session`）

- **模型**：`src.storage.models`

- **连接 / 建表**：`src.storage.db_init`（`session_scope`、`init_db`）

各基表只提供 **通用 CRUD**（`CRUDBase`），不再提供表级专用方法。业务过滤优先用本表列的 `list`/`count`，或跨表维度的 `query`/`query_count`。

## 1\. 快速开始

```python
from datetime import datetime, timezone

from src.storage import StorageAPI, session_scope
from src.storage.models import IssueCategory

with session_scope() as session:
    api = StorageAPI(session)

    api.issue_categories.create(
        IssueCategory(
            category_name="Network",
            description="Network failures",
            is_active=1,
        )
    )
    rows = api.issue_categories.list(category_name="Network", limit=1)
    print(rows[0].category_id if rows else None)
```

`session_scope()` 在正常结束时 `commit`，异常时 `rollback`。接口内部只 `flush`，不单独 `commit`。

初始化库与表：

```bash
bash src/storage/start_postgres.sh
PYTHONPATH=. python -m src.storage.db_init
```

确保环境变量或仓库根目录 `.env` 中有：

```text
DATABASE_URL=postgresql://jenkins:jenkins@127.0.0.1:5432/LAI_A
```

## 2\. StorageAPI 属性一览

|属性|表 / 视图|写|读|
|---|---|---|---|
|`api.instances`|`jenkins_instances`|✓|✓|
|`api.jobs`|`jenkins_jobs`|✓|✓|
|`api.builds`|`jenkins_builds`|✓|✓|
|`api.build_causes`|`jenkins_build_causes`|✓|✓|
|`api.fetch_runs`|`jenkins_fetch_runs`|✓|✓|
|`api.source_snapshots`|`jenkins_source_snapshots`|✓|✓|
|`api.case_executions`|`jenkins_case_executions`|✓|✓|
|`api.environment_snapshots`|`jenkins_environment_snapshots`|✓|✓|
|`api.resource_observations`|`jenkins_resource_observations`|✓|✓|
|`api.issue_categories`|`issue_categories`|✓|✓|
|`api.agent_analyses`|`agent_analysis_results`|✓|✓|
|`api.manual_reviews`|`manual_review_results`|✓|✓|
|`api.dashboard`|`v_dashboard_case_results`|✗ 只读|✓|

## 3\. 各表通用接口（CRUDBase）

除 `api.dashboard` 外，上表中每个对象都继承 `CRUDBase`。`pk` 为该表主键（多数为 `int`；`fetch_runs` 为 `uuid.UUID`）。

### 3\.1 `create(obj) -> Model`

插入一行，返回带主键的 ORM 对象。

```python
from src.storage.models import JenkinsInstance

inst = api.instances.create(
    JenkinsInstance(
        canonical_base_url="https://jenkins.example/",
        display_name="Example",
        created_at=datetime.now(timezone.utc),
    )
)
print(inst.instance_id)
```

### 3\.2 `create_many(objs) -> list[Model]`

批量插入。

```python
api.issue_categories.create_many([
    IssueCategory(category_name="Infrastructure", description="...", is_active=1),
    IssueCategory(category_name="Unknown", description="...", is_active=1),
])
```

### 3\.3 `get(pk) -> Model | None`

按主键查询。

```python
build = api.builds.get(42)
run = api.fetch_runs.get(fetch_run_uuid)  # UUID 主键
```

### 3\.4 `list(*, limit=100, offset=0, order_by=None, **filters) -> list[Model]`

对本表列做等值过滤 \+ 分页。过滤键必须是该表字段名。

```python
from src.storage.models import JenkinsCaseExecution, JenkinsJob

failed = api.case_executions.list(
    case_status="FAILED",
    limit=50,
    order_by=JenkinsCaseExecution.case_execution_id.desc(),
)
job = api.jobs.list(instance_id=1, job_full_name="folder/test", limit=1)
build = api.builds.list(job_id=job[0].job_id, build_number=7940, limit=1)
snap = api.source_snapshots.list(
    fetch_run_id=run.fetch_run_id,
    source_kind="junit",
    source_path="artifact/junitResult.xml",
    limit=1,
)
cats = api.issue_categories.list(category_name="Network", is_active=1, limit=1)
analyses = api.agent_analyses.list(
    case_execution_id=501,
    agent_analysis_scope="TESTCASE",
    analysis_status="completed",
    limit=10,
)
reviews = api.manual_reviews.list(case_execution_id=501, limit=10)
```

### 3\.5 `count(**filters) -> int`

对本表列等值过滤计数。

```python
n = api.case_executions.count(case_status="FAILED")
```

### 3\.6 `update(pk, **fields) -> Model | None`

按主键更新字段；记录不存在返回 `None`。

```python
api.builds.update(42, build_result="SUCCESS", is_building=0)
api.instances.update(1, display_name="Prod Jenkins")
```

### 3\.7 `delete(pk) -> bool`

按主键删除；成功 `True`，不存在 `False`。有外键子行时可能抛出完整性错误，需按依赖顺序删除。

```python
api.issue_categories.delete(category_id)
```

### 3\.8 `query(...)` / `query_count(...)` — 跨表维度查询

按业务维度过滤；字段不必属于当前表。内部通过 `case_execution → source_snapshot → fetch_run → build → job`（及 `environment_snapshots`）关联。

|参数|类型|含义|
|---|---|---|
|`suite_name`|`str | None`|用例 suite|
|`case_name`|`str | None`|用例名|
|`build_number`|`int | None`|Jenkins 构建号（不是内部 `build_id`）|
|`job_full_name`|`str | None`|完整 job 名|
|`asic_name`|`str | None`|环境 ASIC|
|`os_name`|`str | None`|环境 OS|
|`sku_name`|`str | None`|环境 SKU|
|`device_name`|`str | None`|环境设备名|
|`case_status`|`str | None`|自动化状态|
|`limit` / `offset`|`int`|仅 `query`|

```python
cases = api.case_executions.query(
    case_status="FAILED",
    job_full_name="folder/test",
    asic_name="ExampleASIC",
    build_number=7940,
    limit=100,
)
builds = api.builds.query(os_name="Ubuntu", device_name="device-01")
analyses = api.agent_analyses.query(suite_name="com.example.Suite", case_name="test_timeout")
n = api.manual_reviews.query_count(sku_name="SKU-A", case_status="FAILED")
```

维度查询对各表的语义：

|CRUD|返回内容|
|---|---|
|`case_executions`|命中的执行行|
|`source_snapshots` / `fetch_runs` / `builds` / `jobs` / `instances` / `environment_snapshots`|与命中执行关联的对应实体|
|`build_causes`|命中构建的 causes|
|`resource_observations`|命中 job 上的观察|
|`agent_analyses`|命中 case 的 TESTCASE 分析，或命中 build 的 JOB 分析|
|`manual_reviews`|命中 case 的 review|
|`issue_categories`|上述分析/review 用到的分类|

## 4\. 写入示例

### 4\.1 Agent 分析

```python
from src.storage.models import AgentAnalysisResult

api.agent_analyses.create(
    AgentAnalysisResult(
        agent_analysis_scope="TESTCASE",
        case_execution_id=case.case_execution_id,
        build_id=build.build_id,
        analysis_version=1,
        analysis_status="completed",
        created_at=datetime.now(timezone.utc),
        finished_at=datetime.now(timezone.utc),
        analyzer_version="rules-1.0/prompt-3/model-v1",
        category_id=cat.category_id,
        summary="Timeout talking to test service",
        evidence_refs=[],
    )
)
```

### 4\.2 人工 review（追加，不覆盖历史）

```python
from src.storage.models import ManualReviewResult

api.manual_reviews.create(
    ManualReviewResult(
        case_execution_id=case.case_execution_id,
        reviewed_agent_analysis_id=analysis.agent_analysis_id,
        category_id=env_cat.category_id,
        review_comment="Reclassified as Environment",
        reviewer_id="iqe-example",
        reviewed_at=datetime.now(timezone.utc),
    )
)
```

取某 case 最新分析 / review（用通用 `list` \+ 排序）：

```python
from src.storage.models import AgentAnalysisResult, ManualReviewResult

analyses = api.agent_analyses.list(
    case_execution_id=case.case_execution_id,
    agent_analysis_scope="TESTCASE",
    analysis_status="completed",
    limit=1,
    order_by=(
        AgentAnalysisResult.analysis_version.desc(),
        AgentAnalysisResult.agent_analysis_id.desc(),
    ),
)
latest_analysis = analyses[0] if analyses else None

reviews = api.manual_reviews.list(
    case_execution_id=case.case_execution_id,
    limit=1,
    order_by=(
        ManualReviewResult.reviewed_at.desc(),
        ManualReviewResult.review_id.desc(),
    ),
)
latest_review = reviews[0] if reviews else None
```

## 5\. 视图接口 `api.dashboard` — v\_dashboard\_case\_results

只读。一行对应一个 `case_execution_id`，联接最新 completed TESTCASE 分析与最新人工 review。返回值为 `dict`（不是 ORM）。

### 5\.1 `get_by_case_execution_id(case_execution_id) -> dict | None`

```python
row = api.dashboard.get_by_case_execution_id(501)
print(row["effective_result"], row["effective_category_id"])
```

### 5\.2 `list(...)` / `query(...)`

`query(...)` 与表 CRUD 的维度参数一致，是 `list` 的子集封装。

维度参数：`suite_name`、`case_name`、`build_number`、`job_full_name`、`asic_name`、`os_name`、`sku_name`、`device_name`、`case_status`。

额外参数（仅 `list` / `count`）：

|参数|说明|
|---|---|
|`case_statuses`|多个状态 `IN`|
|`failures_only`|等价于 `FAILED`/`REGRESSION`|
|`job_id` / `instance_id`|内部代理键过滤|
|`effective_category_id` / `effective_result`|展示权威字段|
|`reviewer_id` / `reviewed_after` / `reviewed_before`|review 侧过滤|
|`limit` / `offset`|分页|

```python
rows = api.dashboard.query(
    case_status="FAILED",
    job_full_name="folder/test",
    build_number=7940,
    asic_name="ExampleASIC",
    limit=50,
)
for r in rows:
    print(r["case_name"], r["summary"], r["review_comment"])

failures = api.dashboard.list(failures_only=True, limit=100)
```

### 5\.3 `count(...)` / `query_count(...)`

```python
n = api.dashboard.query_count(case_status="FAILED", os_name="Ubuntu")
```

视图主要列：`case_execution_id`、`suite_name`、`case_name`、`case_status`、`build_number`、`job_full_name`、`asic_name`/`os_name`/`sku_name`/`device_name`、`agent_analysis_id`、`summary`、`review_id`、`effective_category_id`、`effective_result` 等（完整列见设计文档 §14）。

## 6\. 端到端示例

```python
from src.storage import StorageAPI, session_scope
from src.storage.models import AgentAnalysisResult, ManualReviewResult

with session_scope() as session:
    api = StorageAPI(session)

    rows = api.dashboard.query(
        job_full_name="folder/test",
        case_status="FAILED",
        build_number=7940,
    )
    for row in rows:
        analyses = api.agent_analyses.list(
            case_execution_id=row["case_execution_id"],
            agent_analysis_scope="TESTCASE",
            analysis_status="completed",
            limit=1,
            order_by=(
                AgentAnalysisResult.analysis_version.desc(),
                AgentAnalysisResult.agent_analysis_id.desc(),
            ),
        )
        reviews = api.manual_reviews.list(
            case_execution_id=row["case_execution_id"],
            limit=1,
            order_by=(
                ManualReviewResult.reviewed_at.desc(),
                ManualReviewResult.review_id.desc(),
            ),
        )
        print(
            row["case_name"],
            row["effective_result"],
            None if not analyses else analyses[0].summary,
            None if not reviews else reviews[0].reviewer_id,
        )
```

## 7\. 注意事项

1. **事务**：始终在 `session_scope()`（或自行管理的 Session）内使用 `StorageAPI`；离开作用域后对象会过期。

2. **外键**：删除父表前需先处理子表，或接受数据库报错。

3. **追加表**：`manual_review_results`、`jenkins_resource_observations` 业务上应追加；接口虽有 `update`/`delete`，默认勿覆盖历史。

4. **不可变快照**：`jenkins_source_snapshots` 通常只创建与读取。

5. **视图不可写**：不要对 `v_dashboard_case_results` 做 INSERT/UPDATE/DELETE。

6. **样例数据**：`PYTHONPATH=. python -m src.storage.db_insert` 可写入设计文档中的示例流水线，便于联调查询接口。

> （注：部分内容由豆包工作 AI 生成）
