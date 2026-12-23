# -*- coding: utf-8 -*-
"""灌完整演示数据（对齐预览版规模），供 P5 功能对齐验证。

规模目标（预览版 monitor.db 实测）：~70 个 Trigger、~226 个下游 build、
~6300 条用例执行、~10 条人工审查。结构映射：
- 预览 run          → Trigger build（kernel_branch/kernel_osdb_build_id/kernel_commit_id）
- 预览 job 实例     → 下游 build（trigger_run_id + build_causes 双路径）
- 预览 cell/execs   → fetch_run（每 build×asic 一个，带环境快照）+ junit 快照 + 执行记录
- 预览 rawError     → agent_analysis_results（TESTCASE，按 14 种失败原型）
- 预览核对结论      → manual_review_results（含整格放行、回退+恢复链）

与预览版的口径差异（已定决定）：
- notrun 砍掉（D9）：矩阵只渲染有执行记录的格子；"某 case 没跑"= 该快照无此行。
- missing 用构建级事实（D9）：构建完成 + 全部采集批次无 available junit 快照。
  预览版 cell 级 missingReason 映射为 (build×asic) 采集批次 junit 缺失。
- known_issues 不建表（D10）：预览 KI-2214 等仅体现在分析文案里。
- 一个 build 多 ASIC：每 (build, asic) 一个 fetch_run + 环境快照（正式版 asic 在
  fetch_run 级），一个 build 内不同 asic 报告状态可以不同（演示混合场景）。

场景（与预览版对齐）：
- featured 批次：dev/dkms-7.3 今日 09:12，commit 35841d3e，业务版本 11038。
  手工编排：UNSTABLE×3 / 环境异常 FAILURE / RUNNING / 重跑对 / 报告缺失 asic /
  各类失败原型（hip/rocfft/rocblas/kfd/vaapi）。
- 失败簇日：dayIdx==6，dev/dkms-7.3、dev/main、dev/kfd-2.1 失败率 0.30，
  Navi48/MI355X × vaapi/hip/rocfft 高达 0.85。
- 干净分支：release/rocm-6.4 失败率 ≤0.02。
- 今日 dev/main：dockers-rocm + bare-metal-rhel 运行中；feature/xdna：dockers-rocm 超时中止。
- 随机：7% Job 环境异常、6% (build×asic) junit 缺失、7% case 未跑（D9 缺口）、
  18% 失败重跑对、4% 跳过。
- 审查 ~10 条：featured 整格放行（重跑对两条）、回退+恢复链（D7）、KI 豁免放行、
  失败簇日零散放行。

用法：.venv/bin/python scripts/seed_full.py [--force]
注意：与 seed_demo.py 共用同一 Jenkins 实例 URL，--force 会互相替换。

证据与日志（2026-12-23 起）：
- 每个下游 build 一条 `console` 源快照（Jenkins 控制台日志），正文写成**我方保留的
  不可变对象**，`blob_uri` 指向它 + `retained_bytes/original_bytes`（自己写的对象，
  所以两个值都是已知的）；`http_status_code=NULL`（没有真 HTTP 响应，不伪造 200）；
  正文不进 `payload_json`（上游明令日志不得塞进 JSON）。
- 有失败执行的 (build×asic) 采集批次各两条 `artifact` 快照（logs/dmesg.txt、
  logs/rocm-smi.txt），同样落保留对象。
- 保留对象目录由 `DEMO_BLOB_DIR` 指定（默认 `var/demo-blobs`，已 gitignore）；
  `--force` 会连目录一起清掉。
- **口径待定**：`source_path` 用 `consoleText` 与 `artifact/logs/…` 是我方先行约定，
  上游四份文档全文没有 dmesg / rocm-smi / consoleText 字样，未与采集侧对齐前不升级为契约。
"""
import hashlib
import os
import pathlib
import random
import shutil
import sys
import uuid
from datetime import datetime, timedelta, timezone

sys.path.insert(0, ".")
from sqlalchemy import (MetaData, Table, create_engine, delete, insert,
                        select)

from src.access.config import DATABASE_URL

URL = "http://jenkins-demo.local"
NS = uuid.UUID("12345678-1234-5678-1234-567812345678")

# ---- 证据与日志的保留对象（演示 blob）----
# 与 src/app/reads.py 的 BLOB_ROOT 同一锚点（仓库根 + DEMO_BLOB_DIR），
# 避免"在别的目录跑 seed → 服务端读不到保留对象"。
BLOB_DIR = (pathlib.Path(__file__).resolve().parents[1] /
            os.environ.get("DEMO_BLOB_DIR", "var/demo-blobs")).resolve()
CONSOLE_PATH = "consoleText"                       # 我方先行口径（上游未定名）
ARTIFACT_PATHS = ("logs/dmesg.txt", "logs/rocm-smi.txt")


def blob_rel_job(job, number, rel):
    return "%s/%s/%d/%s" % (FULL_PREFIX, job, number, rel.replace("/", "_"))


def write_blob(rel, text):
    """写一个不可变保留对象，返回 (blob_uri, 字节数)。自己写的对象，
    所以 original/retained 字节数都是已知事实（不是估计值）。"""
    p = BLOB_DIR / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    p.write_bytes(data)
    return "file://" + str(p.resolve()), len(data)


FULL_PREFIX = "builds"               # 本脚本的保留对象前缀（seed_demo 用 demo-compact/）


def blob_prefix_dir():
    return BLOB_DIR / FULL_PREFIX


def clean_blobs():
    """只清本脚本这份演示数据的保留对象，不动别的数据集。"""
    d = blob_prefix_dir()
    if d.is_dir():
        shutil.rmtree(d)
        return True
    return False


def dmesg_text(asic, asic_lines, os_name):
    """节点侧 dmesg 摘录（演示保留对象）。"""
    base = ("[    0.000000] Linux amdgpu 6.13-demo (dkms)\n"
            "[    4.218004] amdgpu: module loaded, kfd topology verified\n"
            "[    6.102117] [drm] GPU 0: %s  VRAM ECC enabled  OS %s\n"
            % (asic, os_name))
    tail = ""
    if asic_lines:
        n = len(asic_lines)
        tail = ("[   88.120004] amdgpu: ring gfx_0.0.0 timeout after 120s (%d failing workload)\n"
                "[   88.121002] amdgpu: GPU reset begin\n"
                "[   88.902114] amdgpu: GPU reset succeeded, continuing\n" % n)
    return base + tail


