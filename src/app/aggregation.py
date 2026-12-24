# -*- coding: utf-8 -*-
"""聚合读取层（D2/D9）：格子聚合、状态映射、按天缓存。

口径（与预览版一致，按已定决定调整）：
- 格子键 = suite/case|asic；一个格子背后是多次执行（含重跑、跨环境）；
- 格内按 (job, os) 取最新执行，优先级 fail > running > pass > skip；
- 失败计数 = 执行口径（每条失败执行计 1，含重跑）；
- 审查生效结果直接用视图 effective_result（D6，已含最新审查 COALESCE）；
  回退态（最新审查 reviewed_result=NULL）自然落回机器结果（D7）；
- "待重新审查"/exec_sig 机制已废弃（D5），不移植；
- notrun 已砍掉（D9）：矩阵只显示实际跑过的组合；
  missing 由构建级事实判定（构建完成 + 无 junit 快照），在批次层处理。
"""
import threading
from datetime import date

RAW_PASS = {"PASSED", "PASS", "SUCCESS"}
RAW_FAIL = {"FAILED", "FAIL", "REGRESSION"}
RAW_SKIP = {"SKIPPED", "SKIP"}


def cell_key(suite, case, asic):
    return "%s/%s|%s" % (suite, case, asic)


def map_status(raw):
    """原始/生效结果值 → 界面状态。None → unknown（不伪造）。"""
    if raw is None:
        return "unknown"
    u = str(raw).upper()
    if u in RAW_PASS:
        return "pass"
    if u in RAW_FAIL:
        return "fail"
    if u in RAW_SKIP:
        return "skip"
    return "unknown"


def compute_cells(rows, running_build_ids=frozenset()):
    """dashboard 视图行（一个批次内）→ {cell_key: cell}。

    rows 需含：suite_name/case_name/asic_name/os_name/job_full_name/
    build_id/build_number/case_status/effective_result/execution_started_at/
    case_execution_id/duration_seconds。
    running_build_ids：is_building 的 build_id 集合（视图无此列，调用方传入）。
    """
    cells = {}
    for r in rows:
        key = cell_key(r["suite_name"], r["case_name"], r["asic_name"])
        c = cells.setdefault(key, {
            "suite": r["suite_name"], "case": r["case_name"],
            "asic": r["asic_name"], "execs": []})
        c["execs"].append({
            "execution_id": r["case_execution_id"],
            "job": r["job_full_name"], "build": r["build_number"],
            "build_id": r["build_id"],
            "os": r["os_name"], "sku": r.get("sku_name"), "device": r.get("device_name"),
            "started_at": r.get("execution_started_at"),
            "duration_sec": r.get("duration_seconds"),
            "result": r["case_status"],                       # 机器原始
            "effective": r["effective_result"],                 # 生效（审查调整后）
            "blocking": r.get("blocking_decision"),             # 审查阻塞标记
            "reviewer": r.get("reviewer_id"),                   # 最近审查人
            "error": r.get("error_details"),                    # 原始报错
            "running": r["build_id"] in running_build_ids,
            "summary": r.get("summary"),
        })
    for c in cells.values():
        # 按 (job, os) 取最新（case_execution_id 大者为新）
        latest = {}
        for e in c["execs"]:
            k = (e["job"], e["os"])
            if k not in latest or e["execution_id"] > latest[k]["execution_id"]:
                latest[k] = e
        last = list(latest.values())
        statuses = [map_status(e["effective"]) for e in last]
        if any(e["running"] for e in last):
            status = "running"
        elif "fail" in statuses:
            status = "fail"
        elif "pass" in statuses:
            status = "pass"
        elif statuses and all(s == "skip" for s in statuses):
            status = "skip"
        else:
            status = "unknown"
        c["status"] = status
        c["fail_count"] = sum(1 for e in c["execs"] if map_status(e["effective"]) == "fail")
        c["exec_count"] = len(c["execs"])
        c["latest"] = latest
    return cells


def batch_stats(cells):
    """批次统计（配置口径）：失败/通过/跳过/运行中格子数 + 执行口径失败总数。"""
    stats = {"fail": 0, "pass": 0, "skip": 0, "running": 0, "unknown": 0,
             "exec_fail_total": 0}
    for c in cells.values():
        stats[c["status"]] = stats.get(c["status"], 0) + 1
        stats["exec_fail_total"] += c["fail_count"]
    return stats


# ---- 按天缓存（D2）：写哪天刷哪天；审查写入暂用 invalidate_all（P6 收窄） ----

_cache = {}
_lock = threading.Lock()
_epoch = 0  # 每次失效 +1：防止在途读把失效前查到的旧结果写回缓存


def get_day(day, builder):
    """day: date；builder: 无参函数，返回该天聚合载荷。命中缓存直接返回。

    读-建-存期间若发生失效（审查写入），本次结果不写回缓存（下个请求重建）。
    """
    with _lock:
        hit = _cache.get(day)
        if hit is not None:
            return hit
        epoch = _epoch
    data = builder()
    with _lock:
        if _epoch == epoch:
            _cache[day] = data
    return data


def invalidate_day(day):
    global _epoch
    with _lock:
        _epoch += 1
        _cache.pop(day, None)


def invalidate_all():
    global _epoch
    with _lock:
        _epoch += 1
        _cache.clear()
