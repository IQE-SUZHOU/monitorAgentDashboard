# -*- coding: utf-8 -*-
"""上游 StorageAPI 实现（主，D12）。

依赖上游 `src.storage` 包（StorageAPI / models / session_scope），
用法见 /home/amd/monitorAgentDashboardDocs/Database接口说明.md。

能力覆盖策略：
- 上游 API 原生支持的（dashboard 维度过滤、取最新分析/审查、审查追加）
  一律走 StorageAPI；
- 上游 API 暂未覆盖的（D11 字段过滤、日期范围、多 build_id、模糊搜索）
  在同一 Session 上以 SQL 回退实现，待上游提供原生参数后替换；
- 聚合口径与 direct_impl 完全一致（interface.py 模块注释为准）。

本实现只能在能 import 上游 src.storage 包的环境运行（上游仓库内/已安装）；
本地开发环境请用 STORAGE_BACKEND=direct。
"""
from sqlalchemy import String, and_, cast, or_, select

from .config import TRIGGER_JOB_NAMES
from .interface import StorageBackend, StorageError

try:  # 上游统一包；import 失败时给出明确指引而不是裸 traceback
    from src.storage import StorageAPI, session_scope
    from src.storage.models import (AgentAnalysisResult, JenkinsBuild,
                                    JenkinsCaseExecution, JenkinsBuildCause,
                                    JenkinsFetchRun, JenkinsJob,
                                    JenkinsSourceSnapshot, ManualReviewResult)
except ImportError as e:  # pragma: no cover
    StorageAPI = None
    _IMPORT_ERR = e
else:
    _IMPORT_ERR = None


def _require_api():
    if StorageAPI is None:
        raise StorageError(
            "上游 StorageAPI 不可用（%s）。本地开发请设 STORAGE_BACKEND=direct，"
            "或在含 src.storage 包的环境运行。" % _IMPORT_ERR)


