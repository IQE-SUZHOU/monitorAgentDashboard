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
from datetime import datetime, timedelta, timezone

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

    # 下游 Job 卡片：每个 build 的通过/失败（执行口径）+ 是否报告缺失
    job_cards = []
    missing_reports = []
    job_anomalies = []
    for d in downs:
        d_rows = [r for r in rows if r["build_id"] == d["build_id"]]
        p = sum(1 for r in d_rows if agg.map_status(r["effective_result"]) == "pass")
        f = sum(1 for r in d_rows if agg.map_status(r["effective_result"]) == "fail")
        # 报告缺失判定：构建完成 + 全部采集批次无 available junit 快照
        has_junit = False
        for fr in backend.fetch_runs_for_build(d["build_id"]):
            snaps = backend.source_snapshots(fr["fetch_run_id"], source_kind="junit")
            if any(s["availability_state"] == "available" for s in snaps):
                has_junit = True
                break
        status = _status_of_build(d)
        card = {"build_id": d["build_id"], "job": d["job_full_name"],
                "build_number": d["build_number"], "status": status,
                "pass_count": p, "fail_count": f, "exec_count": len(d_rows),
                "duration_ms": d.get("duration_ms"), "started_at": d.get("started_at"),
                "missing_report": (status != "RUNNING" and not has_junit)}
        job_cards.append(card)
        if card["missing_report"]:
            missing_reports.append(card)
        # Job 异常：存在 completed 的 JOB 级分析（Agent 判定环境/执行异常）
        job_analyses = backend.build_analyses(d["build_id"])
        done = [a for a in job_analyses if a["analysis_status"] == "completed"]
        if done:
            a = done[0]
            job_anomalies.append({"card": card, "summary": a.get("summary"),
                                  "stage": a.get("failure_stage"),
                                  "next_action": a.get("next_action")})

    # 失败配置（配置口径，生效结果）
    failed_cells = [c for c in cells.values() if c["status"] == "fail"]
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
        "missing_reports": missing_reports,
        "job_anomalies": job_anomalies,
        "failed_cells": failed_cells,
    }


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
    # 审查历史（全部，倒序）——访问层未暴露列表方法，经 dashboard 行拿 review 字段 + 说明
    return {"execution": e, "analysis": analysis, "review": review}
