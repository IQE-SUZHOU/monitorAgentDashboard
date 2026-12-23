# -*- coding: utf-8 -*-
"""访问层自检：灌最小临时数据 → 逐方法验证 direct_impl → 清理。

用法：.venv/bin/python scripts/check_storage.py
前置：本地 PG 已启动（deploy/start-db.sh）且已建表。
"""
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")

from sqlalchemy import create_engine, delete, insert

from src.access import get_backend
from src.access.config import DATABASE_URL

NOW = datetime(2026, 12, 21, 2, 0, tzinfo=timezone.utc)
MARK = "__smoke__"  # 所有临时数据带此标记，便于清理
SMOKE_RUN_IDS = ["11111111-2222-3333-4444-555555555555"]  # 临时采集批次（含 junit/console 快照）


def main():
    engine = create_engine(DATABASE_URL)
    backend = get_backend()
    print("后端:", type(backend).__name__)

    # ---------- 灌临时数据 ----------
    from sqlalchemy import MetaData, Table, select
    meta = MetaData()
    T = lambda n: Table(n, meta, autoload_with=engine)
    inst, jobs, builds = T("jenkins_instances"), T("jenkins_jobs"), T("jenkins_builds")
    causes, runs = T("jenkins_build_causes"), T("jenkins_fetch_runs")
    snaps, envs = T("jenkins_source_snapshots"), T("jenkins_environment_snapshots")
    exe, ana, rev = T("jenkins_case_executions"), T("agent_analysis_results"), T("manual_review_results")

    with engine.begin() as conn:
        conn.execute(delete(rev).where(rev.c.reviewer_id == "smoke-checker"))
        conn.execute(delete(ana).where(ana.c.analyzer_version == "smoke"))
        conn.execute(delete(exe).where(exe.c.source_execution_id.like("smoke-check%")))
        conn.execute(delete(envs).where(envs.c.asic_name == MARK))
        conn.execute(delete(snaps).where(snaps.c.fetch_run_id.in_(SMOKE_RUN_IDS)))
        conn.execute(delete(runs).where(runs.c.request_key.like("smoke-check%")))
        conn.execute(delete(causes).where(causes.c.upstream_job_full_name == MARK + "-trigger"))
        # 先删下游（trigger_run_id 引用 Trigger），再删 Trigger 本身
        conn.execute(delete(builds).where(builds.c.trigger_run_id.in_(
            select(builds.c.build_id).where(builds.c.kernel_branch == MARK))))
        conn.execute(delete(builds).where(builds.c.kernel_branch == MARK))
        conn.execute(delete(jobs).where(jobs.c.job_full_name.like(MARK + "%")))
        conn.execute(delete(inst).where(inst.c.canonical_base_url == "http://" + MARK + ".test"))

        conn.execute(insert(inst).values(
            canonical_base_url="http://" + MARK + ".test", created_at=NOW))
        inst_id = conn.execute(select(inst.c.instance_id).where(
            inst.c.canonical_base_url == "http://" + MARK + ".test")).scalar_one()
        conn.execute(insert(jobs).values(
            instance_id=inst_id, job_full_name=MARK + "-trigger",
            source_id=MARK + "-t", first_seen_at=NOW))
        trig_job = conn.execute(select(jobs.c.job_id).where(
            jobs.c.job_full_name == MARK + "-trigger")).scalar_one()
        conn.execute(insert(jobs).values(
            instance_id=inst_id, job_full_name=MARK + "-rocm",
            source_id=MARK + "-r", first_seen_at=NOW))
        rocm_job = conn.execute(select(jobs.c.job_id).where(
            jobs.c.job_full_name == MARK + "-rocm")).scalar_one()
        conn.execute(insert(builds).values(
            job_id=trig_job, build_number=2116, build_result="SUCCESS",
            started_at=NOW, duration_ms=300000, first_seen_at=NOW,
            last_observed_at=NOW, kernel_branch=MARK, kernel_osdb_build_id=11037,
            kernel_commit_id="abc1234"))
        trig_build = conn.execute(select(builds.c.build_id).where(
            builds.c.build_number == 2116,
            builds.c.kernel_branch == MARK)).scalar_one()
        conn.execute(insert(builds).values(
            job_id=rocm_job, build_number=7940, build_result="UNSTABLE",
            started_at=NOW + timedelta(minutes=5), duration_ms=1800000,
            first_seen_at=NOW, last_observed_at=NOW,
            trigger_run_id=trig_build))
        rocm_build = conn.execute(select(builds.c.build_id).where(
            builds.c.build_number == 7940, builds.c.trigger_run_id == trig_build)).scalar_one()
        conn.execute(insert(causes).values(
            build_id=rocm_build, cause_index=0,
            upstream_job_full_name=MARK + "-trigger", upstream_build_number=2116,
            upstream_build_id=trig_build, raw_json={}))
        conn.execute(insert(runs).values(
            fetch_run_id="11111111-2222-3333-4444-555555555555",
            build_id=rocm_build, request_key="smoke-check-1",
            request_sha256="a" * 64, collector_version="0.1.0",
            started_at=NOW, finished_at=NOW + timedelta(minutes=30),
            fetch_state="complete"))
        conn.execute(insert(snaps).values(
            fetch_run_id="11111111-2222-3333-4444-555555555555",
            source_kind="junit", source_path="smoke-check", captured_at=NOW,
            http_status_code=200, availability_state="available",
            payload_json={}))
        # 证据/日志类快照：正文不落 payload_json，走 blob_uri + 保留字节数
        conn.execute(insert(snaps).values(
            fetch_run_id="11111111-2222-3333-4444-555555555555",
            source_kind="console", source_path="consoleText", captured_at=NOW,
            http_status_code=None, availability_state="available",
            payload_json={"lines": 2}, blob_uri="file:///tmp/smoke-console.txt",
            original_bytes=24, retained_bytes=24, is_truncated=0))
        snap_id = conn.execute(select(snaps.c.source_snapshot_id).where(
            snaps.c.source_path == "smoke-check")).scalar_one()
        conn.execute(insert(envs).values(
            fetch_run_id="11111111-2222-3333-4444-555555555555",
            provenance_json={}, asic_name=MARK, os_name="ubuntu24.04"))
        conn.execute(insert(exe).values(
            source_snapshot_id=snap_id, suite_index=0, case_index=0,
            source_execution_id="smoke-check:0:0", suite_name="hip",
            case_name="hip-test", case_status="FAILED",
            duration_seconds=42.5, error_details="rc=1", raw_case_json={}))
        case_id = conn.execute(select(exe.c.case_execution_id).where(
            exe.c.source_execution_id == "smoke-check:0:0")).scalar_one()
        conn.execute(insert(ana).values(
            agent_analysis_scope="TESTCASE", case_execution_id=case_id,
            build_id=None, analysis_version=1, analysis_status="completed",
            created_at=NOW, finished_at=NOW + timedelta(seconds=12),
            analyzer_version="smoke", summary="timeout talking to test service",
            evidence_refs=[]))
    print("临时数据已灌入 case_execution_id =", case_id)

    ok = 0
    def check(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        ok += 1 if cond else 0
        if not cond:
            raise SystemExit(1)

    # ---------- 验证 ----------
    trigs = backend.builds(trigger_only=True, branch=MARK)
    check("trigger 识别（trigger_run_id 路径）", len(trigs) == 1 and trigs[0]["build_number"] == 2116)
    check("D11 上游字段可读", trigs[0]["kernel_branch"] == MARK and trigs[0]["kernel_osdb_build_id"] == 11037
          and trigs[0]["kernel_commit_id"] == "abc1234")

    downs = backend.downstream_builds(trig_build)
    check("下游 fan-out（causes + trigger_run_id 并集）",
          len(downs) == 1 and downs[0]["build_number"] == 7940)

    rows = backend.dashboard_rows(branch=MARK)
    check("dashboard_rows 按 branch 过滤", len(rows) == 1 and rows[0]["case_name"] == "hip-test")
    check("生效结果初始 = 机器结果", rows[0]["effective_result"] == "FAILED")
    check("视图带出最新分析", rows[0]["summary"] == "timeout talking to test service")
    check("视图带出环境", rows[0]["asic_name"] == MARK)

    la = backend.latest_analysis_for_case(case_id)
    check("latest_analysis_for_case", la is not None and la["analysis_version"] == 1)
    lr = backend.latest_review_for_case(case_id)
    check("latest_review_for_case 无审查时 None", lr is None)

    rid = backend.append_review(case_execution_id=case_id, reviewer_id="smoke-checker",
                                reviewed_result="PASS", comment="确认误报")
    lr = backend.latest_review_for_case(case_id)
    check("append_review 返回 id 且最新审查=PASS", lr is not None and lr["review_id"] == rid
          and lr["reviewed_result"] == "PASS")
    rows = backend.dashboard_rows(branch=MARK)
    check("审查后生效结果=PASS（D6）", rows[0]["effective_result"] == "PASS")

    backend.append_review(case_execution_id=case_id, reviewer_id="smoke-checker",
                          reviewed_result=None, comment="回退到机器原始结果")
    rows = backend.dashboard_rows(branch=MARK)
    check("回退后生效结果恢复 FAILED（D7）", rows[0]["effective_result"] == "FAILED")
    lr = backend.latest_review_for_case(case_id)
    check("最新审查为回退态（reviewed_result=None）", lr["reviewed_result"] is None)

    s_case = backend.search("hip-test")
    s_build = backend.search(MARK)
    check("search 用例名命中", len(s_case["cases"]) >= 1)
    check("search branch/commit 命中构建", len(s_build["builds"]) >= 1)

    ce = backend.case_execution(case_id)
    check("case_execution 原始行 case_status 未被覆盖", ce["case_status"] == "FAILED")
    snaps2 = backend.source_snapshots("11111111-2222-3333-4444-555555555555", source_kind="junit")
    check("source_snapshots 按 kind 过滤", len(snaps2) == 1)
    cons = backend.source_snapshots("11111111-2222-3333-4444-555555555555",
                                    source_kind="console")
    check("console 快照可读回（blob_uri + 保留字节数，不伪造 http 状态）",
          len(cons) == 1 and cons[0]["blob_uri"] == "file:///tmp/smoke-console.txt"
          and cons[0]["retained_bytes"] == 24 and cons[0]["http_status_code"] is None)

    # ---------- 清理 ----------
    with engine.begin() as conn:
        conn.execute(delete(rev).where(rev.c.reviewer_id == "smoke-checker"))
        conn.execute(delete(ana).where(ana.c.analyzer_version == "smoke"))
        conn.execute(delete(exe).where(exe.c.source_execution_id.like("smoke-check%")))
        conn.execute(delete(envs).where(envs.c.asic_name == MARK))
        conn.execute(delete(snaps).where(snaps.c.fetch_run_id.in_(SMOKE_RUN_IDS)))
        conn.execute(delete(runs).where(runs.c.request_key.like("smoke-check%")))
        conn.execute(delete(causes).where(causes.c.upstream_job_full_name == MARK + "-trigger"))
        # 先删下游（trigger_run_id 引用 Trigger），再删 Trigger 本身
        conn.execute(delete(builds).where(builds.c.trigger_run_id.in_(
            select(builds.c.build_id).where(builds.c.kernel_branch == MARK))))
        conn.execute(delete(builds).where(builds.c.kernel_branch == MARK))
        conn.execute(delete(jobs).where(jobs.c.job_full_name.like(MARK + "%")))
        conn.execute(delete(inst).where(inst.c.canonical_base_url == "http://" + MARK + ".test"))
    print("临时数据已清理。全部 %d 项检查通过。" % ok)


if __name__ == "__main__":
    main()
