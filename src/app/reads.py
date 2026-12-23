# -*- coding: utf-8 -*-
"""数据装配层：把访问层的原始行组装成页面载荷。

职责（对应架构 §7.3）：
- 批次载荷：Trigger 信息 + 下游 Job 卡片 + 格子聚合 + 报告缺失判定；
- 概览载荷：按天分支卡 + 近 14 天热图（ASIC 维度，配置口径失败数）；
- 失败详情：执行原始行 + 最新分析 + 最新审查 + 证据摘录。

口径（D2/D6/D9）：
- 生效结果一律用视图 effective_result（审查调整后）；
- 失败配置数 = 配置口径（每格子最新生效结果为 fail 计 1）；
- 报告缺失 = 构建已完成（非 building）且该构建全部采集批次中无 available 的 junit 快照；
- notrun 不存在（D9）：矩阵只渲染有执行记录的格子。
"""
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import aggregation as agg

_MISSING = object()  # 内部标记：构建存在但无 junit 报告

# 分支描述（演示口径；与 seed_full/seed_demo 的分支清单一致，正式版可接上游字典）
BRANCH_DESC = {
    "dev/dkms-7.3": "DKMS Daily Promotion Test",
    "dev/main": "Mainline Nightly Regression",
    "release/rocm-6.4": "Release Stabilization",
    "dev/kfd-2.1": "KFD Driver Validation",
    "feature/xdna": "XDNA NPU Bring-up",
}


def _status_of_build(build):
    """构建 → 展示状态：building / SUCCESS / FAILURE / UNSTABLE / ABORTED / 未知。"""
    if build.get("is_building"):
        return "RUNNING"
    return (build.get("build_result") or "UNKNOWN")


_COLLECT_TTL = 60  # 秒：顶栏"最近采集"进程内缓存（数据是周期性采集的，不必每页查库）
_collect_cache = {"at": 0.0, "value": None}


def last_collect(backend):
    """顶栏"最近采集"：近 14 天内最新 Trigger 构建的 started_at（全局口径）。"""
    now = time.monotonic()
    if _collect_cache["value"] is not None and now - _collect_cache["at"] < _COLLECT_TTL:
        return _collect_cache["value"]
    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today - timedelta(days=14), datetime.min.time(), tzinfo=timezone.utc)
    val = None
    for b in backend.builds(trigger_only=True, date_from=start):
        sa = b.get("started_at")
        if sa and (val is None or sa > val):
            val = sa
    _collect_cache["at"] = now
    _collect_cache["value"] = val
    return val


