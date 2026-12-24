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
    "CI 巡检 Dashboard": "CI Inspection Dashboard",
    "查询：用例 / 分支 / Commit / Build / 报错文本 / FAIL…":
        "Search: case / branch / commit / build / raw error / FAIL…",
    "全局查询": "Global search",
    "数据源 Jenkins · FastAPI 后端 · PostgreSQL":
        "Source: Jenkins · FastAPI backend · PostgreSQL",
    "数据由 Jenkins REST API 采集入库（当前库内为演示数据）":
        "Data is collected from the Jenkins REST API into the database "
        "(the current database holds demo data)",
    "新增 / 删除用户 · 分配用户组与权限":
        "add / remove users · assign groups and permissions",
    "退出登录": "Log out",
    "用户管理": "User management",
    "修改密码": "Change password",
    "修改本人登录密码": "change your own login password",
    "当前账号：": "Signed in as ",
    "原密码": "Current password",
    "新密码（至少 6 位）": "new password (≥6 chars)",
    "确认新密码": "Confirm new password",
    "确认修改": "Change password",
    "取消": "Cancel",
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
    "日志摘录": "log excerpt",
    "打开完整日志": "open full log",
    "采集于": "captured",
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
    "已知现象": "Known symptom",
    "待重核": "needs re-review",
    "V1.1 功能（本期未接入）": "V1.1 feature (not wired in this release)",
    "已知问题匹配（known_issues）为正式版本 V1.1 功能，MVP 版本不上线：后端与上游数据源尚未接入。展示位置保留，接入后此处将显示命中的已知问题编号、标题与状态。":
        "Known-issue matching (known_issues) is an official V1.1 feature and is not shipped in the MVP: the backend and the upstream data source are not wired yet. The display slot is kept; once enabled it will show the matched known-issue ID, title and status.",
    "已知现象归纳依赖 known_issues 数据源，属正式版本 V1.1 功能，MVP 版本不上线（后端与上游未接入）。展示位置保留。":
        "Known-symptom summarisation depends on the known_issues data source; it is an official V1.1 feature not shipped in the MVP (backend and upstream not wired). The display slot is kept.",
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
    "用户名（仅英文和数字）": "username (letters and digits only)",
    "用户名只允许英文和数字；可选任意用户组；管理员改密码会吊销该用户的登录会话（本人当前会话除外）。":
        "Usernames may contain letters and digits only; any group can be assigned; "
        "resetting a password revokes that user's sessions (except the admin's own current session).",
    # 批次页（对齐预览版）
    "每日巡检批次": "daily patrol batch",
    "编号": "no.",
    "自建 Pipeline": "self-built pipeline",
    "分": "min",
    "秒": "s",
    "个阻塞失败 —— Trigger 成功，但下游存在阻塞用例失败，需排查后才能发布。":
        "blocking failures — Trigger succeeded but downstream has blocking case "
        "failures; resolve before release.",
    "查看需排查记录": "view records to investigate",
    "存在异常": "issues present",
    "Trigger 成功，但下游有": "Trigger succeeded, but downstream has",
    "个失败用例、": "failed cases,",
    "个 Job 异常、": "job anomalies,",
    "项报告缺失。": "missing reports.",
    "执行中": "in progress",
    "下游": "downstream",
    "个 Job 仍在运行，结果持续采集。": "jobs still running; results keep being collected.",
    "全部通过": "all passed",
    "下游 Job 全部完成，未发现失败用例。": "all downstream jobs finished, no failed cases.",
    "触发状态": "Trigger status",
    "自身执行结果": "own result",
    "下游完成进度": "downstream progress",
    "个运行中": "running",
    "全部完成": "all done",
    "环境/基础设施异常，测试未开始": "environment/infra anomaly, tests never started",
    "按配置最新结果计，重跑不重复计数": "per-config latest result, reruns not double-counted",
    "人工放行": "manual waivers",
    "项不计入": "excluded",
    "最近采集": "last collected",
    "来源 Jenkins API": "source: Jenkins API",
    "缺失报告": "missing reports",
    "项（缺失 ≠ 零失败）": "(missing ≠ zero failures)",
    "异常": "anomalies",
    "有失败": "with failures",
    "已收起，需关注优先显示": "collapsed; attention-needed shown first",
    "已显示全部": "all shown",
    "一次触发批量拉起下游全部测试 Job，覆盖不同 GPU / OS / 测试计划。Trigger 成功不代表下游全部成功。":
        "One trigger fans out all downstream test jobs across GPU / OS / test plans. "
        "Trigger success does not mean downstream success.",
    "执行记录口径：该 Job 的 PASS / FAIL 执行条数（含重跑、跨全部 OS）；配置级失败数见「异常汇总」":
        "per-execution: PASS/FAIL execution counts for this job (incl. reruns, all OS); "
        "config-level failures see issue summary",
    "（非用例失败）": "(not a case failure)",
    "本批次有": "this batch has",
    "条需要排查的记录": "records to investigate",
    "包含用例失败、Job 异常与报告缺失，已区分“测试未开始”与“用例失败”。":
        "includes case failures, job anomalies and missing reports, distinguishing "
        "\"tests never started\" from \"case failures\".",
    "打开异常汇总": "open issue summary",
    "搜索": "Search",
    "执行记录": "execution records",
    "用例名 / 平台 / OS / Build": "case name / platform / OS / build",
    "全部 ASIC": "All ASICs",
    "全部 OS": "All OS",
    "只看失败": "failed only",
    "收起全部": "collapse all",
    "次执行": "executions",
    "个用例×平台配置（用例数与执行次数分开计；红格数字 = 该配置失败执行记录数，含重跑）":
        "case×platform configs (case count and execution count counted separately; "
        "red number = failed execution records for that config, incl. reruns)",
    "没有匹配的用例。试试关闭“只看失败”或清空搜索。":
        "No matching cases. Try turning off failed-only or clearing the search.",
    "缺失": "missing",
    "用例": "cases",
    "另有": "additional",
    "项机器失败已人工放行，不计入": "machine failures manually waived, not counted",
    "无用例失败。": "No case failures.",
    "人工不通过": "manual fail",
    "判断依据：": "Basis: ",
    "失败详情": "failure details",
    "次（执行记录口径，含重跑）· 点击查看执行记录":
        "(per-execution, incl. reruns) · click to view execution records",
    "人工确认通过（放行整格）": "confirm pass (waive whole cell)",
    "人工确认不通过": "confirm failure",
    "清除人工核对，恢复机器结论": "clear manual review, restore machine result",
    "发生在测试开始前，不计入用例失败": "occurs before tests start, not counted as case failures",
    "无 Job 异常。": "No job anomalies.",
    "判断依据：失败发生在环境准备阶段，JUnit 未生成 —— 属于基础设施问题，影响":
        "Basis: failure in environment prep stage, JUnit not generated — "
        "infrastructure issue, affecting",
    "的结果采集。": "result collection.",
    "缺失 ≠ 零失败，需补齐证据": "missing ≠ zero failures, evidence needed",
    "无缺失报告。": "No missing reports.",
    "构建完成但无 junit 归档": "build finished, no junit archived",
    "失败摘要": "failure summary",
    "阻塞失败：发布受阻": "blocking failure: release blocked",
    "需排查解决后方可放行；人工审查标记为 Blocking。":
        "resolve before release; manual review marked as Blocking.",
    "可能原因": "possible cause",
    "判断依据": "basis",
    "未匹配到已知问题（本期未引入 known_issues）。若确认为新问题，分析结论进入评审队列。":
        "No known-issue match (known_issues not introduced yet). If confirmed new, "
        "the conclusion enters the review queue.",
    "阻塞 · 待解决": "blocking · unresolved",
    "阻塞失败需排查解决后方可放行。": "blocking failures must be resolved before release.",
    "按常规流程处理。": "handled per the regular flow.",
    "核对人": "reviewer",
    "（核对人即登录用户，不允许手填）": "(reviewer is the logged-in user, not editable)",
    "确认通过": "confirm pass",
    "确认不通过": "confirm fail",
    "回退": "revert",
    "测试结果": "test result",
    "上次结果": "previous result",
    "构建来源": "build source",
    "平台 / OS": "platform / OS",
    "采集自 Jenkins testReport / 控制台日志（保留对象）":
        "collected from Jenkins testReport / console log (retained object)",
    "Jenkins 日志": "Jenkins log",
    "可用性": "availability",
    "未归档": "not archived",
    "审查": "review",
    "人工确认通过": "manual confirm pass",
    "人工确认不通过": "manual confirm fail",
    "（人工审查后）": "(after manual review)",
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