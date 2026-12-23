# -*- coding: utf-8 -*-
"""灌紧凑演示数据（新 schema），供 P4 页面验证与联调。

场景（对齐上游验收样本 Trigger #2116 / Job #7940 的形态）：
- Trigger #2116（dev/dkms-7.3，业务版本 11037）拉起 3 个下游 build：
  · bare-metal-rocm #7940：UNSTABLE，有 junit，8 条执行（含 1 组重跑：hip-test MI300 先败后过）
  · dockers-rocm  #950 ：SUCCESS，有 junit，2 条执行（1 过 1 跳过）
  · bare-metal-rocm #7934：ABORTED，无 junit → 报告缺失 + JOB 级异常分析（环境准备失败）
每个下游 build 各有一份 Jenkins 控制台日志（含 #7934：中止于测试开始前，只有控制台日志），
失败 build 另有 dmesg.txt / rocm-smi.txt 两份归档产物；正文写成保留对象（var/demo-blobs）。
用法：.venv/bin/python scripts/seed_demo.py [--force]（--force 先清旧演示数据）
"""
import os
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, ".")
from sqlalchemy import (MetaData, Table, create_engine, delete, insert,
                        or_, select)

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


# ---- 证据与日志的保留对象（演示 blob）----
# 与 scripts/seed_full.py、src/app/reads.py 同一锚点（仓库根 + DEMO_BLOB_DIR），
# 避免"在别的目录跑 seed → 服务端读不到保留对象"。
BLOB_DIR = (Path(__file__).resolve().parents[1] /
            os.environ.get("DEMO_BLOB_DIR", "var/demo-blobs")).resolve()
CONSOLE_PATH = "consoleText"                       # 我方先行口径（上游未定名）
ARTIFACT_PATHS = ("logs/dmesg.txt", "logs/rocm-smi.txt")


DEMO_PREFIX = "demo-compact"        # 与 seed_full 的保留对象分开（同 URL 的两套演示数据）


def blob_rel_job(job, number, rel):
    # 加数据集前缀：两套演示数据都用 bare-metal-rocm #7940 这类编号，
    # 不加前缀会互相覆盖同一个保留对象（库里记的字节数就对不上文件了）
    return "%s/builds/%s/%d/%s" % (DEMO_PREFIX, job, number, rel.replace("/", "_"))


def write_blob(rel, text):
    """写一个不可变保留对象，返回 (blob_uri, 字节数)。自己写的对象，
    所以 original/retained 字节数都是已知事实（不是估计值）。"""
    p = BLOB_DIR / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    p.write_bytes(data)
    return "file://" + str(p.resolve()), len(data)


def clean_blobs():
    """只清自己这份数据集的保留对象，不动 seed_full 写的 builds/。"""
    d = BLOB_DIR / DEMO_PREFIX
    if d.is_dir():
        shutil.rmtree(d)


def demo_console(cases, result="UNSTABLE", aborted=False):
    """演示控制台日志正文，返回 (正文, {用例名: (行号起, 行号止)})。
    行号来自这份正文的真实行号，与 evidence_refs 里的 line_start/line_end 同源。"""
    lines = ['Started by upstream project "rsl-daily-trigger" build number 2116',
             "Running on node gpu-node-07",
             "Checking out dev/dkms-7.3 @ 35841d3e",
             "Preparing test environment: MI300 / ubuntu24.04-hwe"]
    marks = {}
    if aborted:
        start = len(lines) + 1
        lines += ["ERROR: amdgpu: GPU passthrough device /dev/shm/amdgpu0 not ready",
                  "ERROR: environment preparation failed before test start",
                  "Aborted by rsl-daily-trigger (no test report produced)"]
        marks["__job__"] = (start, len(lines))
        return "\n".join(lines) + "\n", marks
    for suite, case, status, dur, err in cases:
        start = len(lines) + 1
        lines.append("Executing %s (%s)" % (case, suite))
        if status == "FAILED":
            lines.append("ERROR: " + (err or "test failed"))
            lines.append("Collecting artifacts: logs/dmesg.txt logs/rocm-smi.txt")
        elif status == "SKIPPED":
            lines.append("SKIPPED: no matching configuration for %s" % case)
        else:
            lines.append("PASS: %s finished in %.1fs" % (case, dur))
        marks.setdefault(case, (start, len(lines)))
    lines.append("Collecting testReport/api/json")
    lines.append("Finished: " + result)
    return "\n".join(lines) + "\n", marks


def demo_dmesg():
    return "\n".join([
        "[  12.401233] amdgpu 0000:00:00.0: amdgpu: GPU reset begin!",
        "[  12.900112] amdgpu 0000:00:00.0: amdgpu: queue eviction timeout (120s)",
        "[  13.112004] kfd kfd: node 1 lost signal mailbox",
        "[  13.998721] amdgpu 0000:00:00.0: amdgpu: GPU reset ended",
    ]) + "\n"