def batch_payload(backend, trigger_build_id):
    """批次（Trigger）页载荷。"""
    trig = backend.build_by_id(trigger_build_id)
    if not trig:
        return None
    downs = backend.downstream_builds(trigger_build_id)
    downs_ids = [d["build_id"] for d in downs]
    running_ids = frozenset(d["build_id"] for d in downs if d.get("is_building"))

    rows = backend.dashboard_rows(build_ids=downs_ids) if downs_ids else []
    cells = agg.compute_cells(rows, running_build_ids=running_ids)
    stats = agg.batch_stats(cells)

    # 下游 Job 卡片：每个 build 的通过/失败（执行口径，含重跑，机器原始状态）+ 报告缺失
    job_cards = []
    missing_reports = []
    job_anomalies = []
    for d in downs:
        d_rows = [r for r in rows if r["build_id"] == d["build_id"]]
        # 执行口径：机器原始 PASS/FAIL 条数（含重跑、跨全部 OS）
        p = sum(1 for r in d_rows if agg.map_status(r["case_status"]) == "pass")
        f = sum(1 for r in d_rows if agg.map_status(r["case_status"]) == "fail")
        # 报告缺失判定：构建完成 + 全部采集批次无 available junit 快照
        # 同时看有没有 console 快照（Job 级日志按钮的显隐依据）
        has_junit = has_console = False
        for fr in backend.fetch_runs_for_build(d["build_id"]):
            snaps = backend.source_snapshots(fr["fetch_run_id"], source_kind="junit")
            if any(s["availability_state"] == "available" for s in snaps):
                has_junit = True
            if any(s["availability_state"] == "available"
                   for s in backend.source_snapshots(fr["fetch_run_id"],
                                                     source_kind="console")):
                has_console = True
            if has_junit and has_console:
                break
        status = _status_of_build(d)
        # Job 异常：存在 completed 的 JOB 级分析（Agent 判定环境/执行异常）
        done_a = [a for a in backend.build_analyses(d["build_id"])
                  if a["analysis_status"] == "completed"]
        abnormal = done_a[0] if done_a else None
        card = {"build_id": d["build_id"], "job": d["job_full_name"],
                "build_number": d["build_number"], "status": status,
                "pass_count": p, "fail_count": f, "exec_count": len(d_rows),
                "duration_ms": d.get("duration_ms"), "started_at": d.get("started_at"),
                "os_list": sorted({r["os_name"] for r in d_rows if r["os_name"]}),
                "asics": sorted({r["asic_name"] for r in d_rows if r["asic_name"]}),
                "abnormal": abnormal,
                "console_available": has_console,
                "missing_report": (status != "RUNNING" and not has_junit)}
        job_cards.append(card)
        if card["missing_report"]:
            missing_reports.append(card)
        if abnormal:
            job_anomalies.append({"card": card, "summary": abnormal.get("summary"),
                                  "stage": abnormal.get("failure_stage"),
                                  "next_action": abnormal.get("next_action")})

    # 批次级统计（对齐预览版 runStats）：配置口径生效结果 + 阻塞/放行/缺失
    failed_cells = [c for c in cells.values() if c["status"] == "fail"]
    blocked = waived = 0
    for c in cells.values():
        last = list(c["latest"].values())
        eff = [agg.map_status(e["effective"]) for e in last]
        mach = [agg.map_status(e["result"]) for e in last]
        if "fail" in eff:
            if any(e.get("blocking") == "Blocking" for e in last):
                blocked += 1
        elif "fail" in mach and "pass" in eff:
            waived += 1
    running_jobs = sum(1 for c in job_cards if c["status"] == "RUNNING")
    st = {"total": len(job_cards), "done": len(job_cards) - running_jobs,
          "running": running_jobs, "abnormal": len(job_anomalies),
          "failed": len(failed_cells), "blocking": blocked, "waived": waived,
          "missing": len(missing_reports)}
    # 最近采集时间：下游 build 的 fetch_run 最新 started_at
    collect_at = None
    for d in downs:
        for fr in backend.fetch_runs_for_build(d["build_id"]):
            if collect_at is None or (fr.get("started_at") and fr["started_at"] > collect_at):
                collect_at = fr.get("started_at")
    return {
        # D11 落地上游字段：kernel_branch / kernel_osdb_build_id / kernel_commit_id
        "trigger": {"build_id": trig["build_id"], "build_number": trig["build_number"],
                    "job": trig["job_full_name"],
                    "kernel_branch": trig.get("kernel_branch"),
                    "kernel_osdb_build_id": trig.get("kernel_osdb_build_id"),
                    "kernel_commit_id": trig.get("kernel_commit_id"),
                    "result": trig.get("build_result"), "started_at": trig.get("started_at"),
                    "duration_ms": trig.get("duration_ms")},
        "job_cards": job_cards,
        "cells": cells,
        "stats": stats,
        "run_stats": st,
        "collect_at": collect_at,
        "missing_reports": missing_reports,
        "job_anomalies": job_anomalies,
        "failed_cells": failed_cells,
    }


