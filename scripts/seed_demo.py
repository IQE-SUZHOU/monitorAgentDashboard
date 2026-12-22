# -*- coding: utf-8 -*-
"""灌紧凑演示数据（新 schema），供 P4 页面验证与联调。

场景（对齐上游验收样本 Trigger #2116 / Job #7940 的形态）：
- Trigger #2116（dev/dkms-7.3，业务版本 11037）拉起 3 个下游 build：
  · bare-metal-rocm #7940：UNSTABLE，有 junit，8 条执行（含 1 组重跑：hip-test MI300 先败后过）
  · dockers-rocm  #950 ：SUCCESS，有 junit，2 条执行（1 过 1 跳过）
  · bare-metal-rocm #7934：ABORTED，无 junit → 报告缺失 + JOB 级异常分析（环境准备失败）
用法：.venv/bin/python scripts/seed_demo.py [--force]（--force 先清旧演示数据）
"""
import sys
import uuid
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")
from sqlalchemy import MetaData, Table, create_engine, delete, insert, select

from src.access.config import DATABASE_URL

URL = "http://jenkins-demo.local"
TRIG_RUN = "aaaaaaaa-0000-0000-0000-000000000001"
ROCM_RUN = "bbbbbbbb-0000-0000-0000-000000000002"
DOCK_RUN = "cccccccc-0000-0000-0000-000000000003"
ABORT_RUN = "dddddddd-0000-0000-0000-000000000004"

engine = create_engine(DATABASE_URL)
meta = MetaData()
T = lambda n: Table(n, meta, autoload_with=engine, extend_existing=True)


def now():
    return datetime.now(timezone.utc).replace(hour=2, minute=0, second=0, microsecond=0)


def clean(conn):
    """按外键倒序清理演示数据。"""
    inst = T("jenkins_instances")
    ids = [r for r in conn.execute(select(inst.c.instance_id).where(inst.c.canonical_base_url == URL))]
    if not ids:
        return False
    inst_id = ids[0][0]
    jobs = T("jenkins_jobs")
    job_ids = [r[0] for r in conn.execute(select(jobs.c.job_id).where(jobs.c.instance_id == inst_id))]
    builds = T("jenkins_builds")
    build_ids = [r[0] for r in conn.execute(select(builds.c.build_id).where(builds.c.job_id.in_(job_ids or [-1])))]
    conn.execute(delete(T("manual_review_results")).where(
        T("manual_review_results").c.case_execution_id.in_(
            select(T("jenkins_case_executions").c.case_execution_id).where(
                T("jenkins_case_executions").c.source_snapshot_id.in_(
                    select(T("jenkins_source_snapshots").c.source_snapshot_id).where(
                        T("jenkins_source_snapshots").c.fetch_run_id.in_(
                            [TRIG_RUN, ROCM_RUN, DOCK_RUN, ABORT_RUN])))))))
    conn.execute(delete(T("agent_analysis_results")).where(
        T("agent_analysis_results").c.build_id.in_(build_ids or [-1])))
    conn.execute(delete(T("jenkins_case_executions")).where(
        T("jenkins_case_executions").c.source_snapshot_id.in_(
            select(T("jenkins_source_snapshots").c.source_snapshot_id).where(
                T("jenkins_source_snapshots").c.fetch_run_id.in_([ROCM_RUN, DOCK_RUN, ABORT_RUN])))))
    conn.execute(delete(T("jenkins_environment_snapshots")).where(
        T("jenkins_environment_snapshots").c.fetch_run_id.in_([ROCM_RUN, DOCK_RUN, ABORT_RUN])))
    conn.execute(delete(T("jenkins_resource_observations")).where(
        T("jenkins_resource_observations").c.job_id.in_(job_ids or [-1])))
    conn.execute(delete(T("jenkins_source_snapshots")).where(
        T("jenkins_source_snapshots").c.fetch_run_id.in_([TRIG_RUN, ROCM_RUN, DOCK_RUN, ABORT_RUN])))
    conn.execute(delete(T("jenkins_fetch_runs")).where(
        T("jenkins_fetch_runs").c.fetch_run_id.in_([TRIG_RUN, ROCM_RUN, DOCK_RUN, ABORT_RUN])))
    conn.execute(delete(T("jenkins_build_causes")).where(
        T("jenkins_build_causes").c.build_id.in_(build_ids or [-1])))
    conn.execute(delete(builds).where(builds.c.job_id.in_(job_ids or [-1])))
    conn.execute(delete(jobs).where(jobs.c.instance_id == inst_id))
    conn.execute(delete(inst).where(inst.c.instance_id == inst_id))
    return True