def rocm_smi_text(asic, asic_lines):
    """节点侧 rocm-smi 摘录（演示保留对象）。"""
    rows = ["================ ROCm SMI Monitor ================",
            "Device  VRAM%   Temp(C)  Power(W)  Busy%",
            "0       %d      71       268       %d" % (98 if asic_lines else 12,
                                                        96 if asic_lines else 3)]
    if asic_lines:
        rows.append("Processes: %d compute(s) holding VRAM on device 0 (%s)"
                    % (len(asic_lines), asic))
    rows.append("==============================================")
    return "\n".join(rows) + "\n"


def console_text(info, marks):
    """该 build 的 Jenkins 控制台日志正文（演示保留对象）。

    marks：由采集编排回填的事实列表（失败用例 / 报告缺失 asic / Job 异常 / 运行中）。
    返回 (正文文本, {case: (line_start, line_end)}) —— 行号是正文里的真实行号，
    供 evidence_refs 的 line_start/line_end 使用。
    """
    job, number = info["job"], info["number"]
    asics, os_name = info["asics"], info["os"]
    lines = ['Started by upstream project "rsl-daily-trigger" build #%d' % info["trig"],
             "Running on %s in /var/lib/jenkins/workspace/%s" % (info["sku"], job),
             "[Pipeline] stage (Checkout)",
             "Checking out Revision %s (refs/remotes/origin/%s)" % (info["commit"],
                                                                    info["branch"]),
             "[Pipeline] stage (Environment Setup)",
             "GPU: %s  SKU: %s  OS: %s" % (", ".join(asics), info["sku"], os_name)]
    error_lines = {}

    env = next((m for m in marks if m["kind"] in ("env", "abort")), None)
    if env:
        start = len(lines) + 1          # 正文里的真实行号（1-based）
        lines += ["ERROR: " + env["reason"],
                  "ERROR: environment preparation failed before any test started",
                  "No JUnit report archived — job-level failure, not a testcase failure.",
                  "Finished: " + ("ABORTED" if env["kind"] == "abort" else "FAILURE")]
        error_lines["__job__"] = (start, start + 2)
        return "\n".join(lines) + "\n", error_lines

    running = any(m["kind"] == "running" for m in marks)
    missing = [m["asic"] for m in marks if m["kind"] == "missing"]
    fails = [m for m in marks if m["kind"] == "fail"]

    for asic in asics:
        if asic in missing and not any(m["asic"] == asic for m in fails):
            lines += ["[Pipeline] stage (Test: %s)" % asic,
                      "WARN: testReport not archived for %s — collection finished "
                      "without JUnit results" % asic]
            continue
        mine = [m for m in fails if m["asic"] == asic]
        passed = next((m["passed"] for m in marks
                       if m["kind"] == "asic_done" and m["asic"] == asic), 0)
        lines += ["[Pipeline] stage (Test: %s)" % asic,
                  "Test plan: pipeline/plans/sc-lab/staging-daily-test/%s.yaml"
                  % (asic.lower() + "-nps1"),
                  "pytest -q plans/%s --junitxml=results/junit.xml" % asic.lower(),
                  "collected %d items" % (14 + (len(job) + len(asic)) % 5)]
        if mine:
            lines.append("...  %d passed, %d failed in %ds"
                         % (passed, len(mine), 600 + (len(job) * 7 + len(asic) * 11) % 500))
            for m in mine:
                lines.append("E   " + m["err"])
                error_lines.setdefault(m["case"], (len(lines), len(lines) + 1))
                lines.append('E   at phase "%s": see archived dmesg / junit for the '
                             'first failing assertion' % m["stage"])
            lines.append("JUnit report written: results/junit.xml (%d failure%s)"
                         % (len(mine), "s" if len(mine) > 1 else ""))
        else:
            lines.append("...  %d passed in %ds" % (passed, 500 + (len(asic) * 23) % 400))
            lines.append("JUnit report written: results/junit.xml (0 failures)")
    if running:
        lines.append("WARN: (build still running — log tail at collection time)")
        return "\n".join(lines) + "\n", error_lines
    lines.append("Archiving artifacts: results/**, " +
                 ", ".join("results/" + p for p in ARTIFACT_PATHS))
    lines.append("Finished: " + (info["status"] or "SUCCESS"))
    return "\n".join(lines) + "\n", error_lines


TODAY = datetime.now(timezone.utc).date()
DAYS = [TODAY - timedelta(days=i) for i in range(13, -1, -1)]  # 13=今天

BRANCHES = [
    {"name": "dev/dkms-7.3", "jobs": ["bare-metal-rocm", "bare-metal-legacy",
                                      "sr-iov-rocm", "dockers-rocm", "navi-desktop"]},
    {"name": "dev/main", "jobs": ["bare-metal-rocm", "bare-metal-rhel",
                                  "dockers-rocm", "navi-desktop"]},
    {"name": "release/rocm-6.4", "jobs": ["bare-metal-rocm", "bare-metal-legacy"]},
    {"name": "dev/kfd-2.1", "jobs": ["bare-metal-rocm", "sr-iov-rocm", "bare-metal-rhel"]},
    {"name": "feature/xdna", "jobs": ["dockers-rocm", "navi-desktop"]},
]

# job → (asics, os, 起始构建号)
JOBS = {
    "bare-metal-rocm":   (["MI300", "MI350X", "MI355X"], "ubuntu24.04-hwe", 17838),
    "bare-metal-legacy": (["MI100", "MI200"], "ubuntu22.04", 5170),
    "sr-iov-rocm":       (["MI308X"], "rhel9.4", 3000),
    "dockers-rocm":      (["MI300", "MI355X"], "sles15.6", 950),
    "navi-desktop":      (["Navi32", "Navi48"], "ubuntu24.04-hwe", 4120),
    "bare-metal-rhel":   (["MI350X", "MI355X"], "rhel9.4", 2210),
}
SKU = {
    "MI100": "dell-r7525-e2-1a", "MI200": "smc-4124-e2-2b",
    "MI300": "gigabyte-g593-e1-3c", "MI308X": "inspur-nf5468-e3-1d",
    "MI350X": "asrock-tw300-e3-1b", "MI355X": "asrock-tw300-e3-2b",
    "Navi32": "sapphire-pulse-e4-1a", "Navi48": "xfx-mercury-e4-2b",
}
SUITES = [
    ("rock", ["hip-test", "hipblaslt-test", "rocblas-test", "rocsolver-test", "rocfft-test"]),
    ("kfd", ["kfd-test", "rocprofiler-test", "rocm-smi-test", "kfd-topology-test"]),
    ("ai", ["pytorch-smoke", "onnxrt-smoke", "jax-smoke"]),
    ("media", ["vaapi-decode-test", "ffmpeg-transcode-test"]),
]
ALL_CASES = [(s, c) for s, cases in SUITES for c in cases]  # 14 个 case