def cell_modal(backend, build_id, suite, case, asic):
    """矩阵格子弹窗载荷：该配置在本批次内的全部执行 + 最新分析。"""
    downs = backend.downstream_builds(build_id)
    ids = [build_id] + [d["build_id"] for d in downs]
    rows = backend.dashboard_rows(build_ids=ids, suite_name=suite,
                                  case_name=case, asic_name=asic)
    if not rows:
        return None
    rows.sort(key=lambda r: r["case_execution_id"])
    out = []
    for r in rows:
        raw = backend.case_execution(r["case_execution_id"]) or {}
        out.append({
            "case_execution_id": r["case_execution_id"],
            "job": r["job_full_name"], "build_number": r["build_number"],
            "os": r["os_name"], "sku": r.get("sku_name"),
            "device": r.get("device_name"),
            "started_at": raw.get("execution_started_at"),
            "duration_sec": raw.get("duration_seconds"),
            "result": r["case_status"], "effective": r["effective_result"],
            "reviewed": r.get("reviewed_result"),
            "reviewer": r.get("reviewer_id"),
            "blocking": r.get("blocking_decision"),
            "error": r.get("error_details") or raw.get("error_details"),
        })
    analysis = backend.latest_analysis_for_case(out[-1]["case_execution_id"]) \
        if out else None
    return {"suite": suite, "case": case, "asic": asic, "build_id": build_id,
            "execs": out,
            "evidence": evidence_tags(backend, out[-1]["case_execution_id"],
                                      analysis) if out else [],
            "analysis": analysis and {"summary": analysis.get("summary"),
                                      "stage": analysis.get("failure_stage"),
                                      "next_action": analysis.get("next_action")}}


def matrix_payload(backend, build_id, asic_sel="all", os_sel="all",
                   fail_only=False):
    """测试矩阵载荷（对齐预览版 matrix.js）：套件聚合行 + 用例行。

    - OS 维筛选：execs 按 os 过滤后重算生效状态（含重跑计数 n）；
    - ASIC 维：列选择（all = 全部 ASIC）；
    - 只看失败：仅保留任一列生效 fail 的用例；
    - 套件聚合优先级：fail > running > pass > notrun（数据无用例级 missing）。
    """
    p = batch_payload(backend, build_id)
    if not p:
        return None
    cells = p["cells"]
    asics_all = sorted({c["asic"] for c in cells.values() if c["asic"]})
    oses_all = sorted({e["os"] for c in cells.values() for e in c["execs"]
                       if e["os"]})
    cols = asics_all if asic_sel == "all" or asic_sel not in asics_all \
        else [asic_sel]

    def view(c):
        execs = c["execs"] if os_sel == "all" or os_sel not in oses_all \
            else [e for e in c["execs"] if e["os"] == os_sel]
        if not execs:
            return {"st": "notrun", "n": 0, "execs": []}
        eff = [agg.map_status(e["effective"]) for e in execs]
        if any(e["running"] for e in execs):
            st = "running"
        elif "fail" in eff:
            st = "fail"
        elif "pass" in eff:
            st = "pass"
        elif eff and all(s == "skip" for s in eff):
            st = "skip"
        else:
            st = "unknown"
        return {"st": st, "n": eff.count("fail"), "execs": execs}

    suites = {}
    for c in cells.values():
        suites.setdefault(c["suite"] or "?", {})[(c["case"], c["asic"])] = c
    out = []
    for sname in sorted(suites):
        cases = sorted({k[0] for k in suites[sname]})
        rows = []
        for cname in cases:
            rowcells = {}
            for a in cols:
                c = suites[sname].get((cname, a))
                rowcells[a] = view(c) if c else {"st": "notrun", "n": 0,
                                                 "execs": []}
            rows.append({"case": cname, "cells": rowcells})
        if fail_only:
            rows = [r for r in rows
                    if any(v["st"] == "fail" for v in r["cells"].values())]
        if not rows:
            continue
        marks = {}
        for a in cols:
            st, n = "notrun", 0
            for r in rows:
                v = r["cells"][a]
                if v["st"] == "fail":
                    st, n = "fail", n + v["n"]
                elif st != "fail":
                    if v["st"] == "running":
                        st = "running"
                    elif v["st"] == "pass" and st != "running":
                        st = "pass"
            marks[a] = {"st": st, "n": n}
        out.append({"suite": sname, "rows": rows, "marks": marks,
                    "case_count": len(rows),
                    "fail_cases": sum(1 for r in rows
                                      if any(v["st"] == "fail"
                                             for v in r["cells"].values()))})
    fail = blocking = pass_n = 0
    for c in cells.values():
        v = view(c)
        if v["st"] == "fail":
            fail += 1
            if any(e.get("blocking") == "Blocking" for e in v["execs"]):
                blocking += 1
        elif v["st"] == "pass":
            pass_n += 1
    return {"cols": cols, "asics": asics_all, "oses": oses_all,
            "suites": out,
            "run_stats": p["run_stats"], "collect_at": p["collect_at"],
            "missing_reports": p["missing_reports"],
            "job_anomalies": p["job_anomalies"],
            "summary": {"fail": fail, "blocking": blocking, "pass": pass_n,
                        "missing": 0,
                        "execs": sum(len(c["execs"]) for c in cells.values()),
                        "configs": len(cells)},
            "trigger": p["trigger"], "stats": p["stats"]}


