# -*- coding: utf-8 -*-
"""直连实现（backup，D12/D14）：SQLAlchemy + psycopg，目标 PostgreSQL。

表结构从数据库反射（不重复维护 DDL），与上游统一 schema 同源。
聚合口径约定见 interface.py 模块注释。
"""
from sqlalchemy import MetaData, Table, and_, create_engine, delete, insert, or_, select
import threading

from .config import TRIGGER_JOB_NAMES
from .interface import StorageBackend


class DirectBackend(StorageBackend):
    def __init__(self, url):
        self.engine = create_engine(url, pool_pre_ping=True)
        self.meta = MetaData()
        self._t = {}
        self._t_lock = threading.Lock()

    # ---- 内部工具 ----

    def t(self, name, conn):
        """反射并缓存表/视图对象（加锁：并发首次反射注册同一 Table 会冲突）。"""
        tbl = self._t.get(name)
        if tbl is not None:
            return tbl
        with self._t_lock:
            if name not in self._t:
                self._t[name] = Table(name, self.meta, autoload_with=conn)
            return self._t[name]

    def _all(self, stmt):
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(stmt)]

    def _one(self, stmt):
        rows = self._all(stmt)
        return rows[0] if rows else None

    # ---- 读 ----

    def dashboard_rows(self, *, build_ids=None, job_full_name=None,
                       branch=None, biz_version=None,
                       date_from=None, date_to=None,
                       suite_name=None, case_name=None,
                       asic_name=None, os_name=None,
                       case_statuses=None, failures_only=False,
                       limit=None, offset=None):
        with self.engine.connect() as conn:
            v = self.t("v_dashboard_case_results", conn)
            b = self.t("jenkins_builds", conn)
            conds = []
            # branch/biz_version/日期是批次（Trigger）属性：执行挂在下游 build 上，
            # 过滤须覆盖"直接匹配"与"经 trigger_run_id 挂到匹配 Trigger 的下游"两类 build
            batch_conds = []
            if branch is not None:
                batch_conds.append(b.c.kernel_branch == branch)
            if biz_version is not None:
                batch_conds.append(b.c.kernel_osdb_build_id == biz_version)
            if date_from is not None:
                batch_conds.append(b.c.started_at >= date_from)
            if date_to is not None:
                batch_conds.append(b.c.started_at < date_to)
            if batch_conds:
                direct = select(b.c.build_id).where(and_(*batch_conds))
                downstream = select(b.c.build_id).where(
                    b.c.trigger_run_id.in_(direct))
                conds.append(or_(v.c.build_id.in_(direct),
                                 v.c.build_id.in_(downstream)))
            if build_ids:
                conds.append(v.c.build_id.in_(build_ids))
            if job_full_name is not None:
                conds.append(v.c.job_full_name == job_full_name)
            for col, val in ((v.c.suite_name, suite_name), (v.c.case_name, case_name),
                             (v.c.asic_name, asic_name), (v.c.os_name, os_name)):
                if val is not None:
                    conds.append(col == val)
            if failures_only:
                conds.append(v.c.case_status.in_(("FAILED", "REGRESSION")))
            if case_statuses:
                conds.append(v.c.case_status.in_(case_statuses))
            stmt = select(v)
            if conds:
                stmt = stmt.where(and_(*conds))
            stmt = stmt.order_by(v.c.case_execution_id)
            if offset:
                stmt = stmt.offset(offset)
            if limit:
                stmt = stmt.limit(limit)
            return self._all(stmt)

    def builds(self, *, job_full_name=None, build_numbers=None,
               branch=None, biz_version=None,
               date_from=None, date_to=None,
               trigger_only=False, limit=None):
        with self.engine.connect() as conn:
            b = self.t("jenkins_builds", conn)
            j = self.t("jenkins_jobs", conn)
            conds = []
            if job_full_name is not None:
                conds.append(j.c.job_full_name == job_full_name)
            if build_numbers:
                conds.append(b.c.build_number.in_(build_numbers))
            if branch is not None:
                conds.append(b.c.kernel_branch == branch)
            if biz_version is not None:
                conds.append(b.c.kernel_osdb_build_id == biz_version)
            if date_from is not None:
                conds.append(b.c.started_at >= date_from)
            if date_to is not None:
                conds.append(b.c.started_at < date_to)
            if trigger_only:
                referenced = select(b.c.trigger_run_id).where(
                    b.c.trigger_run_id.isnot(None)).distinct()
                tconds = [b.c.build_id.in_(referenced)]
                if TRIGGER_JOB_NAMES:
                    tconds.append(b.c.job_id.in_(
                        select(j.c.job_id).where(j.c.job_full_name.in_(TRIGGER_JOB_NAMES))))
                conds.append(or_(*tconds))
            stmt = select(b, j.c.job_full_name).join(
                j, b.c.job_id == j.c.job_id)
            if conds:
                stmt = stmt.where(and_(*conds))
            stmt = stmt.order_by(b.c.build_id)
            if limit:
                stmt = stmt.limit(limit)
            return self._all(stmt)

    def build_by_id(self, build_id):
        with self.engine.connect() as conn:
            b = self.t("jenkins_builds", conn)
            j = self.t("jenkins_jobs", conn)
            return self._one(
                select(b, j.c.job_full_name).join(
                    j, b.c.job_id == j.c.job_id).where(b.c.build_id == build_id))

    def build_causes(self, build_id):
        with self.engine.connect() as conn:
            c = self.t("jenkins_build_causes", conn)
            return self._all(
                select(c).where(c.c.build_id == build_id)
                .order_by(c.c.cause_index))

    def downstream_builds(self, trigger_build_id):
        with self.engine.connect() as conn:
            b = self.t("jenkins_builds", conn)
            c = self.t("jenkins_build_causes", conn)
            j = self.t("jenkins_jobs", conn)
            by_cause = select(c.c.build_id).where(
                c.c.upstream_build_id == trigger_build_id)
            by_field = select(b.c.build_id).where(
                b.c.trigger_run_id == trigger_build_id)
            stmt = (select(b, j.c.job_full_name)
                    .join(j, b.c.job_id == j.c.job_id)
                    .where(or_(b.c.build_id.in_(by_cause),
                               b.c.build_id.in_(by_field)))
                    .order_by(b.c.build_id))
            return self._all(stmt)

    def case_execution(self, case_execution_id):
        with self.engine.connect() as conn:
            e = self.t("jenkins_case_executions", conn)
            return self._one(
                select(e).where(e.c.case_execution_id == case_execution_id))

    def case_execution_build_id(self, case_execution_id):
        with self.engine.connect() as conn:
            e = self.t("jenkins_case_executions", conn)
            s = self.t("jenkins_source_snapshots", conn)
            f = self.t("jenkins_fetch_runs", conn)
            row = conn.execute(
                select(f.c.build_id)
                .select_from(
                    e.join(s, s.c.source_snapshot_id == e.c.source_snapshot_id)
                     .join(f, f.c.fetch_run_id == s.c.fetch_run_id))
                .where(e.c.case_execution_id == case_execution_id)).first()
            return row[0] if row else None

    def fetch_runs_for_build(self, build_id):
        with self.engine.connect() as conn:
            r = self.t("jenkins_fetch_runs", conn)
            return self._all(
                select(r).where(r.c.build_id == build_id)
                .order_by(r.c.started_at.desc()))

    def source_snapshots(self, fetch_run_id, source_kind=None):
        with self.engine.connect() as conn:
            s = self.t("jenkins_source_snapshots", conn)
            stmt = select(s).where(s.c.fetch_run_id == fetch_run_id)
            if source_kind is not None:
                stmt = stmt.where(s.c.source_kind == source_kind)
            return self._all(stmt.order_by(s.c.source_snapshot_id))

    def latest_analysis_for_case(self, case_execution_id):
        with self.engine.connect() as conn:
            a = self.t("agent_analysis_results", conn)
            return self._one(
                select(a)
                .where(a.c.case_execution_id == case_execution_id,
                       a.c.agent_analysis_scope == "TESTCASE",
                       a.c.analysis_status == "completed")
                .order_by(a.c.analysis_version.desc(), a.c.agent_analysis_id.desc())
                .limit(1))

    def latest_review_for_case(self, case_execution_id):
        with self.engine.connect() as conn:
            r = self.t("manual_review_results", conn)
            return self._one(
                select(r).where(r.c.case_execution_id == case_execution_id)
                .order_by(r.c.reviewed_at.desc(), r.c.review_id.desc())
                .limit(1))

    def build_analyses(self, build_id):
        with self.engine.connect() as conn:
            a = self.t("agent_analysis_results", conn)
            return self._all(
                select(a)
                .where(a.c.build_id == build_id,
                       a.c.agent_analysis_scope == "JOB")
                .order_by(a.c.analysis_version.desc()))

    def search(self, q, limit=20):
        like = "%" + q + "%"
        with self.engine.connect() as conn:
            v = self.t("v_dashboard_case_results", conn)
            b = self.t("jenkins_builds", conn)
            j = self.t("jenkins_jobs", conn)
            cases = self._all(
                select(v).where(or_(v.c.suite_name.ilike(like),
                                    v.c.case_name.ilike(like),
                                    v.c.error_details.ilike(like)))
                .order_by(v.c.case_execution_id.desc()).limit(limit))
            builds = self._all(
                select(b, j.c.job_full_name).join(
                    j, b.c.job_id == j.c.job_id)
                .where(or_(b.c.kernel_branch.ilike(like),
                           b.c.kernel_commit_id.ilike(like),
                           cast_text(b.c.kernel_osdb_build_id).ilike(like),
                           cast_text(b.c.build_number).ilike(like)))
                .order_by(b.c.build_id.desc()).limit(limit))
            return {"cases": cases, "builds": builds}

    # ---- 写 ----

    def _insert_review(self, conn, *, case_execution_id, reviewer_id,
                       reviewed_result=None, blocking_decision=None,
                       category_id=None, comment=None,
                       reviewed_agent_analysis_id=None):
        r = self.t("manual_review_results", conn)
        from sqlalchemy import func
        stmt = (insert(r)
                .values(case_execution_id=case_execution_id,
                        reviewer_id=reviewer_id,
                        reviewed_result=reviewed_result,
                        blocking_decision=blocking_decision,
                        category_id=category_id,
                        review_comment=comment,
                        reviewed_agent_analysis_id=reviewed_agent_analysis_id,
                        reviewed_at=func.now())
                .returning(r.c.review_id))
        return conn.execute(stmt).scalar_one()

    def append_review(self, *, case_execution_id, reviewer_id,
                      reviewed_result=None, blocking_decision=None,
                      category_id=None, comment=None,
                      reviewed_agent_analysis_id=None):
        with self.engine.begin() as conn:
            return self._insert_review(
                conn, case_execution_id=case_execution_id, reviewer_id=reviewer_id,
                reviewed_result=reviewed_result,
                blocking_decision=blocking_decision, category_id=category_id,
                comment=comment,
                reviewed_agent_analysis_id=reviewed_agent_analysis_id)

    def append_reviews(self, reviews):
        """整格审查：同一事务写完所有执行（要么全写、要么全不写）。"""
        if not reviews:
            return []
        with self.engine.begin() as conn:
            return [self._insert_review(conn, **kw) for kw in reviews]


def cast_text(col):
    from sqlalchemy import cast, String
    return cast(col, String)