def seed(conn):
    t = now()
    inst, jobs, builds = T("jenkins_instances"), T("jenkins_jobs"), T("jenkins_builds")
    causes, runs = T("jenkins_build_causes"), T("jenkins_fetch_runs")
    snaps, envs = T("jenkins_source_snapshots"), T("jenkins_environment_snapshots")
    exe, ana = T("jenkins_case_executions"), T("agent_analysis_results")

    conn.execute(insert(inst).values(canonical_base_url=URL, display_name="演示 Jenkins", created_at=t))
    inst_id = conn.execute(select(inst.c.instance_id).where(inst.c.canonical_base_url == URL)).scalar_one()

    def add_job(name, sid):
        conn.execute(insert(jobs).values(instance_id=inst_id, job_full_name=name,
                                         source_id=sid, first_seen_at=t))
        return conn.execute(select(jobs.c.job_id).where(jobs.c.job_full_name == name)).scalar_one()

    trig_job = add_job("rsl-daily-trigger", "demo-trigger")
    rocm_job = add_job("bare-metal-rocm", "demo-rocm")
    dock_job = add_job("dockers-rocm", "demo-dockers")

    conn.execute(insert(builds).values(
        job_id=trig_job, build_number=2116, build_result="SUCCESS", is_building=0,
        started_at=t, duration_ms=300000, first_seen_at=t, last_observed_at=t,
        kernel_branch="dev/dkms-7.3", kernel_osdb_build_id=11037,
        kernel_commit_id="35841d3e"))
    trig_build = conn.execute(select(builds.c.build_id).where(
        builds.c.job_id == trig_job, builds.c.build_number == 2116)).scalar_one()

    # 下游三个 build（trigger_run_id + causes 双路径都写，验证 fan-out 并集）
    # kernel 字段冗余填充到每个 build 行（上游口径：视图可直接查询）
    KB, KO, KC = "dev/dkms-7.3", 11037, "35841d3e"
    conn.execute(insert(builds).values(
        job_id=rocm_job, build_number=7940, build_result="UNSTABLE", is_building=0,
        started_at=t + timedelta(minutes=5), duration_ms=1800000,
        first_seen_at=t, last_observed_at=t, trigger_run_id=trig_build,
        kernel_branch=KB, kernel_osdb_build_id=KO, kernel_commit_id=KC))
    rocm_build = conn.execute(select(builds.c.build_id).where(
        builds.c.job_id == rocm_job, builds.c.build_number == 7940)).scalar_one()
    conn.execute(insert(builds).values(
        job_id=dock_job, build_number=950, build_result="SUCCESS", is_building=0,
        started_at=t + timedelta(minutes=5), duration_ms=2400000,
        first_seen_at=t, last_observed_at=t, trigger_run_id=trig_build,
        kernel_branch=KB, kernel_osdb_build_id=KO, kernel_commit_id=KC))
    dock_build = conn.execute(select(builds.c.build_id).where(
        builds.c.job_id == dock_job, builds.c.build_number == 950)).scalar_one()
    conn.execute(insert(builds).values(
        job_id=rocm_job, build_number=7934, build_result="ABORTED", is_building=0,
        started_at=t + timedelta(minutes=3), duration_ms=120000,
        first_seen_at=t, last_observed_at=t, trigger_run_id=trig_build,
        kernel_branch=KB, kernel_osdb_build_id=KO, kernel_commit_id=KC))
    abort_build = conn.execute(select(builds.c.build_id).where(
        builds.c.job_id == rocm_job, builds.c.build_number == 7934)).scalar_one()

    for b in (rocm_build, dock_build, abort_build):
        conn.execute(insert(causes).values(
            build_id=b, cause_index=0, upstream_job_full_name="rsl-daily-trigger",
            upstream_build_number=2116, upstream_build_id=trig_build,
            raw_json={"_class": "hudson.model.cause.UpstreamCause"}))

    # 采集批次 + junit 快照
    conn.execute(insert(runs).values(
        fetch_run_id=ROCM_RUN, build_id=rocm_build, request_key="demo-rocm-7940",
        request_sha256="b" * 64, collector_version="0.1.0",
        started_at=t, finished_at=t + timedelta(minutes=30), fetch_state="complete"))
    conn.execute(insert(runs).values(
        fetch_run_id=DOCK_RUN, build_id=dock_build, request_key="demo-dock-950",
        request_sha256="c" * 64, collector_version="0.1.0",
        started_at=t, finished_at=t + timedelta(minutes=40), fetch_state="complete"))
    # 7934 中止：只有一条 metadata 批次，无 junit → 报告缺失
    conn.execute(insert(runs).values(
        fetch_run_id=ABORT_RUN, build_id=abort_build, request_key="demo-rocm-7934",
        request_sha256="d" * 64, collector_version="0.1.0",
        started_at=t, finished_at=t + timedelta(minutes=2), fetch_state="complete"))

    rocm_snap = conn.execute(insert(snaps).values(
        fetch_run_id=ROCM_RUN, source_kind="junit", source_path="testReport/api/json",
        captured_at=t, http_status_code=200, availability_state="available",
        payload_json={"suites": 1}).returning(snaps.c.source_snapshot_id)).scalar_one()
    dock_snap = conn.execute(insert(snaps).values(
        fetch_run_id=DOCK_RUN, source_kind="junit", source_path="testReport/api/json",
        captured_at=t, http_status_code=200, availability_state="available",
        payload_json={"suites": 1}).returning(snaps.c.source_snapshot_id)).scalar_one()
    conn.execute(insert(snaps).values(
        fetch_run_id=ABORT_RUN, source_kind="metadata", source_path="api/json",
        captured_at=t, http_status_code=200, availability_state="available",
        payload_json={"result": "ABORTED"}))

    # 环境快照
    conn.execute(insert(envs).values(
        fetch_run_id=ROCM_RUN, provenance_json={"hw": "hw_info.csv"},
        asic_name="MI300", os_name="ubuntu24.04-hwe",
        sku_name="gigabyte-g593-e1-3c", device_name="gigabyte-g593-e1-3c"))
    conn.execute(insert(envs).values(
        fetch_run_id=DOCK_RUN, provenance_json={"hw": "hw_info.csv"},
        asic_name="MI355X", os_name="sles15.6",
        sku_name="asrock-tw300-e3-2b", device_name="asrock-tw300-e3-2b"))
    conn.execute(insert(envs).values(
        fetch_run_id=ABORT_RUN, provenance_json={},
        asic_name="MI300", os_name="ubuntu24.04-hwe"))

    # 执行记录：rocm #7940（8 条：hip MI300 重跑对、kfd 失败、其余通过）
    cases = [
        # (suite, case, status, dur, err)
        ("hip", "hip-test", "FAILED", 42.5, "hip-test failed in one or more phases (rc=1)"),
        ("hip", "hip-test", "PASSED", 38.0, None),          # 重跑后通过（同格最新=pass，执行口径仍计 1 败）
        ("rocblas", "rocblas-test", "PASSED", 120.1, None),
        ("kfd", "kfd-test", "FAILED", 121.0, "kfd-test: queue eviction timeout after 120s"),
        ("rocfft", "rocfft-test", "PASSED", 95.2, None),
        ("pytorch", "pytorch-smoke", "PASSED", 60.0, None),
        ("jax", "jax-smoke", "PASSED", 88.0, None),
        ("onnxrt", "onnxrt-smoke", "PASSED", 55.0, None),
    ]
    case_ids = []
    for i, (suite, case, status, dur, err) in enumerate(cases):
        conn.execute(insert(exe).values(
            source_snapshot_id=rocm_snap, suite_index=0, case_index=i,
            source_execution_id="demo:%d:%d" % (0, i), suite_name=suite, case_name=case,
            case_status=status, duration_seconds=dur,
            execution_started_at=t + timedelta(seconds=i * 60),
            execution_finished_at=t + timedelta(seconds=i * 60 + int(dur)),
            error_details=err, raw_case_json={"name": case}))
        case_ids.append(conn.execute(select(exe.c.case_execution_id).where(
            exe.c.source_execution_id == "demo:%d:%d" % (0, i))).scalar_one())

    # dockers #950（2 条：1 过 1 跳过）
    for i, (suite, case, status) in enumerate([
            ("vaapi", "vaapi-decode-test", "PASSED"),
            ("ffmpeg", "ffmpeg-transcode-test", "SKIPPED")]):
        conn.execute(insert(exe).values(
            source_snapshot_id=dock_snap, suite_index=0, case_index=i,
            source_execution_id="demo-dock:%d" % i, suite_name=suite, case_name=case,
            case_status=status, duration_seconds=30.0, raw_case_json={"name": case}))

    # TESTCASE 分析：hip-test 第一次失败（case_ids[0]）
    conn.execute(insert(ana).values(
        agent_analysis_scope="TESTCASE", case_execution_id=case_ids[0],
        build_id=None, analysis_version=1, analysis_status="completed",
        created_at=t + timedelta(minutes=31), finished_at=t + timedelta(minutes=31, seconds=12),
        analyzer_version="rules-1.0/prompt-3/demo-model-v1",
        summary="hip-test 至少一个执行阶段返回错误码 1，疑似 GPU 侧执行异常。",
        failure_stage="执行阶段（rc=1）",
        reasoning_basis="错误码来自测试执行阶段而非环境准备；重跑后通过，疑似偶发。",
        next_action="打开用例详情定位失败阶段与子用例，再查归档日志首条失败断言。",
        evidence_refs=[{"type": "case_log", "excerpt": "Attempt 3/3: connection timed out",
                        "availability": "available"}],
        missing_evidence="具体失败的子用例、断言内容与对应日志。"))
    # JOB 级分析：7934 中止（Job 异常演示）
    conn.execute(insert(ana).values(
        agent_analysis_scope="JOB", build_id=abort_build, analysis_version=1,
        analysis_status="completed", created_at=t + timedelta(minutes=3),
        finished_at=t + timedelta(minutes=4),
        analyzer_version="rules-1.0/prompt-3/demo-model-v1",
        summary="环境准备失败：GPU 直通设备未就绪（测试未开始），构建被中止。",
        failure_stage="环境准备", next_action="检查节点 GPU 直通状态后重新触发。",
        evidence_refs=[]))
    return case_ids


def main():
    force = "--force" in sys.argv
    with engine.begin() as conn:
        existed = clean(conn)
        if existed and not force:
            print("演示数据已存在。如需重建加 --force。")
            return
        ids = seed(conn)
    print("演示数据已灌入：Trigger #2116 + 3 下游 build + 10 执行 + 2 分析。")
    print("hip-test 首次失败 case_execution_id =", ids[0])


if __name__ == "__main__":
    main()