def _day_rows(backend, day):
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return backend.dashboard_rows(date_from=start, date_to=end)


def _day_payload(backend, day):
    """单日聚合载荷（按天缓存单元，D2/§7.3）：每分支的 Trigger 统计 + 热图（ASIC/OS 双维）。

    口径对齐预览版 overview.js：
    - Trigger 统计：下游 job 数/运行中/完成、Job 异常（JOB 分析）、失败配置数（生效结果）、
      阻塞（最新审查 Blocking）、放行（机器失败但生效通过）；
    - 热图 ASIC 维：该分支当日每 (suite,case,asic) 取最新执行，生效 fail 计数；
      OS 维：每执行按 (suite,case,asic,os) 最新计失败；untested=当日该维无记录；
      running=存在运行中构建的执行。
    """
    rows = _day_rows(backend, day)
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    out = {}
    branches = sorted({(t.get("kernel_branch") or "(未标分支)")
                       for t in backend.builds(trigger_only=True, date_from=start, date_to=end)})
    for bname in branches:
        trigs = backend.builds(trigger_only=True, branch=bname, date_from=start, date_to=end)
        trig_infos = []
        down_map = {}   # downstream build_id → trigger build_id
        running_ids = set()
        for t in trigs:
            downs = backend.downstream_builds(t["build_id"])
            downs_ids = [d["build_id"] for d in downs]
            for d in downs:
                down_map[d["build_id"]] = t["build_id"]
                if d.get("is_building"):
                    running_ids.add(d["build_id"])
            trig_rows = [r for r in rows if r["build_id"] in set(downs_ids)]
            latest = {}
            for r in trig_rows:
                k = agg.cell_key(r["suite_name"], r["case_name"], r["asic_name"])
                if k not in latest or r["case_execution_id"] > latest[k]["case_execution_id"]:
                    latest[k] = r
            failed = waived = blocking = abnormal = 0
            for r in latest.values():
                eff = agg.map_status(r["effective_result"])
                machine = agg.map_status(r["case_status"])
                if eff == "fail":
                    failed += 1
                    if r.get("blocking_decision") == "Blocking":
                        blocking += 1
                elif machine == "fail" and eff == "pass":
                    waived += 1
            for d in downs:
                if any(a["analysis_status"] == "completed"
                       for a in backend.build_analyses(d["build_id"])):
                    abnormal += 1
            total = len(downs)
            running = sum(1 for d in downs if d.get("is_building"))
            trig_infos.append({
                "build_id": t["build_id"], "build_number": t["build_number"],
                "job": t["job_full_name"],
                "kernel_branch": t.get("kernel_branch"),
                "kernel_osdb_build_id": t.get("kernel_osdb_build_id"),
                "kernel_commit_id": t.get("kernel_commit_id"),
                "result": t.get("build_result"), "started_at": t.get("started_at"),
                "biz": t.get("kernel_osdb_build_id"),
                "total": total, "done": total - running, "running": running,
                "abnormal": abnormal, "failed": failed, "waived": waived,
                "blocking": blocking,
                "pct": round((total - running) / total * 100) if total else 0,
            })
        # 热图（该分支当日）
        heat_asic, heat_os = {}, {}
        day_rows = [r for r in rows if r.get("kernel_branch") == bname]
        latest_cell = {}
        for r in day_rows:
            k = agg.cell_key(r["suite_name"], r["case_name"], r["asic_name"])
            if k not in latest_cell or r["case_execution_id"] > latest_cell[k]["case_execution_id"]:
                latest_cell[k] = r
            ko = k + "|" + (r["os_name"] or "?")
            if ko not in heat_os or r["case_execution_id"] > heat_os[ko]["case_execution_id"]:
                heat_os[ko] = r
        for r in latest_cell.values():
            a = r["asic_name"]
            if a is None:
                continue
            h = heat_asic.setdefault(a, {"fails": 0, "running": False})
            if agg.map_status(r["effective_result"]) == "fail":
                h["fails"] += 1
            if r["build_id"] in running_ids:
                h["running"] = True
        # OS 维：heat_os 存的是每 (suite,case,asic,os) 的最新执行，再按 os 计数
        os_count = {}
        for r in heat_os.values():
            o = r["os_name"]
            if o is None:
                continue
            h = os_count.setdefault(o, {"fails": 0, "running": False})
            if agg.map_status(r["effective_result"]) == "fail":
                h["fails"] += 1
            if r["build_id"] in running_ids:
                h["running"] = True
        out[bname] = {"triggers": trig_infos, "heat_asic": heat_asic,
                      "heat_os": os_count}
    # 当日出现过的平台维（行列表全集在概览装配层跨天求并）
    asics = sorted({r["asic_name"] for r in rows if r["asic_name"]})
    oses = sorted({r["os_name"] for r in rows if r["os_name"]})
    return {"branches": out, "asics": asics, "oses": oses}


