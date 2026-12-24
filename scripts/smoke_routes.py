# -*- coding: utf-8 -*-
"""页面/接口全路由冒烟回归（HTTP 层，不改数据）。

用法：
    .venv/bin/python scripts/smoke_routes.py                 # 需要服务已在 8767 运行
    .venv/bin/python scripts/smoke_routes.py --base http://127.0.0.1:8767
前置：
    1) 数据库已起（deploy/start-db.sh）且有演示数据（scripts/seed_full.py）
    2) 服务已起（.venv/bin/uvicorn src.app.main:app --host 127.0.0.1 --port 8767）
覆盖：
    鉴权（未登录跳转 / API 401）· 全部页面路由 · JSON 接口取值校验 ·
    中英渲染 · 前端 id/class 契约（JS 依赖，不许改） ·
    审查闭环（放行 → 生效 PASS → 回退 → 恢复机器结果，append-only 留痕）
写库的审查记录在脚本结束时按返回的 review_id 删除，演示数据保持原样。
"""
import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

sys.path.insert(0, ".")

from src.access import get_backend  # noqa: E402


class Client:
    """带会话 cookie 的最小 HTTP 客户端。"""

    def __init__(self, base):
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(CookieJar()))

    def req(self, method, path, body=None, ctype="application/json"):
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", ctype)
        try:
            with self.opener.open(req) as resp:
                raw = resp.read().decode("utf-8", "replace")
                return resp.status, resp.geturl(), raw
        except urllib.error.HTTPError as e:
            return e.code, e.geturl(), e.read().decode("utf-8", "replace")

    def get(self, path):
        status, _, raw = self.req("GET", path)
        return status, raw

    def post(self, path, body):
        status, _, raw = self.req("POST", path, body)
        return status, raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8767")
    ap.add_argument("--user", default="adm")
    ap.add_argument("--password", default="admin123")
    args = ap.parse_args()

    c = Client(args.base)
    results = {"pass": 0, "fail": 0}

    def check(name, cond, detail=""):
        if cond:
            results["pass"] += 1
            print(f"PASS  {name}")
        else:
            results["fail"] += 1
            print(f"FAIL  {name} {detail}")

    def code(name, method, path, expect, body=None):
        status, url, raw = c.req("POST" if method == "POST" else "GET",
                                 path, body if method == "POST" else None)
        ok = (status == expect if expect != 307 else "login" in url)
        check(f"{name} {method} {path} → {expect}"
              if expect != 307 else f"{name} {method} {path} → 登录页",
              ok, f"实得 {status} {raw[:120]}")
        return status, raw

    # ---------- 样本数据（从访问层取，避免硬编码 id） ----------
    backend = get_backend()
    triggers = backend.builds(trigger_only=True, limit=5)
    triggers = [t for t in triggers if t.get("started_at")]
    if not triggers:
        print("FAIL  访问层没有 Trigger 构建（先跑 scripts/seed_full.py）")
        return 1
    # builds() 按 build_id 升序返回，这里自己挑最近的 Trigger 做样本
    tb_sample = max(triggers, key=lambda t: t["started_at"])
    bid = tb_sample["build_id"]
    fails = backend.dashboard_rows(failures_only=True, limit=200)
    # 挑一条没有审查记录、且能定位所属批次的失败执行（审查闭环用它）
    target = None
    tbid = None
    for r in fails:
        if backend.latest_review_for_case(r["case_execution_id"]) is not None:
            continue
        b = backend.case_execution_build_id(r["case_execution_id"])
        if b is None:
            continue
        target, tbid = r, b
        break
    if target is None:
        print("FAIL  找不到可定位批次的无审查失败执行，检查演示数据")
        return 1
    suite, case_name, asic = (target["suite_name"], target["case_name"],
                              target["asic_name"])
    print(f"样本批次 build_id={bid}；审查闭环执行 case_execution_id="
          f"{target['case_execution_id']}（{suite}/{case_name}/{asic}）")

    # ---------- 1. 鉴权 ----------
    code("未登录 概览跳转登录页", "GET", "/", 307)
    code("未登录 用户管理页跳转", "GET", "/admin/users", 307)
    code("未登录 修改密码页跳转", "GET", "/account/password", 307)
    code("未登录 修改本人密码", "POST", "/api/me/password", 401,
         {"old_password": "x", "new_password": "y"})
    code("未登录 搜索", "GET", "/api/search?q=kfd", 401)
    code("未登录 格子弹窗", "GET",
         f"/api/cell-modal?build_id={tbid}&suite={urllib.parse.quote(suite)}"
         f"&case={urllib.parse.quote(case_name)}&asic={asic}", 401)
    code("未登录 审查写入", "POST", "/api/reviews", 401,
         {"case_execution_id": target["case_execution_id"],
          "reviewed_result": "PASS"})
    downs = backend.downstream_builds(bid)
    jbid = downs[0]["build_id"] if downs else None
    if jbid is not None:
        code("未登录 Job 日志", "GET", f"/api/job-log?build_id={jbid}", 401)

    # ---------- 2. 登录 ----------
    st, raw = c.post("/api/login", {"username": args.user,
                                    "password": args.password})
    check(f"登录 {args.user}", st == 200, f"实得 {st} {raw[:120]}")
    if st != 200:
        return 1

    # ---------- 3. 页面路由 ----------
    code("健康检查", "GET", "/healthz", 200)
    for name, path in [
        ("概览", "/"),
        ("概览 只看有异常", "/?quick=fail"),
        ("概览 只看进行中", "/?quick=running"),
        ("概览 按分支", "/?branch=all"),
        ("概览 按日期", "/?day=" + tb_sample["started_at"].date().isoformat()),
        ("批次概览", f"/run/{bid}"),
        ("批次概览 展开下游", f"/run/{bid}?open=1"),
        ("批次概览 筛选有失败", f"/run/{bid}?f=fail"),
        ("测试矩阵", f"/run/{bid}/matrix"),
        ("测试矩阵 关掉只看失败", f"/run/{bid}/matrix?fail=0"),
        ("异常汇总", f"/run/{bid}/issues"),
        (f"用例详情 {suite}/{case_name}/{asic}",
         f"/run/{tbid}/case/{urllib.parse.quote(suite)}"
         f"/{urllib.parse.quote(case_name)}/{asic}"),
        ("用户管理页", "/admin/users"),
        ("修改密码页", "/account/password"),
        ("登录页", "/login"),
    ]:
        code(name, "GET", path, 200)
    code("不存在的批次", "GET", "/run/999999", 404)
    code("不存在的用例", "GET",
         f"/run/{tbid}/case/{urllib.parse.quote(suite)}/no-such-case/{asic}",
         404)

    # ---------- 4. JSON 接口与取值校验 ----------
    st, raw = code("搜索 用例名", "GET",
                   f"/api/search?q={urllib.parse.quote(case_name)}", 200)
    try:
        js = json.loads(raw)
        check("搜索返回 cases/builds 两组", "cases" in js and "builds" in js)
    except json.JSONDecodeError:
        check("搜索返回 JSON", False, raw[:120])
    st, raw = code("格子弹窗", "GET",
                   f"/api/cell-modal?build_id={tbid}&suite={urllib.parse.quote(suite)}"
                   f"&case={urllib.parse.quote(case_name)}&asic={asic}", 200)
    modal = json.loads(raw) if raw.startswith("{") else {}
    check("格子弹窗返回 execs 列表", bool(modal.get("execs")), raw[:120])
    check("格子弹窗返回 evidence 字段", "evidence" in modal, raw[:120])
    code("格子弹窗 不存在的配置", "GET",
         f"/api/cell-modal?build_id={tbid}&suite={suite}&case=no-such&asic={asic}",
         404)
    st, raw = code("日志摘录", "GET",
                   f"/api/log?case_execution_id={target['case_execution_id']}", 200)
    check("日志摘录带 stdout/stderr 字段",
          all(k in raw for k in ("stdout_excerpt", "stderr_excerpt")), raw[:120])
    if jbid is not None:
        st, raw = code("Job 日志", "GET", f"/api/job-log?build_id={jbid}", 200)
        try:
            js = json.loads(raw)
            check("Job 日志返回带行号的正文行", bool(js.get("lines")) and
                  all(k in js["lines"][0] for k in ("n", "text", "level")), raw[:120])
            check("Job 日志行号从 1 开始", js["lines"][0]["n"] == 1, str(js)[:120])
        except (json.JSONDecodeError, KeyError, IndexError):
            check("Job 日志返回 JSON 与 lines", False, raw[:120])
    code("Job 日志 不存在的 build", "GET", "/api/job-log?build_id=999999", 404)
    # 用例页"打开完整日志"：带 case_execution_id 时应返回库里的 evidence_refs 行段
    own_bid = backend.case_execution_build_id(target["case_execution_id"])
    if own_bid is not None:
        st, raw = code("Job 日志 用例定位", "GET",
                       f"/api/job-log?build_id={own_bid}"
                       f"&case_execution_id={target['case_execution_id']}", 200)
        try:
            js = json.loads(raw)
            f = js.get("focus")
            ok = bool(f) and 1 <= f["line_start"] <= f["line_end"]
            if ok and f["line_end"] <= len(js.get("lines") or []):
                ok = any(l["n"] >= f["line_start"] for l in js["lines"])
            check("Job 日志定位行段取自 evidence_refs", ok, str(f)[:120])
        except (json.JSONDecodeError, KeyError, TypeError):
            check("Job 日志定位行段取自 evidence_refs", False, raw[:120])
    code("用户列表", "GET", "/api/admin/users", 200)
    branch = tb_sample.get("kernel_branch") or "all"
    day = tb_sample["started_at"].date().isoformat()
    code("热图抽屉", "GET",
         f"/api/heat-fails?branch={urllib.parse.quote(branch)}&dim=ASIC"
         f"&row={asic}&day={day}", 200)
    code("热图抽屉 dim 非法", "GET",
         f"/api/heat-fails?branch={urllib.parse.quote(branch)}&dim=BOGUS&day={day}",
         400)
    code("热图抽屉 日期非法", "GET",
         f"/api/heat-fails?branch={urllib.parse.quote(branch)}&dim=ASIC"
         "&day=not-a-date", 400)
    code("审查取值非法", "POST", "/api/reviews", 400,
         {"case_execution_id": target["case_execution_id"],
          "reviewed_result": "MAYBE"})

    # ---------- 5. 中英渲染 ----------
    c.post("/api/lang", {"lang": "en"})
    _, raw_en = c.get(f"/run/{bid}/matrix")
    check("EN 矩阵页英文标题", "Test matrix" in raw_en, raw_en[:120])
    c.post("/api/lang", {"lang": "zh"})
    _, raw_zh = c.get(f"/run/{bid}/matrix")
    check("中文矩阵页标题", "测试矩阵" in raw_zh, raw_zh[:120])

    # ---------- 6. 前端契约（JS 依赖的 id/class，不许改名） ----------
    _, page_index = c.get("/")
    _, page_batch = c.get(f"/run/{bid}")
    _, page_matrix = c.get(f"/run/{bid}/matrix")
    _, page_case = c.get(
        f"/run/{tbid}/case/{urllib.parse.quote(suite)}"
        f"/{urllib.parse.quote(case_name)}/{asic}")
    _, page_pw = c.get("/account/password")
    contracts = [
        ("全局搜索输入框", page_index, 'id="global-search"'),
        ("搜索结果面板", page_index, 'id="search-results"'),
        ("语言切换按钮", page_index, 'id="lang-toggle"'),
        ("用户菜单 修改密码入口", page_index, 'href="/account/password"'),
        ("修改密码表单", page_pw, 'id="pw-form"'),
        ("修改密码提示区", page_pw, 'id="pw-msg"'),
        ("修改密码 原密码输入", page_pw, 'name="old_password"'),
        ("修改密码 新密码输入", page_pw, 'name="new_password"'),
        ("修改密码 确认新密码输入", page_pw, 'name="confirm_password"'),
        ("用户芯片", page_matrix, 'id="user-chip"'),
        ("退出登录", page_matrix, 'id="logout-btn"'),
        ("权限注入", page_matrix, "__PERMS__"),
        ("格子弹窗入口", page_matrix, 'data-action="cell-open"'),
        ("矩阵快审按钮", page_matrix, "cell-actions"),
        ("审查表单", page_case, 'id="review-form"'),
        ("审查表单隐藏执行 id", page_case, 'id="rv-case"'),
        ("审查结果单选", page_case, 'name="result"'),
        ("审查备注", page_case, 'id="rv-note"'),
        ("审查提示区", page_case, 'id="rv-msg"'),
        ("日志按钮", page_case, "log-btn"),
        ("证据行（标签由数据驱动）", page_case, 'class="evi-row"'),
        ("用例页 执行记录入口（复用格子弹窗）", page_case, 'data-action="cell-open"'),
        ("用例页 完整日志入口", page_case, 'data-action="open-job-log"'),
        ("Job 日志按钮契约", page_batch, 'data-action="open-job-log"'),
        ("known_issues V1.1 展示位文案", page_case, "本期未接入"),
    ]
    for name, html, needle in contracts:
        check(f"契约 {name}", needle in html, f"缺少 {needle}")
    # 布局契约：只看失败开关在工具条上（对齐预览版 mx-toolbar，不在筛选行里）
    i_tool = page_matrix.find('class="mx-toolbar"')
    i_switch = page_matrix.find('id="mx-failed"')
    check("布局 只看失败开关位于工具条", -1 < i_tool < i_switch,
          f"mx-toolbar@{i_tool} mx-failed@{i_switch}")
    css = (Path(__file__).resolve().parents[1] / "src/static/css/base.css").read_text(
        encoding="utf-8")
    check("样式 开关药丸样式已移植（.switch 药丸 + checked 位移）",
          ".switch i::after" in css and ".switch input:checked + i" in css
          and ".switch input:checked + i::after" in css, "缺 .switch 规则")

    # ---------- 7. 审查闭环（写库，收尾清理） ----------
    created = []

    def review(payload):
        st, raw = c.post("/api/reviews", payload)
        rid = None
        if raw.startswith("{"):
            rid = json.loads(raw).get("review_id")
        if rid:
            created.append(rid)
        return st, rid

    cid = target["case_execution_id"]
    def effective():
        st, raw = c.get(
            f"/api/cell-modal?build_id={tbid}&suite={urllib.parse.quote(suite)}"
            f"&case={urllib.parse.quote(case_name)}&asic={asic}")
        for e in (json.loads(raw).get("execs") or []):
            if e["case_execution_id"] == cid:
                return e
        return {}

    base = effective()
    machine = base.get("result")
    check("审查前生效结果 = 机器结果", base.get("effective") == machine,
          f"machine={machine} effective={base.get('effective')}")

    st, rid = review({"case_execution_id": cid, "reviewed_result": "PASS",
                      "reviewer_note": "__smoke_routes__ 放行"})
    check("追加放行审查", st == 200 and rid, f"实得 {st}")
    after = effective()
    check("放行后生效结果 = PASS（D6）", after.get("effective") == "PASS",
          f"effective={after.get('effective')}")
    check("放行后审查人可见", bool(after.get("reviewer")), str(after)[:120])

    st, rid2 = review({"case_execution_id": cid, "reviewed_result": None,
                       "reviewer_note": "__smoke_routes__ 回退"})
    check("追加回退审查", st == 200 and rid2, f"实得 {st}")
    back = effective()
    check("回退后生效结果恢复机器结果（D7）",
          back.get("effective") == machine, f"effective={back.get('effective')}")

    # 整格审查（D8：写满该批次该格全部执行）
    st, raw = c.post("/api/reviews/cell",
                     {"build_id": tbid, "suite": suite, "case": case_name,
                      "asic": asic, "reviewed_result": "PASS",
                      "reviewer_note": "__smoke_routes__ 整格放行"})
    js = json.loads(raw) if raw.startswith("{") else {}
    created += js.get("review_ids") or []
    check("整格放行 applied_to ≥ 1", st == 200 and js.get("applied_to", 0) >= 1,
          f"实得 {st} {raw[:120]}")
    st, raw = c.post("/api/reviews/cell",
                     {"build_id": tbid, "suite": suite, "case": case_name,
                      "asic": asic, "reviewed_result": None,
                      "reviewer_note": "__smoke_routes__ 整格回退"})
    js = json.loads(raw) if raw.startswith("{") else {}
    created += js.get("review_ids") or []
    check("整格回退 applied_to ≥ 1", st == 200 and js.get("applied_to", 0) >= 1,
          f"实得 {st} {raw[:120]}")
    check("回退后该执行生效结果恢复机器结果",
          effective().get("effective") == machine)
    code("整格审查 无执行记录", "POST", "/api/reviews/cell", 404,
         {"build_id": tbid, "suite": suite, "case": "no-such-case",
          "asic": asic, "reviewed_result": "PASS"})

    # 清理本次写入的审查记录（演示数据保持原样）
    if created:
        from sqlalchemy import delete

        if getattr(backend, "t", None) is None:
            print(f"WARN  当前后端不支持清理，请手工删除 review_id={created}")
        else:
            with backend.engine.begin() as conn:
                r = backend.t("manual_review_results", conn)
                n = conn.execute(delete(r).where(
                    r.c.review_id.in_(created))).rowcount
            check(f"清理冒烟审查记录 {len(created)} 条", n == len(created),
                  f"实删 {n}")
    left = effective()
    check("清理后生效结果回到机器结果", left.get("effective") == machine,
          f"effective={left.get('effective')}")

    # ---------- 8. 用户管理 / 密码闭环（写库，收尾清理） ----------
    def err_msg(raw_body):
        try:
            return json.loads(raw_body).get("error") or ""
        except (json.JSONDecodeError, AttributeError):
            return raw_body

    st, raw = c.get("/api/admin/users")
    adm_data = json.loads(raw) if raw.startswith("{") else {}
    all_users = adm_data.get("users") or []
    all_groups = adm_data.get("groups") or []
    adm_row = next((u for u in all_users if u["username"] == args.user), None)
    check("默认管理员存在且属于管理员组",
          bool(adm_row) and adm_row.get("group") == "管理员", str(adm_row))
    gid_by_name = {g["name"]: g["id"] for g in all_groups}
    check("默认用户组齐全（管理员/工程师/访客）",
          all(n in gid_by_name for n in ("管理员", "工程师", "访客")),
          str(list(gid_by_name)))
    gid_admin = gid_by_name.get("管理员")
    gid_eng = gid_by_name.get("工程师")
    gid_visitor = gid_by_name.get("访客")

    tmp_visitor, tmp_admin = "smokevisitor", "smokeadmin"
    for old in all_users:
        if old["username"] in (tmp_visitor, tmp_admin):
            c.req("DELETE", f"/api/admin/users/{old['id']}")

    for bad in ("bad name", "张三", "bad-user", "smoke_1"):
        st, raw = c.post("/api/admin/users",
                         {"username": bad, "password": "init1234",
                          "group_id": gid_visitor})
        check(f"非法用户名被拒 [{bad}]",
              st == 400 and "英文和数字" in err_msg(raw), f"{st} {raw[:80]}")
    st, raw = c.post("/api/admin/users",
                     {"username": tmp_visitor, "password": "123",
                      "group_id": gid_visitor})
    check("密码过短被拒（新建用户）", st == 400, f"{st} {raw[:80]}")

    st, raw = c.post("/api/admin/users",
                     {"username": tmp_visitor, "password": "init1234",
                      "group_id": gid_visitor})
    check("管理员创建访客账号", st == 200, f"{st} {raw[:80]}")
    st, raw = c.get("/api/admin/users")
    users_now = {u["username"]: u for u in json.loads(raw).get("users", [])}
    vu = users_now.get(tmp_visitor, {})
    v_uid = vu.get("id")
    check("新用户出现在列表且属于访客组",
          bool(v_uid) and vu.get("group") == "访客", str(vu))
    st, raw = c.post("/api/admin/users",
                     {"username": tmp_visitor, "password": "init1234",
                      "group_id": gid_visitor})
    check("重复用户名被拒", st == 400 and "已存在" in err_msg(raw),
          f"{st} {raw[:80]}")

    cv = Client(args.base)
    st, raw = cv.post("/api/login", {"username": tmp_visitor,
                                     "password": "init1234"})
    check("临时访客登录", st == 200, f"{st} {raw[:80]}")
    st, html = cv.get("/")
    check("非管理员首页可访问", st == 200, f"{st}")
    check("非管理员菜单仅改密与退出（无用户管理入口）",
          'href="/account/password"' in html and 'id="logout-btn"' in html
          and "/admin/users" not in html, "菜单含用户管理入口")
    st, raw = cv.get("/admin/users")
    check("非管理员访问用户管理页 403", st == 403, f"{st} {raw[:80]}")
    st, raw = cv.get("/api/admin/users")
    check("非管理员访问用户管理接口 403", st == 403, f"{st} {raw[:80]}")
    st, raw = cv.post("/api/reviews",
                      {"case_execution_id": cid, "reviewed_result": "PASS"})
    check("访客无 review 权限不能提交审查", st == 403, f"{st} {raw[:80]}")
    st, raw = cv.get("/account/password")
    check("非管理员可打开修改密码页",
          st == 200 and 'id="pw-form"' in raw, f"{st}")

    st, raw = cv.post("/api/me/password",
                      {"old_password": "wrong", "new_password": "next1234"})
    check("本人改密 原密码错误被拒",
          st == 400 and "原密码" in err_msg(raw), f"{st} {raw[:80]}")
    st, raw = cv.post("/api/me/password",
                      {"old_password": "init1234", "new_password": "short"})
    check("本人改密 新密码过短被拒", st == 400, f"{st} {raw[:80]}")

    cv2 = Client(args.base)
    st, _ = cv2.post("/api/login", {"username": tmp_visitor,
                                    "password": "init1234"})
    check("访客第二会话登录", st == 200, f"{st}")
    st, raw = cv.post("/api/me/password",
                      {"old_password": "init1234", "new_password": "next1234"})
    check("本人修改密码成功", st == 200, f"{st} {raw[:80]}")
    st, _ = cv.get("/")
    check("本人改密后当前会话仍有效", st == 200, f"{st}")
    status, url, _ = cv2.req("GET", "/")
    check("本人改密后其他会话被吊销", "login" in url, f"{status} {url}")
    st, raw = cv.post("/api/login", {"username": tmp_visitor,
                                     "password": "init1234"})
    check("改密后旧密码不能登录", st == 401, f"{st} {raw[:80]}")
    st, raw = cv.post("/api/login", {"username": tmp_visitor,
                                     "password": "next1234"})
    check("改密后新密码可登录", st == 200, f"{st} {raw[:80]}")

    st, _, raw = c.req("PUT", f"/api/admin/users/{v_uid}",
                       {"password": "reset1234"})
    check("管理员重置访客密码", st == 200, f"{st} {raw[:80]}")
    status, url, _ = cv.req("GET", "/")
    check("管理员重置密码后原会话被吊销", "login" in url, f"{status} {url}")
    st, raw = cv.post("/api/login", {"username": tmp_visitor,
                                     "password": "reset1234"})
    check("重置后的新密码可登录", st == 200, f"{st} {raw[:80]}")

    st, _, raw = c.req("PUT", f"/api/admin/users/{v_uid}",
                       {"group_id": gid_eng})
    check("管理员调整访客为工程师组", st == 200, f"{st} {raw[:80]}")
    st, raw = c.get("/api/admin/users")
    vu2 = next((u for u in json.loads(raw).get("users", [])
                if u["id"] == v_uid), {})
    check("用户组调整已生效", vu2.get("group") == "工程师", str(vu2))

    st, raw = c.post("/api/admin/users",
                     {"username": tmp_admin, "password": "init1234",
                      "group_id": gid_admin})
    check("管理员可创建管理员组用户", st == 200, f"{st} {raw[:80]}")
    st, raw = c.get("/api/admin/users")
    au = next((u for u in json.loads(raw).get("users", [])
               if u["username"] == tmp_admin), {})
    a_uid = au.get("id")
    ca = Client(args.base)
    st, raw = ca.post("/api/login", {"username": tmp_admin,
                                     "password": "init1234"})
    check("临时管理员登录", st == 200, f"{st} {raw[:80]}")
    st, raw = ca.post("/api/me/password",
                      {"old_password": "init1234", "new_password": "admnext1"})
    check("管理员本人改密成功", st == 200, f"{st} {raw[:80]}")
    ca2 = Client(args.base)
    st, raw = ca2.post("/api/login", {"username": tmp_admin,
                                      "password": "admnext1"})
    check("管理员改密后新密码可登录", st == 200, f"{st} {raw[:80]}")

    st, _, raw = c.req("DELETE", f"/api/admin/users/{adm_row['id']}")
    check("管理员不能删除当前登录账号",
          st == 400 and "当前登录" in err_msg(raw), f"{st} {raw[:60]}")
    st, _, raw = c.req("PUT", f"/api/admin/users/{adm_row['id']}",
                       {"group_id": gid_visitor})
    check("管理员不能把自己降为无管理权限组",
          st == 400 and "manage_users" in err_msg(raw), f"{st} {raw[:80]}")
    st, _, raw = c.req("PUT", f"/api/admin/groups/{gid_admin}/perms",
                       {"perms": ["review"]})
    check("不能移除自己所在组 manage_users 权限",
          st == 400 and "manage_users" in err_msg(raw), f"{st} {raw[:80]}")
    st, raw = c.get("/api/admin/users")
    adm_group = next((g for g in json.loads(raw).get("groups", [])
                      if g["id"] == gid_admin), {})
    check("管理员组权限未被误改",
          "manage_users" in (adm_group.get("perms") or []), str(adm_group))

    for uname, uid in ((tmp_visitor, v_uid), (tmp_admin, a_uid)):
        if uid:
            st, _, raw = c.req("DELETE", f"/api/admin/users/{uid}")
            check(f"管理员销毁账号 {uname}", st == 200, f"{st} {raw[:60]}")
    st, raw = cv.post("/api/login", {"username": tmp_visitor,
                                     "password": "reset1234"})
    check("已删除账号无法登录", st == 401, f"{st} {raw[:80]}")
    st, raw = c.get("/api/admin/users")
    left_names = [u["username"] for u in json.loads(raw).get("users", [])]
    check("临时账号已从列表清除",
          tmp_visitor not in left_names and tmp_admin not in left_names,
          str(left_names))

    print(f"\n=== 全路由冒烟：PASS={results['pass']} FAIL={results['fail']} ===")
    return 0 if results["fail"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