def demo_rocm_smi():
    return "\n".join([
        "GPU-0  0000:00:00.0  MI300  45°C  100%  12.0W  VRAM 96GB  used 61.2GB",
        "GPU-1  0000:40:00.0  MI300  43°C  100%  11.8W  VRAM 96GB  used 60.8GB",
        "WARN: GPU-0 busy while kfd-test requested exclusive access",
    ]) + "\n"


def exists(conn):
    """演示实例是否已存在（只读判断，不动数据）。"""
    return bool(conn.execute(select(T("jenkins_instances").c.instance_id).where(
        T("jenkins_instances").c.canonical_base_url == URL)).first())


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
    conn.execute(delete(T("agent_analysis_results")).where(or_(
        # JOB 级分析挂在 build 上
        T("agent_analysis_results").c.build_id.in_(build_ids or [-1]),
        # TESTCASE 级分析挂在执行上（build_id 为 NULL，只按 build 删会漏 → FK 报错）
        T("agent_analysis_results").c.case_execution_id.in_(
            select(T("jenkins_case_executions").c.case_execution_id).where(
                T("jenkins_case_executions").c.source_snapshot_id.in_(
                    select(T("jenkins_source_snapshots").c.source_snapshot_id).where(
                        T("jenkins_source_snapshots").c.fetch_run_id.in_(
                            [ROCM_RUN, DOCK_RUN, ABORT_RUN]))))))))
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
    dock_cases = [("vaapi", "vaapi-decode-test", "PASSED"),
                  ("ffmpeg", "ffmpeg-transcode-test", "SKIPPED")]
    for i, (suite, case, status) in enumerate(dock_cases):
        conn.execute(insert(exe).values(
            source_snapshot_id=dock_snap, suite_index=0, case_index=i,
            source_execution_id="demo-dock:%d" % i, suite_name=suite, case_name=case,
            case_status=status, duration_seconds=30.0, raw_case_json={"name": case}))

    # 控制台日志：三个下游 build 各一份（正文写成保留对象，不进 payload_json）。
    # #7934 中止于测试开始之前，没有 junit，只有这份控制台日志 → Job 级日志入口的依据。
    console_snap, console_marks = {}, {}
    for run_id, bid, job_name, number, execs, result in (
            (ROCM_RUN, rocm_build, "bare-metal-rocm", 7940, cases, "UNSTABLE"),
            (DOCK_RUN, dock_build, "dockers-rocm", 950,
             [(s, c, st, 30.0, None) for s, c, st in dock_cases], "SUCCESS"),
            (ABORT_RUN, abort_build, "bare-metal-rocm", 7934, [], "ABORTED")):
        text, marks = demo_console(execs, result=result, aborted=(bid == abort_build))
        uri, nbytes = write_blob(blob_rel_job(job_name, number, CONSOLE_PATH), text)
        console_snap[bid] = conn.execute(insert(snaps).values(
            fetch_run_id=run_id, source_kind="console", source_path=CONSOLE_PATH,
            captured_at=t, availability_state="available", blob_uri=uri,
            original_bytes=nbytes, retained_bytes=nbytes,
            payload_json={"lines": text.count("\n")})
            .returning(snaps.c.source_snapshot_id)).scalar_one()
        console_marks[bid] = marks

    # 归档产物：有失败执行的 build（#7940）两份，正文同样写成保留对象
    artifact_refs = []
    for rel in ARTIFACT_PATHS:
        body = demo_dmesg() if rel.endswith("dmesg.txt") else demo_rocm_smi()
        uri, nbytes = write_blob(blob_rel_job("bare-metal-rocm", 7940, rel), body)
        sid = conn.execute(insert(snaps).values(
            fetch_run_id=ROCM_RUN, source_kind="artifact", source_path="artifact/" + rel,
            captured_at=t, availability_state="available", blob_uri=uri,
            original_bytes=nbytes, retained_bytes=nbytes,
            payload_json={"asic": "MI300"})
            .returning(snaps.c.source_snapshot_id)).scalar_one()
        artifact_refs.append({"type": "artifact", "path": rel, "blob_uri": uri,
                              "availability": "available", "source_snapshot_id": sid})

    # TESTCASE 分析：hip-test 第一次失败（case_ids[0]）
    hip_span = console_marks[rocm_build].get("hip-test")
    hip_log = {"type": "console_log", "path": CONSOLE_PATH,
               "source_snapshot_id": console_snap[rocm_build], "availability": "available"}
    if hip_span:
        hip_log["line_start"], hip_log["line_end"] = hip_span   # 行号取自上面那份正文
    hip_refs = ([{"type": "case_log", "excerpt": "Attempt 3/3: connection timed out",
                  "availability": "available"},
                 {"type": "junit_report", "path": "testReport/api/json",
                  "source_snapshot_id": rocm_snap, "availability": "available"},
                 hip_log] + artifact_refs)
    conn.execute(insert(ana).values(
        agent_analysis_scope="TESTCASE", case_execution_id=case_ids[0],
        build_id=None, analysis_version=1, analysis_status="completed",
        created_at=t + timedelta(minutes=31), finished_at=t + timedelta(minutes=31, seconds=12),
        analyzer_version="rules-1.0/prompt-3/demo-model-v1",
        summary="hip-test 至少一个执行阶段返回错误码 1，疑似 GPU 侧执行异常。",
        failure_stage="执行阶段（rc=1）",
        reasoning_basis="错误码来自测试执行阶段而非环境准备；重跑后通过，疑似偶发。",
        next_action="打开用例详情定位失败阶段与子用例，再查归档日志首条失败断言。",
        evidence_refs=hip_refs,
        missing_evidence="具体失败的子用例、断言内容与对应日志。"))
    # TESTCASE 分析：kfd-test 失败（该格最新一次执行就是失败 → 用例页直接能看到证据标签）
    kfd_span = console_marks[rocm_build].get("kfd-test")
    kfd_log = {"type": "console_log", "path": CONSOLE_PATH,
               "source_snapshot_id": console_snap[rocm_build], "availability": "available"}
    if kfd_span:
        kfd_log["line_start"], kfd_log["line_end"] = kfd_span
    conn.execute(insert(ana).values(
        agent_analysis_scope="TESTCASE", case_execution_id=case_ids[3], build_id=None,
        analysis_version=1, analysis_status="completed",
        created_at=t + timedelta(minutes=31), finished_at=t + timedelta(minutes=31, seconds=20),
        analyzer_version="rules-1.0/prompt-3/demo-model-v1",
        summary="kfd-test 队列驱逐等待 120s 超时后失败，与 dmesg 中的 GPU 复位时间窗对齐。",
        failure_stage="测试执行（队列驱逐超时）",
        reasoning_basis="错误详情给出 120s 超时；同一时间窗内 dmesg 出现 amdgpu GPU reset 与 kfd signal mailbox 丢失。",
        next_action="先比对归档 dmesg/rocm-smi 与控制台日志的时间窗，确认是否偶发后再决定是否重跑该用例。",
        evidence_refs=([{"type": "case_log", "excerpt": "queue eviction timeout after 120s",
                         "availability": "available"},
                        {"type": "junit_report", "path": "testReport/api/json",
                         "source_snapshot_id": rocm_snap, "availability": "available"},
                        kfd_log] + artifact_refs),
        missing_evidence="该用例的子测试步骤与队列状态快照未归档。"))
    # JOB 级分析：7934 中止（Job 异常演示）。该 build 无 junit，证据只有控制台日志这份保留对象
    abort_span = console_marks[abort_build].get("__job__")
    abort_log = {"type": "console_log", "path": CONSOLE_PATH,
                 "source_snapshot_id": console_snap[abort_build], "availability": "available",
                 "excerpt": "environment preparation failed before test start"}
    if abort_span:
        abort_log["line_start"], abort_log["line_end"] = abort_span
    conn.execute(insert(ana).values(
        agent_analysis_scope="JOB", build_id=abort_build, analysis_version=1,
        analysis_status="completed", created_at=t + timedelta(minutes=3),
        finished_at=t + timedelta(minutes=4),
        analyzer_version="rules-1.0/prompt-3/demo-model-v1",
        summary="环境准备失败：GPU 直通设备未就绪（测试未开始），构建被中止。",
        failure_stage="环境准备", next_action="检查节点 GPU 直通状态后重新触发。",
        evidence_refs=[abort_log],
        missing_evidence="该 build 无 testReport（测试未开始即中止），也无 dmesg/rocm-smi 归档产物。"))
    return case_ids


def main():
    force = "--force" in sys.argv
    with engine.begin() as conn:
        # 先判断存在性再清理：避免"无 --force 也先把已有演示数据删掉"
        if exists(conn):
            if not force:
                print("演示数据已存在。如需重建加 --force。")
                return
            clean(conn)
            clean_blobs()          # 保留对象随之重建
        ids = seed(conn)
    print("演示数据已灌入：Trigger #2116 + 3 下游 build + 10 执行 + 3 分析 "
          "+ 3 份控制台日志 + 2 份归档产物（保留对象）。")
    print("hip-test 首次失败 case_execution_id =", ids[0])


if __name__ == "__main__":
    main()