ENV_REASONS = ["环境准备失败：GPU 直通设备未就绪（测试未开始）",
               "环境准备失败：amdgpu 模块加载失败（测试未开始）",
               "环境准备失败：测试机 SSH 不可达（测试未开始）"]

# 失败原型：case → (error_details, category, summary, failure_stage,
#                  reasoning_basis, next_action, missing_evidence)
ARCHETYPES = {
    "hip-test": ("hip-test failed in one or more phases (rc=1)", "待定位",
                 "hip-test 至少有一个执行阶段返回错误码 1。", "执行阶段（rc=1）",
                 "疑似 GPU 侧执行异常，尚未定位到具体子用例；错误码来自测试执行阶段而非环境准备。",
                 "打开 JUnit 用例详情定位子用例，再查看归档日志中的首条失败断言。",
                 "具体失败的子用例、断言和对应日志。"),
    "rocblas-test": ("rocblas-test: 2 subtests failed (rc=1) — blas3/GEMM_strided", "产品缺陷",
                     "blas3/GEMM_strided 两个子用例精度校验超差，其余通过。", "执行阶段（子用例断言失败）",
                     "与已知问题 KI-2214 现象一致：MI100 上偶发精度超差；同批次 MI300/MI355X 全部通过。",
                     "对照 KI-2214 的容差记录核对本次误差值，确认后走豁免评审。",
                     "本次超差幅度是否落在 KI-2214 的容差范围内。"),
    "kfd-test": ("kfd-test: queue eviction timeout after 120s", "环境问题",
                 "KFD 队列迁移在 120 秒后超时，测试进程被终止。", "执行阶段（队列迁移超时）",
                 "疑似测试机网络/环境异常而非产品质量问题；超时发生在与调度器通信阶段。",
                 "先查测试机网络与 dmesg，再决定是否重跑；参考 KI-2198。",
                 "测试机当时的网络监控数据与 dmesg 记录。"),
    "rocfft-test": ("rocfft-test: SIGSEGV in rocfft_plan_execute (length=4096, batch=8192)", "产品缺陷",
                    "大 batch FFT 执行时段错误，进程 core dump 已归档。", "执行阶段（段错误）",
                    "疑似大 batch 下的显存越界访问；崩溃栈固定在 rocfft_plan_execute，小 batch 同配置通过。",
                    "用归档 core dump 定位崩溃帧，再对比小 batch 的显存用量。",
                    "core dump 的完整栈与显存分配记录。"),
    "pytorch-smoke": ("pytorch-smoke: HIP out of memory. Tried to allocate 2.00 GiB (VRAM 98% in use)", "偶发抖动",
                      "模型加载阶段显存分配失败，VRAM 已被其他进程占用。", "执行阶段（显存不足）",
                      "疑似测试机显存残留/多任务争抢，非模型本身问题；失败发生在 allocation 而非计算。",
                      "核对测试机是否有残留进程占用显存，清理后重跑。",
                      "失败时刻的 rocm-smi 进程级显存快照。"),
    "vaapi-decode-test": ("vaapi-decode-test: amdgpu: ring gfx_0.0.0 timeout, GPU reset triggered", "产品缺陷",
                          "解码负载下 gfx ring 超时，驱动触发 GPU reset，用例中断。", "执行阶段（GPU reset）",
                          "与 KI-2251 一致：Navi48 解码负载下的驱动缺陷；dmesg 记录齐全，同批次 Navi32 通过。",
                          "核对测试机驱动版本是否含 KI-2251 修复，再决定重跑。",
                          "reset 后固件版本与驱动补丁是否已包含修复。"),
    "ffmpeg-transcode-test": ("ffmpeg-transcode-test: transcode hang at frame 18432, no progress for 600s", "产品缺陷",
                              "转码在固定帧位置停止推进，看门狗 600 秒后终止。", "执行阶段（转码挂起）",
                              "疑似编码器固件在特定分辨率切换时挂起；挂起帧位置历次一致，软编码路径通过。",
                              "抓取固件 dump 并对比软编码路径，确认是否固件问题。",
                              "挂起时刻的固件寄存器 dump。"),
    "kfd-topology-test": ("kfd-topology-test: NUMA node mismatch — expected node 1, got node 0", "产品缺陷",
                          "KFD 上报的 NUMA 节点与 BIOS 配置不一致。", "执行阶段（拓扑校验失败）",
                          "与 KI-2260 一致：rhel9.4 内核拓扑上报缺陷；仅 rhel9.4 出现，ubuntu 同机通过。",
                          "核对内核版本是否落入 KI-2260 影响范围。",
                          "内核版本与 KI-2260 修复补丁的对应关系。"),
    "jax-smoke": ("jax-smoke: XLA compilation failed — unsupported HLO op on gfx1201", "工具链缺口",
                  "XLA 在 gfx1201 上遇到不支持的 HLO op，编译失败。", "编译阶段（XLA）",
                  "新架构后端覆盖不全，属工具链缺口；失败发生在 compile 而非 runtime。",
                  "导出 HLO dump 确认缺失 op，登记工具链缺口。",
                  "缺失 op 的清单与上游支持计划。"),
    "onnxrt-smoke": ("onnxrt-smoke: ROCm EP unavailable, fell back to CPU (result mismatch)", "环境问题",
                     "ROCm execution provider 初始化失败回退 CPU，精度比对不一致。", "初始化阶段（EP 回退）",
                     "疑似容器内设备权限/库路径问题；回退日志明确，裸机同版本通过。",
                     "检查容器设备挂载与 LD_LIBRARY_PATH，再重跑。",
                     "容器内 /dev/kfd 权限与库路径快照。"),
    "rocprofiler-test": ("rocprofiler-test: perfcounter permission denied (EC=13)", "环境问题",
                         "性能计数器采集被拒绝，采样无法开始。", "初始化阶段（权限）",
                         "测试机 perf_event_paranoid 配置被改动；失败在采集初始化，同机上周通过。",
                         "核对 perf_event_paranoid 与采集组权限。",
                         "测试机 sysctl 配置变更记录。"),
    "hipblaslt-test": ("hipblaslt-test: tuning heuristic timeout after 300s on gfx942", "偶发抖动",
                       "heuristic 调优在 300 秒内未收敛，被看门狗终止。", "调优阶段（超时）",
                       "疑似调优缓存损坏导致全量搜索；清空缓存后本地复现通过。",
                       "清理调优缓存后重跑，观察是否收敛。",
                       "测试机调优缓存的完整性校验。"),
    "rocsolver-test": ("rocsolver-test: POTRF returned info=17 (leading minor not positive definite)", "产品缺陷",
                       "Cholesky 分解在第 17 阶失败，输入矩阵非正定。", "执行阶段（数值分解失败）",
                       "疑似用例输入数据生成缺陷而非库问题；固定 seed 下稳定复现。",
                       "核对输入数据生成 seed 与正定性构造。",
                       "输入矩阵生成逻辑与参考实现的比对。"),
    "rocm-smi-test": ("rocm-smi-test: sysfs read EIO on card0/power_dpm_force_performance_level", "偶发抖动",
                      "sysfs 节点读取返回 EIO，设备疑似处于 reset 后遗留状态。", "执行阶段（sysfs 读取失败）",
                      "前序 GPU reset 后驱动节点未恢复；dmesg 可见前序 reset，重启后恢复。",
                      "检查前序 reset 记录，必要时重启测试机后重跑。",
                      "reset 与 sysfs 恢复之间的驱动日志。"),
}
FALLBACK_ARCH = ("{case} failed (rc=1)", "待定位",
                 "{case} 返回错误码 1。", "执行阶段（rc=1）",
                 "尚未定位，需结合日志判断；构建完成且 JUnit 已归档。",
                 "打开 Source log 查看首条报错，再核对 JUnit 子用例。",
                 "失败子用例与对应日志片段。")