def overview_page_payload(backend, days=14):
    """概览页全量载荷：近 N 天 × 每分支（Trigger 统计 + 双维热图序列）。"""
    today = datetime.now(timezone.utc).date()
    day_list = []
    all_asics, all_oses = set(), set()
    for i in range(days - 1, -1, -1):  # 旧 → 新（热图列序）
        d = today - timedelta(days=i)
        payload = agg.get_day(d, lambda d=d: _day_payload(backend, d))
        all_asics.update(payload["asics"])
        all_oses.update(payload["oses"])
        day_list.append((d, payload))
    asics = sorted(all_asics)
    oses = sorted(all_oses)
    # 每分支 14 天序列（分支并集 × 每日，缺日/缺分支 = 未测试，保证列对齐）
    all_branches = sorted({b for (_, p) in day_list for b in p["branches"]})
    series = {b: {"asic": {a: [] for a in asics}, "os": {o: [] for o in oses}}
              for b in all_branches}
    for (d, payload) in day_list:
        for bname in all_branches:
            bp = payload["branches"].get(bname) or {"heat_asic": {}, "heat_os": {}}
            s = series.setdefault(bname, {"asic": {a: [] for a in asics},
                                          "os": {o: [] for o in oses}})
            for a in asics:
                h = bp["heat_asic"].get(a)
                s["asic"][a].append({"fails": h["fails"], "running": h["running"],
                                     "untested": h is None, "date": d.isoformat()}
                                    if h else {"fails": 0, "running": False,
                                               "untested": True, "date": d.isoformat()})
            for o in oses:
                h = bp["heat_os"].get(o)
                s["os"][o].append({"fails": h["fails"], "running": h["running"],
                                   "untested": h is None, "date": d.isoformat()}
                                  if h else {"fails": 0, "running": False,
                                             "untested": True, "date": d.isoformat()})
    return {"days": [(d, bp) for (d, bp) in day_list], "asics": asics,
            "oses": oses, "series": series, "today": today.isoformat()}


def heat_fails(backend, branch, dim, row, day):
    """热图抽屉：某分支某日某平台（ASIC/OS 维）的失败清单（配置口径，生效结果）。

    ASIC 维：每 (suite,case,asic) 取最新执行，生效 fail 计入；
    OS 维：限定 os_name=row 的执行，每 (suite,case,asic) 取最新，生效 fail 计入。
    """
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
    rows = backend.dashboard_rows(branch=branch, date_from=start,
                                  date_to=start + timedelta(days=1))
    if dim == "OS":
        rows = [r for r in rows if r["os_name"] == row]
    else:
        rows = [r for r in rows if r["asic_name"] == row]
    latest = {}
    for r in rows:
        k = agg.cell_key(r["suite_name"], r["case_name"], r["asic_name"])
        if k not in latest or r["case_execution_id"] > latest[k]["case_execution_id"]:
            latest[k] = r
    out = []
    for r in latest.values():
        if agg.map_status(r["effective_result"]) != "fail":
            continue
        machine = agg.map_status(r["case_status"])
        reviewed = r.get("reviewed_result")
        if r.get("blocking_decision") == "Blocking":
            badge = "blocking"
        elif reviewed == "FAIL":
            badge = "human_fail"
        else:
            badge = "failed"
        out.append({"suite": r["suite_name"], "case": r["case_name"],
                    "asic": r["asic_name"], "os": r["os_name"],
                    "build_id": r["build_id"], "build_number": r["build_number"],
                    "badge": badge, "reviewer": r.get("reviewer_id"),
                    "raw": r.get("error_details")})
    return out