class ApiBackend(StorageBackend):
    """主实现：StorageAPI 优先，缺口以 Session SQL 回退。"""

    def __init__(self, database_url):
        _require_api()
        self.database_url = database_url

    # ---- 内部工具 ----

    def _session(self):
        """每次调用开独立 session_scope（正常 commit，异常 rollback）。"""
        return session_scope(database_url=self.database_url) if _takes_url(session_scope) \
            else session_scope()

    # ---- 读 ----

    def dashboard_rows(self, *, build_ids=None, job_full_name=None,
                       branch=None, biz_version=None,
                       date_from=None, date_to=None,
                       suite_name=None, case_name=None,
                       asic_name=None, os_name=None,
                       case_statuses=None, failures_only=False,
                       limit=None, offset=None):
        """上游原生过滤走 api.dashboard；D11/日期/多 build 过滤以 SQL 回退。"""
        _require_api()
        native = {}
        for k, v in (("job_full_name", job_full_name), ("suite_name", suite_name),
                     ("case_name", case_name), ("asic_name", asic_name),
                     ("os_name", os_name)):
            if v is not None:
                native[k] = v
        if failures_only:
            native["failures_only"] = True
        if case_statuses:
            native["case_statuses"] = case_statuses
        if limit:
            native["limit"] = limit
        if offset:
            native["offset"] = offset
        with self._session() as session:
            api = StorageAPI(session)
            rows = api.dashboard.list(**native) if native else api.dashboard.list()
            out = [dict(r) for r in rows]
            want_ids = set(build_ids) if build_ids else None
            if branch is not None or biz_version is not None \
                    or date_from is not None or date_to is not None:
                # D11 字段/日期过滤：上游 API 暂无原生参数，先查 build_id 集合再过滤
                from src.storage.models import JenkinsBuild
                bstmt = select(JenkinsBuild.build_id)
                bconds = []
                if branch is not None:
                    bconds.append(JenkinsBuild.kernel_branch == branch)
                if biz_version is not None:
                    bconds.append(JenkinsBuild.kernel_osdb_build_id == biz_version)
                if date_from is not None:
                    bconds.append(JenkinsBuild.started_at >= date_from)
                if date_to is not None:
                    bconds.append(JenkinsBuild.started_at < date_to)
                ids = {r for (r,) in session.execute(bstmt.where(and_(*bconds)))}
                # 批次属性在 Trigger 上：补上经 trigger_run_id 挂到这些 Trigger 的下游 build
                downstream = {r for (r,) in session.execute(
                    select(JenkinsBuild.build_id)
                    .where(JenkinsBuild.trigger_run_id.in_(ids or [-1])))}
                ids |= downstream
                want_ids = (want_ids & ids) if want_ids else ids
            if want_ids is not None:
                out = [r for r in out if r["build_id"] in want_ids]
            return out

    def builds(self, *, job_full_name=None, build_numbers=None,
               branch=None, biz_version=None,
               date_from=None, date_to=None,
               trigger_only=False, limit=None):
        _require_api()
        from src.storage.models import JenkinsBuild, JenkinsJob
        with self._session() as session:
            stmt = select(JenkinsBuild, JenkinsJob.job_full_name).join(
                JenkinsJob, JenkinsBuild.job_id == JenkinsJob.job_id)
            conds = []
            if job_full_name is not None:
                conds.append(JenkinsJob.job_full_name == job_full_name)
            if build_numbers:
                conds.append(JenkinsBuild.build_number.in_(build_numbers))
            # D11 字段为本地扩展，上游模型就位前直接查列（缺列时回退 JSON 提取）
            if branch is not None:
                conds.append(JenkinsBuild.kernel_branch == branch)
            if biz_version is not None:
                conds.append(JenkinsBuild.kernel_osdb_build_id == biz_version)
            if date_from is not None:
                conds.append(JenkinsBuild.started_at >= date_from)
            if date_to is not None:
                conds.append(JenkinsBuild.started_at < date_to)
            if trigger_only:
                referenced = (select(JenkinsBuild.trigger_run_id)
                              .where(JenkinsBuild.trigger_run_id.isnot(None)).distinct())
                tconds = [JenkinsBuild.build_id.in_(referenced)]
                if TRIGGER_JOB_NAMES:
                    tconds.append(JenkinsBuild.job_id.in_(
                        select(JenkinsJob.job_id)
                        .where(JenkinsJob.job_full_name.in_(TRIGGER_JOB_NAMES))))
                conds.append(or_(*tconds))
            if conds:
                stmt = stmt.where(and_(*conds))
            stmt = stmt.order_by(JenkinsBuild.build_id)
            if limit:
                stmt = stmt.limit(limit)
            return [{"job_full_name": jn, **_row_dict(b)}
                    for b, jn in session.execute(stmt)]

    def build_by_id(self, build_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            row = api.builds.get(build_id)
            return _row_dict(row) if row else None

    def build_causes(self, build_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            rows = api.build_causes.list(build_id=build_id)
            return [_row_dict(r) for r in rows]

    def downstream_builds(self, trigger_build_id):
        _require_api()
        from src.storage.models import JenkinsBuild, JenkinsBuildCause, JenkinsJob
        with self._session() as session:
            stmt = (select(JenkinsBuild, JenkinsJob.job_full_name)
                    .join(JenkinsJob, JenkinsBuild.job_id == JenkinsJob.job_id)
                    .where(or_(
                        JenkinsBuild.build_id.in_(
                            select(JenkinsBuildCause.build_id)
                            .where(JenkinsBuildCause.upstream_build_id == trigger_build_id)),
                        JenkinsBuild.trigger_run_id == trigger_build_id))
                    .order_by(JenkinsBuild.build_id))
            return [{"job_full_name": jn, **_row_dict(b)}
                    for b, jn in session.execute(stmt)]

    def case_execution(self, case_execution_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            row = api.case_executions.get(case_execution_id)
            return _row_dict(row) if row else None

    def case_execution_build_id(self, case_execution_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            e = api.case_executions.get(case_execution_id)
            if not e:
                return None
            snaps = api.source_snapshots.list(source_snapshot_id=e.source_snapshot_id,
                                              limit=1)
            if not snaps:
                return None
            fr = api.fetch_runs.get(snaps[0].fetch_run_id)
            return fr.build_id if fr else None

    def fetch_runs_for_build(self, build_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            return [_row_dict(r) for r in api.fetch_runs.list(build_id=build_id)]

    def source_snapshots(self, fetch_run_id, source_kind=None):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            f = {"fetch_run_id": fetch_run_id}
            if source_kind is not None:
                f["source_kind"] = source_kind
            return [_row_dict(r) for r in api.source_snapshots.list(**f)]

    def latest_analysis_for_case(self, case_execution_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            rows = api.agent_analyses.list(
                case_execution_id=case_execution_id,
                agent_analysis_scope="TESTCASE",
                analysis_status="completed",
                limit=1,
                order_by=(AgentAnalysisResult.analysis_version.desc(),
                          AgentAnalysisResult.agent_analysis_id.desc()))
            return _row_dict(rows[0]) if rows else None

    def latest_review_for_case(self, case_execution_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            rows = api.manual_reviews.list(
                case_execution_id=case_execution_id,
                limit=1,
                order_by=(ManualReviewResult.reviewed_at.desc(),
                          ManualReviewResult.review_id.desc()))
            return _row_dict(rows[0]) if rows else None

    def build_analyses(self, build_id):
        _require_api()
        with self._session() as session:
            api = StorageAPI(session)
            rows = api.agent_analyses.list(
                build_id=build_id, agent_analysis_scope="JOB")
            rows = sorted(rows, key=lambda r: -r.analysis_version)
            return [_row_dict(r) for r in rows]

    def search(self, q, limit=20):
        """上游 API 无模糊查询：以 Session SQL 回退（口径同 direct_impl）。"""
        _require_api()
        from src.storage.models import JenkinsCaseExecution, JenkinsBuild, JenkinsJob
        like = "%" + q + "%"
        with self._session() as session:
            cases = session.execute(
                select(JenkinsCaseExecution)
                .where(or_(JenkinsCaseExecution.suite_name.ilike(like),
                           JenkinsCaseExecution.case_name.ilike(like),
                           JenkinsCaseExecution.error_details.ilike(like)))
                .order_by(JenkinsCaseExecution.case_execution_id.desc())
                .limit(limit)).scalars().all()
            builds = session.execute(
                select(JenkinsBuild, JenkinsJob.job_full_name)
                .join(JenkinsJob, JenkinsBuild.job_id == JenkinsJob.job_id)
                .where(or_(JenkinsBuild.kernel_branch.ilike(like),
                           JenkinsBuild.kernel_commit_id.ilike(like),
                           cast(JenkinsBuild.build_number, String).ilike(like)))
                .order_by(JenkinsBuild.build_id.desc())
                .limit(limit)).all()
            return {"cases": [_row_dict(c) for c in cases],
                    "builds": [{"job_full_name": jn, **_row_dict(b)} for b, jn in builds]}

    # ---- 写 ----

    def append_review(self, *, case_execution_id, reviewer_id,
                      reviewed_result=None, blocking_decision=None,
                      category_id=None, comment=None,
                      reviewed_agent_analysis_id=None):
        _require_api()
        from datetime import datetime, timezone
        with self._session() as session:
            api = StorageAPI(session)
            row = api.manual_reviews.create(ManualReviewResult(
                case_execution_id=case_execution_id,
                reviewer_id=reviewer_id,
                reviewed_result=reviewed_result,
                blocking_decision=blocking_decision,
                category_id=category_id,
                review_comment=comment,
                reviewed_agent_analysis_id=reviewed_agent_analysis_id,
                reviewed_at=datetime.now(timezone.utc)))
            return row.review_id


def _row_dict(obj):
    """ORM 对象 → plain dict（访问层对外只出 dict）。"""
    if obj is None:
        return None
    from sqlalchemy import inspect
    return {c.key: getattr(obj, c.key) for c in inspect(obj).mapper.column_attrs}


def _takes_url(fn):
    import inspect
    try:
        return "database_url" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