CATEGORIES = ["环境问题", "产品缺陷", "工具链缺口", "偶发抖动", "待定位"]
ANALYZER = "rules-1.0/prompt-3/demo-model-v1"

engine = create_engine(DATABASE_URL)
meta = MetaData()
T = lambda n: Table(n, meta, autoload_with=engine, extend_existing=True)


def hex8(rnd):
    return "".join(rnd.choice("0123456789abcdef") for _ in range(8))


def archetype_for(case):
    a = ARCHETYPES.get(case)
    if a:
        return a
    f = FALLBACK_ARCH
    return tuple(x.format(case=case) for x in f)


def clean(conn):
    """按实例 URL 清理全部 Jenkins 演示数据（不动用户/会话/分类字典）。"""
    inst, jobs, builds = T("jenkins_instances"), T("jenkins_jobs"), T("jenkins_builds")
    row = conn.execute(select(inst.c.instance_id).where(
        inst.c.canonical_base_url == URL)).first()
    if not row:
        return False
    inst_id = row[0]
    job_ids = [r[0] for r in conn.execute(select(jobs.c.job_id).where(
        jobs.c.instance_id == inst_id))]
    build_ids = [r[0] for r in conn.execute(select(builds.c.build_id).where(
        builds.c.job_id.in_(job_ids or [-1])))]
    fruns, snaps = T("jenkins_fetch_runs"), T("jenkins_source_snapshots")
    run_ids = [r[0] for r in conn.execute(select(fruns.c.fetch_run_id).where(
        fruns.c.build_id.in_(build_ids or [-1])))]
    snap_ids = [r[0] for r in conn.execute(select(snaps.c.source_snapshot_id).where(
        snaps.c.fetch_run_id.in_(run_ids or [uuid.uuid5(NS, "none")])))]
    exe, ana = T("jenkins_case_executions"), T("agent_analysis_results")
    case_ids = [r[0] for r in conn.execute(select(exe.c.case_execution_id).where(
        exe.c.source_snapshot_id.in_(snap_ids or [-1])))]
    conn.execute(delete(T("manual_review_results")).where(
        T("manual_review_results").c.case_execution_id.in_(case_ids or [-1])))
    # TESTCASE 分析按执行删；JOB 分析（case_execution_id 为 NULL）按 build 删
    conn.execute(delete(ana).where(
        ana.c.case_execution_id.in_(case_ids or [-1])))
    conn.execute(delete(ana).where(ana.c.build_id.in_(build_ids or [-1])))
    conn.execute(delete(T("jenkins_environment_snapshots")).where(
        T("jenkins_environment_snapshots").c.fetch_run_id.in_(
            run_ids or [uuid.uuid5(NS, "none")])))
    conn.execute(delete(T("jenkins_resource_observations")).where(
        T("jenkins_resource_observations").c.job_id.in_(job_ids or [-1])))
    conn.execute(delete(exe).where(exe.c.source_snapshot_id.in_(snap_ids or [-1])))
    conn.execute(delete(snaps).where(snaps.c.fetch_run_id.in_(
        run_ids or [uuid.uuid5(NS, "none")])))
    conn.execute(delete(fruns).where(fruns.c.fetch_run_id.in_(
        run_ids or [uuid.uuid5(NS, "none")])))
    conn.execute(delete(T("jenkins_build_causes")).where(
        T("jenkins_build_causes").c.build_id.in_(build_ids or [-1])))
    conn.execute(delete(builds).where(builds.c.job_id.in_(job_ids or [-1])))
    conn.execute(delete(jobs).where(jobs.c.instance_id == inst_id))
    conn.execute(delete(inst).where(inst.c.instance_id == inst_id))
    return True