def case_detail(backend, case_execution_id):
    """失败详情载荷：执行 + 分析 + 审查历史 + 证据。"""
    e = backend.case_execution(case_execution_id)
    if not e:
        return None
    analysis = backend.latest_analysis_for_case(case_execution_id)
    review = backend.latest_review_for_case(case_execution_id)
    cid = e.get("case_execution_id")
    bid = backend.case_execution_build_id(cid)
    snap = console_snapshot_for_build(backend, bid) if bid else None
    # 审查历史（全部，倒序）——访问层未暴露列表方法，经 dashboard 行拿 review 字段 + 说明
    return {"execution": e, "analysis": analysis, "review": review,
            "evidence": evidence_tags(backend, cid, analysis),
            # 完整日志入口（Job 级 console 快照）只有快照存在时才给，UI 因此不渲染空按钮
            "build_id": bid,
            "console_available": bool(snap),
            "evidence_captured": _captured_label(backend, cid, snap)}


def _captured_label(backend, case_execution_id, console_snap):
    """证据采集时间：取真实源快照的 captured_at（console 优先，退回 junit）。
    没有任何可用快照时返回 None —— 没有事实就不显示时间。"""
    ts = (console_snap or {}).get("captured_at")
    if ts is None:
        bid = backend.case_execution_build_id(case_execution_id)
        for fr in (backend.fetch_runs_for_build(bid) if bid else []):
            for s in backend.source_snapshots(fr["fetch_run_id"], source_kind="junit"):
                if s["availability_state"] == "available":
                    ts = s.get("captured_at")
                    break
            if ts is not None:
                break
    if hasattr(ts, "strftime"):
        return ts.strftime("%Y-%m-%d %H:%M UTC")
    return str(ts)[:16] if ts else None


# ---- 证据与 Job 级日志（console / artifact 源快照 + 保留对象） ----

BLOB_SCHEME = "file://"
LOG_LINE_CAP = 400          # 抽屉只渲染前 N 行，超出标"已截断"
# 只认我方保留对象目录（与 scripts/seed_full.py 的 DEMO_BLOB_DIR 同一环境变量）；
# 库里 blob_uri 若是别的绝对路径 / Jenkins 活链接，一律不读（上游禁止 blob_uri 当活链接）
BLOB_ROOT = (Path(__file__).resolve().parents[2] /
             os.environ.get("DEMO_BLOB_DIR", "var/demo-blobs")).resolve()


def read_blob(uri, cap=LOG_LINE_CAP):
    """读保留对象正文；只接受 BLOB_ROOT 之下的 file:// URI。

    返回 (行列表, 是否还有更多行)；读不到返回 (None, False)。
    """
    if not uri or not uri.startswith(BLOB_SCHEME):
        return None, False
    try:
        p = Path(uri[len(BLOB_SCHEME):]).resolve()
    except (OSError, ValueError):
        return None, False
    if not p.is_file() or BLOB_ROOT not in p.parents:
        return None, False
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None, False
    return lines[:cap], len(lines) > cap


def _line_level(text):
    """按行前缀判级别（显示层的事，不写进库）。"""
    t = text.strip()
    if t.startswith("ERROR") or t.startswith("E   "):
        return "err"
    if t.startswith("WARN") or "abort" in t.lower() or "not archived" in t.lower():
        return "warn"
    return "info"


def console_snapshot_for_build(backend, build_id):
    """该 build 的 console 源快照（取第一个 available 的采集批次）。"""
    for fr in backend.fetch_runs_for_build(build_id):
        for s in backend.source_snapshots(fr["fetch_run_id"], source_kind="console"):
            if s["availability_state"] == "available":
                return s
    return None


