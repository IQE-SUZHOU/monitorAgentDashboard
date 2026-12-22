# -*- coding: utf-8 -*-
"""i18n：中英切换（模板/请求层，D13 配套）。

机制（架构 §4/§7）：
- 中文为源语言，模板里 UI 标签一律 {{"_("中文")}}；英文经字典替换，
  未收录的字符串回退中文（不伪造翻译）。
- 语言选择：cookie ma_lang（zh/en），顶栏按钮切换（POST /api/lang 后刷新）。
- 只译 UI 标签；数据叙述（分析摘要/审查备注/分支名等）保持中文原样，
  与预览版口径一致。
- API 返回的 error 消息保持中文（服务端消息，不在本期翻译范围）。
"""

LANG_COOKIE = "ma_lang"
SUPPORTED = ("zh", "en")

# UI 标签字典：中文 → 英文
DICT = {
    # base / 通用
    "搜索用例 / 分支 / commit / 构建号…": "Search cases / branches / commits / build numbers…",
    "用户管理": "User management",
    "退出": "Log out",
    "登录": "Log in",
    "用户名": "Username",
    "密码": "Password",
    "密码（至少 6 位）": "password (≥6 chars)",
    # 概览页
    "每日概览": "Daily overview",
    "今天哪些分支有异常？展开分支查看当日 Trigger 批次与近 14 天失败热图。":
        "Which branches have issues today? Expand a branch to see its Trigger batches "
        "and the 14-day failure heatmap.",
    "近 14 天失败热图（ASIC 维度，配置口径）":
        "Failure heatmap · last 14 days (ASIC dimension, per-config)",
    "失败配置": "failed configs",
    "业务版本": "Biz version",
    "运行中": "Running",
    "当日无 Trigger 批次": "No Trigger batches on this date",
    "日期": "Date",
    "今天": "today",
    "分支": "Branch",
    "全部分支": "All branches",
    "全部版本": "All versions",
    "全部": "All",
    "有异常": "Issues",
    "未完成": "Incomplete",
    "进行中": "In progress",
    "未运行": "Not run",
    "正常": "OK",
    "次 Trigger": "Triggers",
    "失败用例": "failed cases",
    "放行": "waived",
    "当前筛选条件下没有批次。": "No batches under the current filters.",
    "该日期没有 Trigger 记录（未运行）。": "No Trigger records on this date (not run).",
    "触发时间": "Triggered at",
    "触发结果": "Trigger result",
    "下游进度": "Downstream progress",
    "配置口径：最新结果为失败的 用例×平台 配置数；重跑不重复计数，人工放行不计入":
        "Per-config: case×platform configs whose latest result is fail; "
        "reruns not double-counted, manual waivers excluded",
    "自建 Trigger Pipeline：一次触发批量拉起下游测试 Job":
        "Self-built Trigger pipeline: one trigger fans out downstream test jobs",
    "自建": "self-built",
    "阻塞": "Blocking",
    "机器失败但已人工确认通过，不计入失败":
        "machine failed but manually confirmed pass; not counted as failure",
    "失败分布 · 近 14 天": "Failure distribution · last 14 days",
    "按": "By ",
    "点击数字查看当日该平台的失败列表":
        "click a number to see that day's failed configs for the platform",
    "未测试": "not tested",
    "无失败": "no failures",
    "蓝框 = 今天": "blue outline = today",
    # 批次页
    "批次": "Batch",
    "（自建 Pipeline 触发）": "(self-built pipeline trigger)",
    "批次概览": "Batch overview",
    "测试矩阵": "Test matrix",
    "异常汇总": "Issue summary",
    "下游 Job": "Downstream jobs",
    "失败执行（含重跑）": "failed executions (incl. reruns)",
    "报告缺失": "missing reports",
    "Job 异常": "Job abnormal",
    "下游 Job（Trigger fan-out）": "Downstream jobs (Trigger fan-out)",
    "通过": "passed",
    "失败": "failed",
    "执行": "executions",
    "⚠ 报告缺失（构建完成但无 junit 归档）":
        "⚠ report missing (build finished, no junit archived)",
    "Job 异常：": "Job abnormal: ",
    # 矩阵页
    "Suite / 用例": "Suite / case",
    "跳过": "skipped",
    "次失败执行": "failed executions",
    "个用例×平台配置": "case×platform configs",
    "确认误报（放行整格）": "false alarm (pass whole cell)",
    "确认失败": "confirm failure",
    "回退到机器结果": "revert to machine result",
    "✓ 通过 · ✕ 失败（数字=失败执行数） · ⟳ 运行中 · – 跳过 · ↺ 按钮=人工审查（放行整格/确认/回退）":
        "✓ pass · ✕ fail (number = failed executions) · ⟳ running · – skip · ↺ = manual review (pass cell / confirm / revert)",
    # 异常汇总页
    "用例失败（配置口径，按生效结果）": "Case failures (per-config, by effective result)",
    "失败执行数": "failed executions",
    "Agent 分析：": "Agent analysis: ",
    "阶段：": "Stage: ",
    "建议先查：": "Check first: ",
    "尚无 Agent 分析": "No Agent analysis yet",
    "无失败配置": "No failed configs",
    "（缺失 ≠ 零失败）": "(missing ≠ zero failures)",
    "构建完成但无 junit 归档": "build finished, no junit archived",
    "无": "none",
    "Job 异常（测试未开始）": "Job abnormal (tests never started)",
    "建议：": "Suggestion: ",
    # case 详情页
    "← 返回矩阵": "← back to matrix",
    "执行信息": "Execution info",
    "机器结果": "Machine result",
    "生效结果": "Effective result",
    "（人工审查后）": "(after manual review)",
    "耗时": "duration",
    "开始": "started",
    "构建": "build",
    "原始报错": "Raw error",
    "查看日志摘录": "view log excerpt",
    "Agent 分析": "Agent analysis",
    "状态": "status",
    "失败阶段": "failure stage",
    "摘要": "Summary",
    "判断依据": "Reasoning basis",
    "建议先查": "Check first",
    "尚缺证据": "Missing evidence",
    "尚无分析（本执行或该用例最新完成分析不存在）":
        "No analysis yet (no completed analysis for this execution or case)",
    "人工审查": "Manual review",
    "最新：": "Latest: ",
    "回退（机器结果生效）": "reverted (machine result in effect)",
    "尚无审查": "No reviews yet",
    "确认误报（PASS）": "false alarm (PASS)",
    "确认失败（FAIL）": "confirm failure (FAIL)",
    "备注（为什么这么改）": "note (why this change)",
    "提交审查": "submit review",
    "需要 review 权限": "review permission required",
    "本格执行历史": "Execution history for this cell",
    # 用户管理页
    "← 返回概览": "← back to overview",
    "用户": "Users",
    "用户组": "Group",
    "创建时间": "Created at",
    "操作": "Actions",
    "保存组": "save group",
    "新密码（可选，≥6 位）": "new password (optional, ≥6 chars)",
    "改密码": "change password",
    "删除": "delete",
    "新建用户": "Create user",
    "创建": "create",
    "用户组权限": "Group permissions",
    "保存": "save",
    "review = 提交人工审查；manage_users = 用户/组/权限管理。修改即时生效（对方下次请求起算）。":
        "review = submit manual reviews; manage_users = user/group/permission management. "
        "Changes take effect from the user's next request.",
}


def lang_of(request):
    """请求语言：cookie ma_lang，缺省/非法回退 zh。"""
    lang = request.cookies.get(LANG_COOKIE, "zh")
    return lang if lang in SUPPORTED else "zh"


def t(lang, text):
    """翻译单个 UI 字符串；zh 为源语言，未收录回退原文。"""
    if lang == "en":
        return DICT.get(text, text)
    return text