def seed(conn):
    inst, jobs, builds = T("jenkins_instances"), T("jenkins_jobs"), T("jenkins_builds")
    causes, fruns = T("jenkins_build_causes"), T("jenkins_fetch_runs")
    snaps, envs = T("jenkins_source_snapshots"), T("jenkins_environment_snapshots")
    exe, ana = T("jenkins_case_executions"), T("agent_analysis_results")
    cats, reviews = T("issue_categories"), T("manual_review_results")

    t0 = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    # ---- 基础注册 ----
    conn.execute(insert(inst).values(canonical_base_url=URL,
                                     display_name="完整演示 Jenkins", created_at=t0))
    inst_id = conn.execute(select(inst.c.instance_id).where(
        inst.c.canonical_base_url == URL)).scalar_one()

    def add_job(name):
        conn.execute(insert(jobs).values(instance_id=inst_id, job_full_name=name,
                                         source_id="full-" + name, first_seen_at=t0))
        return conn.execute(select(jobs.c.job_id).where(
            jobs.c.job_full_name == name)).scalar_one()

    trig_job = add_job("rsl-daily-trigger")
    job_id = {name: add_job(name) for name in JOBS}

    cat_id = {}
    for name in CATEGORIES:
        row = conn.execute(select(cats.c.category_id).where(
            cats.c.category_name == name)).first()
        if row is None:
            conn.execute(insert(cats).values(category_name=name,
                                             description=name + "（演示字典）",
                                             is_active=1))
            row = conn.execute(select(cats.c.category_id).where(
                cats.c.category_name == name)).first()
        cat_id[name] = row[0]

    # ---- 生成 run 计划（对齐预览版 build_dataset 的分布）----
    today_times = {0: [(6, 5), (9, 12)], 1: [(11, 40)], 2: [(7, 30)],
                   3: [(8, 15)], 4: [(10, 5)]}
    plans = []
    for bi, b in enumerate(BRANCHES):
        for di, d in enumerate(DAYS):
            rnd = random.Random(bi * 1000 + di * 17 + 7)
            commit = hex8(rnd)
            if di == 13:
                times = today_times[bi]
            else:
                r = rnd.random()
                n = 0 if r < 0.20 else (1 if r < 0.92 else 2)
                times = [(6 + k * 3 + rnd.randint(0, 1), rnd.randint(0, 59))
                         for k in range(n)]
            for k, (hh, mm) in enumerate(times):
                plans.append({"bi": bi, "di": di, "k": k, "date": d,
                              "commit": commit, "time": (hh, mm),
                              "seed": bi * 1000 + di * 17 + k * 3 + 11})
    plans.sort(key=lambda p: (p["di"], p["time"]))
    featured_idx = next(i for i, p in enumerate(plans)
                        if p["bi"] == 0 and p["di"] == 13 and p["k"] == 1)
    biz_offset = 11038 - featured_idx
    for idx, p in enumerate(plans):
        p["idx"] = idx
        p["biz"] = biz_offset + idx
        p["trig_number"] = 2001 + idx
        if idx == featured_idx:
            p["commit"] = "35841d3e"

    # ---- 收集器 ----
    analyses = []           # 待插入的 TESTCASE 分析
    job_analyses = []       # 待插入的 JOB 分析
    incident_fail_ids = []  # 失败簇日的失败执行 id（供审查抽样）
    featured_ids = {}       # featured 关键执行 id
    stats = {"builds": 0, "execs": 0, "fetch": 0, "console": 0, "artifacts": 0,
             "blob_bytes": 0}

    # 证据/日志：build 元信息、每 build 的采集事实、console 快照与保留对象行号
    build_info = {}         # build_id → {job, number, branch, commit, biz, trig,
                            #                    status, asics, os, sku}
    build_marks = {}        # build_id → [采集事实]（fail / missing / env / abort / running / asic_done）
    first_fetch = {}        # build_id → 第一个 fetch_key（console 快照挂在这条采集批次上）
    console_snap = {}       # build_id → console 快照 id
    console_lines = {}      # build_id → {case: (line_start, line_end)}
    artifact_snap = {}      # build_id → [{path, source_snapshot_id, blob_uri, availability}]
    snap_ids = []           # 临时统计

    def add_fetch(build_id, key, state, started, finished):
        conn.execute(insert(fruns).values(
            fetch_run_id=uuid.uuid5(NS, key), build_id=build_id, request_key=key,
            request_sha256=hashlib.sha256(key.encode()).hexdigest(),
            collector_version="0.1.0", started_at=started, finished_at=finished,
            fetch_state=state))
        first_fetch.setdefault(build_id, key)
        stats["fetch"] += 1

    def add_snapshot(fetch_key, kind, path, state, http, payload=None,
                     blob_uri=None, nbytes=None, truncated=0):
        row = conn.execute(insert(snaps).values(
            fetch_run_id=uuid.uuid5(NS, fetch_key), source_kind=kind,
            source_path=path, captured_at=t0, http_status_code=http,
            availability_state=state, payload_json=payload or {},
            # 保留对象是我方自己写的，original/retained 字节数为已知事实；
            # 没有真 HTTP 响应时 http_status_code 保持 NULL（不伪造 200）
            original_bytes=nbytes, retained_bytes=nbytes, is_truncated=truncated,
            blob_uri=blob_uri
        ).returning(snaps.c.source_snapshot_id)).scalar_one()
        snap_ids.append(row)
        return row

    def finalize_console(build_id):
        """每个下游 build 一条 console 快照（正文落保留对象，不进 payload_json）。"""
        if build_id in console_snap or build_id not in first_fetch:
            return
        info = build_info[build_id]
        marks = build_marks.get(build_id) or []
        text, line_index = console_text(info, marks)
        uri, n = write_blob(blob_rel_job(info["job"], info["number"], CONSOLE_PATH),
                            text)
        sid = add_snapshot(first_fetch[build_id], "console", CONSOLE_PATH,
                           "available", None, {"lines": text.count("\n")},
                           blob_uri=uri, nbytes=n)
        console_snap[build_id] = sid
        console_lines[build_id] = line_index
        stats["console"] += 1
        stats["blob_bytes"] += n

    def emit_artifacts(build_id, fetch_key, asic, os_name, fails):
        """有失败执行的 (build×asic)：两条 artifact 快照 + 保留对象。"""
        if build_id in artifact_snap:
            return
        refs = []
        for rel in ARTIFACT_PATHS:
            body = (dmesg_text(asic, fails, os_name) if rel.endswith("dmesg.txt")
                    else rocm_smi_text(asic, fails))
            uri, n = write_blob(blob_rel_job(build_info[build_id]["job"],
                                             build_info[build_id]["number"], rel),
                                body)
            refs.append({"path": rel, "availability": "available",
                         "source_snapshot_id": add_snapshot(
                             fetch_key, "artifact", "artifact/" + rel, "available",
                             None, {"asic": asic}, blob_uri=uri, nbytes=n),
                         "blob_uri": uri})
        artifact_snap[build_id] = refs
        stats["artifacts"] += len(refs)
        stats["blob_bytes"] += sum(
            len(pathlib.Path(r["blob_uri"][len("file://"):]).read_bytes())
            for r in refs)

    def add_env(fetch_key, asic, os_name):
        conn.execute(insert(envs).values(
            fetch_run_id=uuid.uuid5(NS, fetch_key),
            provenance_json={"hw": "hw_info.csv"}, asic_name=asic, os_name=os_name,
            sku_name=SKU.get(asic), device_name=SKU.get(asic)))

    def add_exec(snapshot_id, row, suite, case, status, dur, started, err=None):
        return conn.execute(insert(exe).values(
            source_snapshot_id=snapshot_id, suite_index=0, case_index=row,
            source_execution_id="full:%d:%d" % (snapshot_id, row),
            suite_name=suite, case_name=case, case_status=status,
            duration_seconds=dur, execution_started_at=started,
            execution_finished_at=started + timedelta(seconds=int(dur or 0)),
            error_details=err, stderr_excerpt=err,
            raw_case_json={"name": case, "status": status}
        ).returning(exe.c.case_execution_id)).scalar_one()

    def add_case_analysis(eid, bid, case, created_at):
        arch = archetype_for(case)
        analyses.append({
            "case_execution_id": eid, "build_id": bid, "case": case,
            "category": arch[1],
            "summary": arch[2], "stage": arch[3], "basis": arch[4],
            "next": arch[5], "missing": arch[6], "created_at": created_at})

    def emit_execs(build_id, build_started, asic, os_name, results, key_prefix):
        """results: [(suite, case, status, rerun_second_or_None)] → [(case, status, id)]"""
        fetch_key = "%s:%s" % (key_prefix, asic)
        add_fetch(build_id, fetch_key, "complete", build_started,
                  build_started + timedelta(minutes=30))
        add_env(fetch_key, asic, os_name)
        snap = add_snapshot(fetch_key, "junit", "testReport/api/json",
                            "available", 200, {"suites": len(SUITES)})
        ids, row = [], 0
        marks = build_marks.setdefault(build_id, [])
        passed = 0
        for suite, case, status, second in results:
            started = build_started + timedelta(minutes=8 + row)
            dur = 600 + (len(case) * 37 + row * 53) % 900
            err = archetype_for(case)[0] if status == "FAILED" else None
            eid = add_exec(snap, row, suite, case, status, dur, started, err)
            ids.append((case, status, eid))
            if status == "FAILED":
                marks.append({"kind": "fail", "asic": asic, "case": case,
                              "err": err, "stage": archetype_for(case)[3]})
            else:
                passed += 1
            row += 1
            if second:
                started2 = started + timedelta(hours=1)
                err2 = archetype_for(case)[0] if second == "FAILED" else None
                eid2 = add_exec(snap, row, suite, case, second, dur, started2, err2)
                ids.append((case, second, eid2))
                if second == "FAILED":
                    marks.append({"kind": "fail", "asic": asic, "case": case,
                                  "err": err2, "stage": archetype_for(case)[3]})
                else:
                    passed += 1
                row += 1
        marks.append({"kind": "asic_done", "asic": asic, "passed": passed})
        fails_here = [m for m in marks if m["kind"] == "fail" and m["asic"] == asic]
        if fails_here:
            emit_artifacts(build_id, fetch_key, asic, os_name, fails_here)
        return ids

    def emit_missing(build_id, build_started, asic, os_name, key_prefix):
        """(build×asic) 采集批次存在但 junit 缺失 → 报告缺失（D9 构建级事实）。"""
        fetch_key = "%s-missing:%s" % (key_prefix, asic)
        add_fetch(build_id, fetch_key, "complete", build_started,
                  build_started + timedelta(minutes=10))
        add_env(fetch_key, asic, os_name)
        add_snapshot(fetch_key, "junit", "testReport/api/json", "missing", 404,
                     {"error": "JUnit report not archived"})
        build_marks.setdefault(build_id, []).append({"kind": "missing", "asic": asic})

    def emit_job_failure(build_id, build_started, reason, key_prefix, stage,
                         next_action):
        """环境异常/中止：仅 metadata 采集批次，无 junit → 报告缺失 + JOB 分析。"""
        fetch_key = "%s-abnormal" % key_prefix
        add_fetch(build_id, fetch_key, "complete", build_started,
                  build_started + timedelta(minutes=2))
        add_snapshot(fetch_key, "metadata", "api/json", "available", 200,
                     {"result": "FAILURE"})
        build_marks.setdefault(build_id, []).append(
            {"kind": "abort" if stage == "构建超时" else "env", "reason": reason})
        job_analyses.append({
            "build_id": build_id, "summary": reason, "failure_stage": stage,
            "next_action": next_action,
            "created_at": build_started + timedelta(minutes=3),
            "finished_at": build_started + timedelta(minutes=4)})

    def emit_running(build_id, build_started, asic, os_name, key_prefix):
        """运行中 build：fetch 进行中，执行状态 RUNNING。"""
        fetch_key = "%s-running:%s" % (key_prefix, asic)
        add_fetch(build_id, fetch_key, "running", build_started, None)
        add_env(fetch_key, asic, os_name)
        snap = add_snapshot(fetch_key, "junit", "testReport/api/json",
                            "available", 200, {"tail": True})
        build_marks.setdefault(build_id, []).append({"kind": "running", "asic": asic})
        for row, (suite, case) in enumerate(ALL_CASES):
            started = build_started + timedelta(minutes=8 + row)
            add_exec(snap, row, suite, case, "RUNNING", None, started)
            stats["execs"] += 1

    def plan_case_result(rnd, fail_p, case, asic, incident):
        fp = fail_p
        if incident and asic in ("Navi48", "MI355X") \
                and case in ("vaapi-decode-test", "hip-test", "rocfft-test"):
            fp = 0.85
        rr = rnd.random()
        return "FAILED" if rr < fp else ("SKIPPED" if rr < fp + 0.04 else "PASSED")

    # ---- featured 批次手工编排 ----
    def seed_featured(p, trig_build):
        day = p["date"]
        hh, mm = p["time"]
        started = datetime(day.year, day.month, day.day, hh, mm,
                           tzinfo=timezone.utc)
        KB, KO, KC = BRANCHES[p["bi"]]["name"], p["biz"], p["commit"]
        plan = {"bare-metal-rocm": "UNSTABLE", "bare-metal-legacy": "UNSTABLE",
                "sr-iov-rocm": "FAILURE", "dockers-rocm": "RUNNING",
                "navi-desktop": "UNSTABLE"}
        for jname in BRANCHES[p["bi"]]["jobs"]:
            asics, os_name, base = JOBS[jname]
            status = plan[jname]
            conn.execute(insert(builds).values(
                job_id=job_id[jname], build_number=base + p["idx"],
                build_result=None if status == "RUNNING" else status,
                is_building=1 if status == "RUNNING" else 0,
                started_at=started + timedelta(minutes=5),
                duration_ms=None if status == "RUNNING" else
                (240000 if status == "FAILURE" else 3180000),
                first_seen_at=started,
                last_observed_at=started + timedelta(hours=1),
                trigger_run_id=trig_build, kernel_branch=KB,
                kernel_osdb_build_id=KO, kernel_commit_id=KC))
            bid = conn.execute(select(builds.c.build_id).where(
                builds.c.job_id == job_id[jname],
                builds.c.build_number == base + p["idx"])).scalar_one()
            conn.execute(insert(causes).values(
                build_id=bid, cause_index=0,
                upstream_job_full_name="rsl-daily-trigger",
                upstream_build_number=p["trig_number"],
                upstream_build_id=trig_build,
                raw_json={"_class": "hudson.model.cause.UpstreamCause"}))
            stats["builds"] += 1
            bstart = started + timedelta(minutes=5)
            kp = "full:%d:%s" % (p["idx"], jname)
            build_info[bid] = {"job": jname, "number": base + p["idx"],
                               "branch": KB, "commit": KC, "biz": KO,
                               "trig": p["trig_number"],
                               "status": None if status == "RUNNING" else status,
                               "asics": asics, "os": os_name,
                               "sku": SKU.get(asics[0], jname)}

            if jname == "sr-iov-rocm":
                emit_job_failure(bid, bstart, ENV_REASONS[0], kp, "环境准备",
                                 "检查节点 GPU 直通状态后重新触发。")
                finalize_console(bid)
                continue
            if jname == "dockers-rocm":
                for asic in asics:
                    emit_running(bid, bstart, asic, os_name, kp)
                finalize_console(bid)
                continue

            # 完成态 build：逐 asic 编排
            for asic in asics:
                if jname == "bare-metal-rocm" and asic == "MI350X":
                    emit_missing(bid, bstart, asic, os_name, kp)  # 整 asic 报告缺失
                    continue
                results = []
                for suite, case in ALL_CASES:
                    if jname == "bare-metal-rocm":
                        if case == "hip-test" and asic == "MI355X":
                            results.append((suite, case, "FAILED", "FAILED"))
                        elif case == "rocfft-test" and asic == "MI355X":
                            results.append((suite, case, "FAILED", None))
                        else:
                            results.append((suite, case, "PASSED", None))
                    elif jname == "bare-metal-legacy":
                        fail = (case == "rocblas-test" and asic == "MI100") or \
                               (case == "kfd-test" and asic == "MI200")
                        results.append((suite, case, "FAILED" if fail else "PASSED", None))
                    elif jname == "navi-desktop":
                        fail = case == "vaapi-decode-test" and asic == "Navi48"
                        results.append((suite, case, "FAILED" if fail else "PASSED", None))
                ids = emit_execs(bid, bstart, asic, os_name, results, kp)
                stats["execs"] += len(ids)
                for case, st, eid in ids:
                    if st == "FAILED":
                        add_case_analysis(eid, bid, case,
                                          bstart + timedelta(minutes=35))
                        if case == "hip-test":
                            featured_ids.setdefault("hip", []).append(eid)
                        else:
                            featured_ids[case] = eid
            finalize_console(bid)

    # ---- 主循环 ----
    for p in plans:
        rnd = random.Random(p["seed"])
        bi, di = p["bi"], p["di"]
        branch = BRANCHES[bi]["name"]
        day = p["date"]
        hh, mm = p["time"]
        started = datetime(day.year, day.month, day.day, hh, mm,
                           tzinfo=timezone.utc)
        is_featured = p["idx"] == featured_idx
        is_main_today = bi == 1 and di == 13
        is_xdna_today = bi == 4 and di == 13
        incident = di == 6 and bi in (0, 1, 3)
        fail_p = 0.30 if incident else (0.04 if bi == 2 else 0.11)

        # Trigger build
        conn.execute(insert(builds).values(
            job_id=trig_job, build_number=p["trig_number"], build_result="SUCCESS",
            is_building=0, started_at=started,
            duration_ms=(90 + rnd.randint(0, 120)) * 1000,
            first_seen_at=started, last_observed_at=started,
            kernel_branch=branch, kernel_osdb_build_id=p["biz"],
            kernel_commit_id=p["commit"]))
        trig_build = conn.execute(select(builds.c.build_id).where(
            builds.c.job_id == trig_job,
            builds.c.build_number == p["trig_number"])).scalar_one()

        if is_featured:
            seed_featured(p, trig_build)
            continue

        # 下游 build
        for jname in BRANCHES[bi]["jobs"]:
            asics, os_name, base = JOBS[jname]
            bnumber = base + p["idx"]
            status, reason = "SUCCESS", None
            if is_main_today and jname in ("dockers-rocm", "bare-metal-rhel"):
                status = "RUNNING"
            elif is_xdna_today and jname == "dockers-rocm":
                status, reason = "ABORTED", "构建超时 2h 被 Jenkins 中止（测试未完成）"
            elif rnd.random() < 0.07:
                status, reason = "FAILURE", rnd.choice(ENV_REASONS)
            bstart = started + timedelta(minutes=3 + rnd.randint(0, 5))
            dur_ms = {"SUCCESS": 1500 + rnd.randint(0, 2400),
                      "FAILURE": 240, "ABORTED": 7200}.get(status)
            conn.execute(insert(builds).values(
                job_id=job_id[jname], build_number=bnumber,
                build_result=None if status == "RUNNING" else status,
                is_building=1 if status == "RUNNING" else 0,
                started_at=bstart,
                duration_ms=None if dur_ms is None else dur_ms * 1000,
                first_seen_at=bstart,
                last_observed_at=bstart + timedelta(hours=1),
                trigger_run_id=trig_build, kernel_branch=branch,
                kernel_osdb_build_id=p["biz"], kernel_commit_id=p["commit"]))
            bid = conn.execute(select(builds.c.build_id).where(
                builds.c.job_id == job_id[jname],
                builds.c.build_number == bnumber)).scalar_one()
            conn.execute(insert(causes).values(
                build_id=bid, cause_index=0,
                upstream_job_full_name="rsl-daily-trigger",
                upstream_build_number=p["trig_number"],
                upstream_build_id=trig_build,
                raw_json={"_class": "hudson.model.cause.UpstreamCause"}))
            stats["builds"] += 1
            kp = "full:%d:%s" % (p["idx"], jname)
            build_info[bid] = {"job": jname, "number": bnumber, "branch": branch,
                               "commit": p["commit"], "biz": p["biz"],
                               "trig": p["trig_number"],
                               "status": None if status == "RUNNING" else status,
                               "asics": asics, "os": os_name,
                               "sku": SKU.get(asics[0], jname)}

            if status in ("FAILURE", "ABORTED"):
                if status == "ABORTED":
                    emit_job_failure(bid, bstart, reason, kp, "构建超时",
                                     "缩短用例时长或提高超时上限后重跑。")
                else:
                    emit_job_failure(bid, bstart, reason, kp, "环境准备",
                                     "检查节点环境与测试机可达性后重新触发。")
                finalize_console(bid)
                continue
            if status == "RUNNING":
                for asic in asics:
                    emit_running(bid, bstart, asic, os_name, kp)
                finalize_console(bid)
                continue

            # SUCCESS/UNSTABLE：逐 asic 采集
            any_fail = False
            for asic in asics:
                if rnd.random() < 0.06:
                    emit_missing(bid, bstart, asic, os_name, kp)
                    continue
                results = []
                for suite, case in ALL_CASES:
                    if rnd.random() < 0.07:
                        continue  # D9：该 case 未跑，矩阵不渲染
                    st = plan_case_result(rnd, fail_p, case, asic, incident)
                    second = None
                    if st == "FAILED" and rnd.random() < 0.18:
                        second = "PASSED" if rnd.random() < 0.5 else "FAILED"
                    results.append((suite, case, st, second))
                ids = emit_execs(bid, bstart, asic, os_name, results, kp)
                stats["execs"] += len(ids)
                for case, st, eid in ids:
                    if st == "FAILED":
                        any_fail = True
                        add_case_analysis(eid, bid, case,
                                          bstart + timedelta(minutes=35))
                        if incident:
                            incident_fail_ids.append(eid)
            if any_fail:
                build_info[bid]["status"] = "UNSTABLE"
                conn.execute(builds.update().where(
                    builds.c.build_id == bid).values(build_result="UNSTABLE"))
            finalize_console(bid)

    # ---- 批量插入分析 ----
    # evidence_refs 按上游形态写：优先引用已存在的 source_snapshot_id / blob_uri，
    # 行号取 console 正文里的真实行号（不是前端数组下标）。
    for a in analyses:
        eid = a["case_execution_id"]
        bid = a["build_id"]
        snap_id = conn.execute(select(exe.c.source_snapshot_id).where(
            exe.c.case_execution_id == eid)).scalar_one()
        refs = [{"type": "junit_report", "path": "testReport/api/json",
                 "source_snapshot_id": snap_id, "availability": "available"}]
        if bid in console_snap:
            r = {"type": "console_log", "path": CONSOLE_PATH,
                 "source_snapshot_id": console_snap[bid], "availability": "available"}
            span = console_lines.get(bid, {}).get(a["case"])
            if span:
                r["line_start"], r["line_end"] = span
            refs.append(r)
        for ar in artifact_snap.get(bid, []):
            refs.append({"type": "artifact", "path": ar["path"],
                         "source_snapshot_id": ar["source_snapshot_id"],
                         "blob_uri": ar["blob_uri"],
                         "availability": ar["availability"]})
        conn.execute(insert(ana).values(
            agent_analysis_scope="TESTCASE",
            case_execution_id=eid, build_id=None,
            analysis_version=1, analysis_status="completed",
            created_at=a["created_at"],
            finished_at=a["created_at"] + timedelta(seconds=12),
            analyzer_version=ANALYZER, category_id=cat_id.get(a["category"]),
            summary=a["summary"], failure_stage=a["stage"],
            reasoning_basis=a["basis"], next_action=a["next"],
            evidence_refs=refs,
            missing_evidence=a["missing"]))
    for ja in job_analyses:
        bid = ja["build_id"]
        refs = []
        if bid in console_snap:
            span = console_lines.get(bid, {}).get("__job__")
            r = {"type": "console_log", "path": CONSOLE_PATH,
                 "source_snapshot_id": console_snap[bid], "availability": "available",
                 "excerpt": ja["summary"]}
            if span:
                r["line_start"], r["line_end"] = span
            refs.append(r)
        conn.execute(insert(ana).values(
            agent_analysis_scope="JOB", build_id=bid,
            analysis_version=1, analysis_status="completed",
            created_at=ja["created_at"], finished_at=ja["finished_at"],
            analyzer_version=ANALYZER, category_id=cat_id.get("环境问题"),
            summary=ja["summary"], failure_stage=ja["failure_stage"],
            next_action=ja["next_action"], evidence_refs=refs))

    # ---- 人工审查（~10 条，append-only 语义）----
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    def add_review(case_exec_id, reviewer, result, blocking, comment,
                   minutes_ago):
        conn.execute(insert(reviews).values(
            case_execution_id=case_exec_id, review_comment=comment,
            reviewer_id=reviewer,
            reviewed_at=now - timedelta(minutes=minutes_ago),
            blocking_decision=blocking, reviewed_result=result))

    review_count = 0
    # featured：hip-test MI355X 重跑对 → 整格放行（两条执行各一条审查，D8 语义）
    for i, eid in enumerate(featured_ids.get("hip", [])):
        add_review(eid, "张三", "PASS", "Non-blocking",
                   "确认偶发 GPU 抖动，与 KI 无关，整格放行。", 120 - i * 5)
        review_count += 1
    # featured：rocfft MI355X → 确认失败 → 回退（NULL，D7）→ 复核放行（恢复）
    rf = featured_ids.get("rocfft-test")
    if rf:
        add_review(rf, "李四", "FAIL", "Blocking",
                   "确认段错误，登记缺陷跟踪。", 100)
        add_review(rf, "李四", None, "Needs Review",
                   "回退：误判为产品缺陷，恢复机器结果，留痕。", 80)
        add_review(rf, "张三", "PASS", "Non-blocking",
                   "复核确认为显存残留所致，放行。", 60)
        review_count += 3
    # featured：KI 豁免放行
    for case, reviewer, comment, mins in [
            ("rocblas-test", "李四", "对照 KI-2214 容差在范围内，走豁免评审。", 90),
            ("kfd-test", "张三", "KI-2198 网络抖动复现，放行。", 85),
            ("vaapi-decode-test", "李四", "KI-2251 驱动缺陷，等修复版本，豁免放行。", 75)]:
        eid = featured_ids.get(case)
        if eid:
            add_review(eid, reviewer, "PASS", "Non-blocking", comment, mins)
            review_count += 1
    # 失败簇日：零散放行 3 条
    for i, eid in enumerate(incident_fail_ids[:3]):
        add_review(eid, "amd", "PASS", "Non-blocking",
                   "失败簇日抽查：确认为环境抖动，放行。", 70 - i * 10)
        review_count += 1

    return {"plans": len(plans), "featured_idx": featured_idx,
            "analyses": len(analyses), "job_analyses": len(job_analyses),
            "reviews": review_count, **stats}