def _console_focus(backend, case_execution_id, snapshot_id):
    """从该用例最新分析的 evidence_refs 里取 console 日志行段（灌数时写进库的真实行号）。
    没有分析、或引用的不是这份 console 快照 → None（不猜行号）。"""
    a = backend.latest_analysis_for_case(case_execution_id) or {}
    for ref in (a.get("evidence_refs") or []):
        if (ref.get("type") == "console_log"
                and ref.get("source_snapshot_id") == snapshot_id
                and ref.get("line_start") and ref.get("line_end")):
            return {"line_start": int(ref["line_start"]),
                    "line_end": int(ref["line_end"]),
                    "excerpt": ref.get("excerpt")}
    return None


def job_log(backend, build_id, case_execution_id=None):
    """Job 级 Jenkins 控制台日志：console 快照 + 保留对象正文。

    返回 {"title","sub","lines":[{n,text,level}],"source_path","availability",
          "truncated","focus"}；没有 console 快照时返回 None（UI 因此不渲染按钮）。
    `case_execution_id` 只用于取 evidence_refs 里已存好的行段，给抽屉做定位高亮。
    """
    b = backend.build_by_id(build_id)
    if not b:
        return None
    snap = console_snapshot_for_build(backend, build_id)
    if not snap:
        return None
    focus = (_console_focus(backend, case_execution_id, snap["source_snapshot_id"])
             if case_execution_id else None)
    lines, more = read_blob(snap.get("blob_uri"))
    if lines is None:
        # 快照在但保留对象读不到：如实说明，不猜内容
        return {"title": "Jenkins 日志 · %s #%d" % (b["job_full_name"],
                                                    b["build_number"]),
                "sub": "保留对象不可读（blob_uri 缺失或文件不存在）",
                "lines": [], "source_path": snap["source_path"],
                "availability": "unknown", "truncated": False,
                "snapshot_id": snap["source_snapshot_id"], "focus": focus}
    return {"title": "Jenkins 日志 · %s #%d" % (b["job_full_name"], b["build_number"]),
            "sub": "来源 Jenkins 控制台日志（保留对象）",
            "lines": [{"n": i + 1, "text": t, "level": _line_level(t)}
                      for i, t in enumerate(lines)],
            "source_path": snap["source_path"],
            "availability": snap["availability_state"],
            "truncated": bool(more or snap.get("is_truncated")),
            "snapshot_id": snap["source_snapshot_id"], "focus": focus}


def _evidence_label(kind, path):
    """标签显示名：数据驱动（有快照才显示），但显示名与上游 artifact 习惯对齐。
    path 本身保留在 title 里，便于对账真实 source_path。"""
    if kind == "junit_report":
        return "junit.xml"
    if kind == "console_log":
        return "consoleText"
    return (path or "").rsplit("/", 1)[-1]


def evidence_tags(backend, case_execution_id, analysis=None):
    """用例/格子的证据标签：由真实源快照与分析引用推导，不硬编码文件名。

    junit 标签来自该 build 的 junit 快照可用性；artifact 标签来自分析引用的
    evidence_refs（其 source_snapshot_id 由灌数时写入的 artifact 快照）。
    """
    out = []
    seen = set()
    for ref in ((analysis or {}).get("evidence_refs") or []):
        path = ref.get("path")
        if not path:
            continue
        key = path
        if key in seen:
            continue
        seen.add(key)
        kind = ref.get("type") or "artifact"
        out.append({"path": path, "kind": kind,
                    "label": _evidence_label(kind, path),
                    "availability": ref.get("availability") or "unknown"})
    if not any(t["kind"] == "junit_report" for t in out):
        bid = backend.case_execution_build_id(case_execution_id)
        state = "unknown"
        if bid is not None:
            for fr in backend.fetch_runs_for_build(bid):
                snaps = backend.source_snapshots(fr["fetch_run_id"],
                                                 source_kind="junit")
                if any(s["availability_state"] == "available" for s in snaps):
                    state = "available"
                    break
                if any(s["availability_state"] == "missing" for s in snaps):
                    state = "missing"
        out.insert(0, {"path": "testReport/api/json", "kind": "junit_report",
                       "label": "junit.xml", "availability": state})
    return out

