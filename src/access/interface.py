# -*- coding: utf-8 -*-
"""访问层接缝接口（D12）。

约定（两实现必须一致，否则 backup 切换会出现口径漂移）：
- 所有方法返回 plain dict / list[dict]，不返回 ORM 对象；
- "最新分析" = 该执行最新 completed TESTCASE 分析
  （analysis_version DESC, agent_analysis_id DESC，取 1）；
- "最新审查" = reviewed_at DESC, review_id DESC，取 1；
- 审查只追加（D4）：只暴露 append，不提供 update/delete；
- 机器原始结果永不覆盖（D6）：本层无任何写 jenkins_case_executions 的方法；
- 时间参数/返回统一为 aware datetime（UTC）。
"""
from abc import ABC, abstractmethod


class StorageError(RuntimeError):
    pass


class StorageBackend(ABC):

    # ---------------- 读 ----------------

    @abstractmethod
    def dashboard_rows(self, *, build_ids=None, job_full_name=None,
                       branch=None, biz_version=None,
                       date_from=None, date_to=None,
                       suite_name=None, case_name=None,
                       asic_name=None, os_name=None,
                       case_statuses=None, failures_only=False,
                       limit=None, offset=None):
        """v_dashboard_case_results 行级查询（一行 = 一次执行）。

        branch / biz_version / date_from / date_to 通过关联 jenkins_builds
        （D11 字段与 started_at）过滤；其余为视图原生列等值过滤。
        failures_only 等价 case_status IN ('FAILED','REGRESSION')。
        """

    @abstractmethod
    def builds(self, *, job_full_name=None, build_numbers=None,
               branch=None, biz_version=None,
               date_from=None, date_to=None,
               trigger_only=False, limit=None):
        """构建查询，返回 dict 含 D11 字段（kernel_branch/kernel_commit_id/
        kernel_osdb_build_id/trigger_run_id）与 job_full_name。
        trigger_only=True 只返回 Trigger 构建：优先按 trigger_run_id 被引用
        识别，TRIGGER_JOB_NAMES 配置兜底。
        排序口径：按 build_id 升序（两实现一致）；要"最近批次"请自行按
        started_at 排序，不要假定 limit 取到的是最新构建。"""

    @abstractmethod
    def build_by_id(self, build_id):
        """单构建（含 D11 字段与 job_full_name）；无则 None。"""

    @abstractmethod
    def build_causes(self, build_id):
        """该构建的全部原因行（Trigger→下游关系用 upstream_build_id）。"""

    @abstractmethod
    def downstream_builds(self, trigger_build_id):
        """被指定 Trigger 拉起的下游构建（cause.upstream_build_id 或
        builds.trigger_run_id 两条路径取并集，去重）。"""

    @abstractmethod
    def case_execution(self, case_execution_id):
        """单次执行原始行（jenkins_case_executions）；无则 None。"""

    @abstractmethod
    def case_execution_build_id(self, case_execution_id):
        """执行所属 build_id（执行 → 源快照 → 采集批次）；无则 None。
        审查写入后按"执行所在天"失效缓存用（P6）。"""

    @abstractmethod
    def fetch_runs_for_build(self, build_id):
        """该构建的全部采集批次（判断"报告缺失"等构建级事实用）。"""

    @abstractmethod
    def source_snapshots(self, fetch_run_id, source_kind=None):
        """采集批次的源快照；source_kind 过滤（如 'junit' / 'console'）。"""

    @abstractmethod
    def latest_analysis_for_case(self, case_execution_id):
        """该执行最新 completed TESTCASE 分析；无则 None。"""

    @abstractmethod
    def latest_review_for_case(self, case_execution_id):
        """该执行最新审查（reviewed_result 可为 None = 回退态）；无则 None。"""

    @abstractmethod
    def build_analyses(self, build_id):
        """该构建的 JOB 级分析（全部版本）。"""

    @abstractmethod
    def search(self, q, limit=20):
        """全局搜索：返回 {"cases": [...], "builds": [...]}。
        cases 匹配 suite/case/error_details（模糊）；
        builds 匹配 branch/commit_sha/biz_version（模糊/文本）。"""

    # ---------------- 写 ----------------

    @abstractmethod
    def append_review(self, *, case_execution_id, reviewer_id,
                      reviewed_result=None, blocking_decision=None,
                      category_id=None, comment=None,
                      reviewed_agent_analysis_id=None):
        """追加一条人工审查（D3/D4/D7）。reviewed_result=None 即回退态。
        返回新 review_id。这是访问层唯一的写方法。"""

    def append_reviews(self, reviews):
        """批量追加人工审查（整格审查用）：reviews 为 append_review 关键字参数字典列表。
        默认逐条追加；直连实现覆写为单事务原子写。返回 review_id 列表。"""
        return [self.append_review(**kw) for kw in reviews]