def main():
    force = "--force" in sys.argv
    with engine.begin() as conn:
        existed = clean(conn)
        if existed and not force:
            print("完整演示数据已存在。如需重建加 --force。")
            return
        if existed:
            clean_blobs()      # 保留对象与库内快照一起重建，避免留下孤儿文件
        info = seed(conn)
    print("完整演示数据已灌入：Trigger %d 个 / 下游 build %d / fetch_run %d / 执行 %d"
          % (info["plans"], info["builds"], info["fetch"], info["execs"]))
    print("TESTCASE 分析 %d 条，JOB 级分析 %d 条，人工审查 %d 条。"
          % (info["analyses"], info["job_analyses"], info["reviews"]))
    print("console 快照 %d 条，artifact 证据快照 %d 条；保留对象目录 %s（%.1f KB）"
          % (info["console"], info["artifacts"], BLOB_DIR, info["blob_bytes"] / 1024))
    with engine.connect() as conn:
        bb, jj = T("jenkins_builds"), T("jenkins_jobs")
        row = conn.execute(select(bb.c.build_id, bb.c.build_number).select_from(
            bb.join(jj, bb.c.job_id == jj.c.job_id)).where(
            jj.c.job_full_name == "rsl-daily-trigger",
            bb.c.kernel_commit_id == "35841d3e")).first()
        if row:
            print("featured 批次 trigger build_id=%d（#%d）→ /run/%d"
                  % (row[0], row[1], row[0]))


if __name__ == "__main__":
    main()