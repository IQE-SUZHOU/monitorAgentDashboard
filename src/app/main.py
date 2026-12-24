# -*- coding: utf-8 -*-
"""FastAPI 应用入口（D13）：Jinja2 页面渲染 + 少量 JSON 交互接口。

页面主体服务端渲染（每页按范围查询取数）；审查提交/搜索/日志等动态动作走 JSON。
访问层经 src.access.get_backend() 接缝（D12），业务代码不感知底层实现。
"""
import logging
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from ..access import get_backend
from . import aggregation as agg
from . import auth
from . import i18n
from . import reads
from .logging_conf import configure_logging

BASE = Path(__file__).resolve().parents[2]
_STATIC_DIR = BASE / "src" / "static"
templates = Jinja2Templates(directory=str(BASE / "src" / "templates"))

LOG_FILE = configure_logging()
log = logging.getLogger("monitoragent.app")
access_log = logging.getLogger("monitoragent.access")

app = FastAPI(title="monitorAgentDashboard")
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

backend = None  # 启动时经 startup 初始化


@app.middleware("http")
async def _access_log(request: Request, call_next):
    path = request.url.path
    t0 = time.perf_counter()
    status = 500
    try:
        resp = await call_next(request)
        status = resp.status_code
        return resp
    finally:
        if not path.startswith("/static/") and path != "/healthz":
            client = request.client.host if request.client else "-"
            ms = (time.perf_counter() - t0) * 1000
            access_log.log(
                logging.ERROR if status >= 500 else logging.INFO,
                "%s %s %d %.1fms client=%s",
                request.method, path, status, ms, client)


@app.on_event("startup")
def _startup():
    global backend
    backend = get_backend()
    created = auth.ensure_default_admin()
    if created:
        log.warning("空库初始化：已创建默认管理员 %s / %s，请登录后尽快修改密码",
                    auth.DEFAULT_ADMIN_USER, auth.DEFAULT_ADMIN_PASSWORD)
    log.info("服务启动完成：backend=%s log_file=%s",
             type(backend).__name__, LOG_FILE or "(仅控制台)")


def _me(request: Request):
    return auth.user_by_token(request.cookies.get(auth.COOKIE))


def _need_login(request: Request):
    me = _me(request)
    if me is None:
        return None, RedirectResponse("/login")
    return me, None


def _tr(request):
    """当前请求的翻译函数（注入模板为 _）。"""
    lang = i18n.lang_of(request)
    return lambda s: i18n.t(lang, s)


@lru_cache(maxsize=1)
def _assets_version():
    """静态资源版本号：css/js 中最新的 mtime（改了样式/脚本浏览器不会再用旧缓存）。"""
    mt = 0
    for sub in ("css", "js"):
        d = _STATIC_DIR / sub
        if d.is_dir():
            for f in d.rglob("*"):
                if f.is_file():
                    mt = max(mt, int(f.stat().st_mtime))
    return mt


def _tpl(request, name, ctx):
    """模板渲染 + i18n 注入（_ / lang）+ 静态资源版本号（防浏览器缓存旧 JS/CSS）。"""
    ctx = dict(ctx)
    ctx["_"] = _tr(request)
    ctx["lang"] = i18n.lang_of(request)
    ctx["assets_v"] = _assets_version()
    lc = reads.last_collect(backend) if backend is not None else None
    ctx.setdefault("last_collect", lc.strftime("%Y-%m-%d %H:%M:%S") if lc else "—")
    return templates.TemplateResponse(request, name, ctx)


def _sid_cookie(token, max_age):
    return {"key": auth.COOKIE, "value": token, "path": "/",
            "httponly": True, "samesite": "lax", "max_age": max_age}


# ---- 登录态 ----

@app.get("/login")
def login_page(request: Request):
    return _tpl(request, "login.html", {"me": None})


class LoginBody(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def api_login(body: LoginBody):
    u = auth.login(body.username.strip(), body.password)
    if not u:
        return JSONResponse({"error": "用户名或密码错误"}, status_code=401)
    me = {k: u[k] for k in ("id", "name", "group", "perms")}
    resp = JSONResponse({"ok": True, "me": me})
    resp.set_cookie(**_sid_cookie(u["token"], auth.SESSION_DAYS * 86400))
    return resp


@app.post("/api/logout")
def api_logout(request: Request):
    auth.logout(request.cookies.get(auth.COOKIE))
    resp = JSONResponse({"ok": True})
    resp.set_cookie(**_sid_cookie("", 0))
    return resp


class LangBody(BaseModel):
    lang: str


@app.post("/api/lang")
def api_set_lang(request: Request, body: LangBody):
    """切换界面语言（cookie ma_lang）；zh/en。"""
    lang = body.lang if body.lang in i18n.SUPPORTED else "zh"
    resp = JSONResponse({"ok": True, "lang": lang})
    resp.set_cookie(key=i18n.LANG_COOKIE, value=lang, path="/",
                    max_age=180 * 86400)
    return resp


@app.get("/account/password")
def password_page(request: Request):
    me, redir = _need_login(request)
    if redir:
        return redir
    return _tpl(request, "password.html", {"me": me})


class PasswordChangeBody(BaseModel):
    old_password: str
    new_password: str


@app.post("/api/me/password")
def api_change_password(request: Request, body: PasswordChangeBody):
    """本人修改密码（所有登录用户可用；改后吊销该账号其他会话）。"""
    me = _me(request)
    if me is None:
        return JSONResponse({"error": "未登录"}, status_code=401)
    try:
        auth.change_password(me["id"], body.old_password, body.new_password,
                             request.cookies.get(auth.COOKIE))
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True}


@app.get("/healthz")
def healthz():
    return {"ok": True, "backend": type(backend).__name__ if backend else None}


# ---- 页面：每日概览 ----

@app.get("/")
def overview(request: Request, day: str = "", branch: str = "all",
             biz: str = "all", quick: str = "all"):
    """每日概览（对齐预览版：筛选栏 + 可展开分支卡 + 双维热图 + 热图抽屉）。

    筛选走查询参数（SSR 重渲染）：day/branch/biz/quick。
    """
    me, redir = _need_login(request)
    if redir:
        return redir
    today = datetime.now(timezone.utc).date()
    try:
        sel_day = datetime.fromisoformat(day).date() if day else today
    except ValueError:
        sel_day = today
    if quick not in ("all", "fail", "running"):
        quick = "all"
    data = reads.overview_page_payload(backend, days=14)
    day_options = [{"iso": (today - timedelta(days=i)).isoformat(),
                    "is_today": i == 0} for i in range(6, -1, -1)]
    # 业务版本选项：所选日全部 Trigger 的版本（对齐预览版 bizSet 口径）
    biz_set = {t["biz"] for (d, bp) in data["days"] if d == sel_day
               for b in bp["branches"].values() for t in b["triggers"]
               if t["biz"] is not None}
    biz_options = sorted(biz_set)
    if biz != "all" and biz not in [str(v) for v in biz_options]:
        biz = "all"
    cards = []
    for bname in sorted(data["series"].keys()):
        if branch != "all" and branch != bname:
            continue
        day_bp = next((bp for (d, bp) in data["days"]
                       if d == sel_day and bname in bp["branches"]), None)
        trigs = day_bp["branches"][bname]["triggers"] if day_bp else []
        if biz != "all":
            trigs = [t for t in trigs if str(t["biz"]) == biz]
        shown = trigs
        if quick == "fail":
            shown = [t for t in trigs if t["failed"] or t["abnormal"] or t["blocking"]]
        elif quick == "running":
            shown = [t for t in trigs if t["running"]]
        if not trigs:
            conc = "none"
        elif any(t["failed"] or t["abnormal"] or t["blocking"] for t in trigs):
            conc = "fail"
        elif any(t["running"] for t in trigs):
            conc = "running"
        else:
            conc = "ok"
        cards.append({
            "name": bname, "desc": reads.BRANCH_DESC.get(bname, ""),
            "trigs": trigs, "shown": shown, "conc": conc,
            "failed": sum(t["failed"] for t in trigs),
            "waived": sum(t["waived"] for t in trigs),
            "heat_asic": data["series"][bname]["asic"],
            "heat_os": data["series"][bname]["os"],
        })
    if cards and branch == "all":
        cards[0]["expanded"] = True  # 默认展开第一个分支（对齐预览版）
    heat_cols = [{"iso": d.isoformat(), "label": d.strftime("%m-%d"),
                  "is_today": d == today} for (d, _bp) in data["days"]]
    return _tpl(request, "index.html",
                {"me": me, "cards": cards, "day_options": day_options,
                 "biz_options": biz_options, "heat_cols": heat_cols,
                 "all_branches": sorted(data["series"].keys()),
                 "asics": data["asics"], "oses": data["oses"],
                 "state": {"day": sel_day.isoformat(), "branch": branch,
                           "biz": biz, "quick": quick},
                 "today": today.isoformat()})


@app.get("/api/heat-fails")
def api_heat_fails(request: Request, branch: str, dim: str = "ASIC",
                   row: str = "", day: str = ""):
    """热图抽屉数据：某分支某日某平台的失败清单（配置口径，生效结果）。"""
    me = _me(request)
    if me is None:
        return JSONResponse({"error": "未登录"}, status_code=401)
    try:
        d = datetime.fromisoformat(day).date() if day else \
            datetime.now(timezone.utc).date()
    except ValueError:
        return JSONResponse({"error": "day 非法"}, status_code=400)
    if dim not in ("ASIC", "OS"):
        return JSONResponse({"error": "dim 须为 ASIC 或 OS"}, status_code=400)
    items = reads.heat_fails(backend, branch, dim, row, d)
    return {"branch": branch, "dim": dim, "row": row,
            "date": d.isoformat(), "fails": items}


@app.get("/api/cell-modal")
def api_cell_modal(request: Request, build_id: int, suite: str, case: str,
                   asic: str):
    """矩阵格子弹窗：该配置在本批次内的全部执行 + 最新分析。"""
    if _me(request) is None:
        return JSONResponse({"error": "未登录"}, status_code=401)
    p = reads.cell_modal(backend, build_id, suite, case, asic)
    if not p:
        return JSONResponse({"error": "配置不存在"}, status_code=404)
    return p


# ---- 页面：批次概览 ----

@app.get("/run/{build_id}")
def batch_page(request: Request, build_id: int, f: str = "all", open: str = ""):
    me, redir = _need_login(request)
    if redir:
        return redir
    p = reads.batch_payload(backend, build_id)
    if not p:
        return JSONResponse({"error": "run not found"}, status_code=404)
    # 下游 Job 筛选 chips + 超过 12 个默认折叠（需关注优先，对齐预览版 run.js）
    flt = f if f in ("all", "abnormal", "running", "fail") else "all"
    opened = open == "1"
    cards = p["job_cards"]
    if flt == "abnormal":
        cards = [c for c in cards if c["abnormal"]]
    elif flt == "running":
        cards = [c for c in cards if c["status"] == "RUNNING"]
    elif flt == "fail":
        cards = [c for c in cards if c["fail_count"] > 0]
    big = len(p["job_cards"]) > 12
    shown, extra = cards, []
    if big and not opened:
        att = [c for c in cards if c["abnormal"] or c["status"] == "RUNNING"
               or c["fail_count"] > 0]
        base = att if att else cards
        shown, extra = base[:12], base[12:]
    return _tpl(request, "batch.html", {"me": me, "p": p, "build_id": build_id,
                                        "flt": flt, "opened": opened, "big": big,
                                        "shown": shown, "extra": extra,
                                        "n_abn": sum(1 for c in p["job_cards"] if c["abnormal"]),
                                        "n_run": sum(1 for c in p["job_cards"] if c["status"] == "RUNNING"),
                                        "n_fail": sum(1 for c in p["job_cards"] if c["fail_count"] > 0)})


# ---- 页面：测试矩阵 ----

@app.get("/run/{build_id}/matrix")
def matrix_page(request: Request, build_id: int, asic: str = "all",
                os: str = "all", fail: str = "1"):
    me, redir = _need_login(request)
    if redir:
        return redir
    p = reads.matrix_payload(backend, build_id, asic_sel=asic, os_sel=os,
                             fail_only=fail == "1")
    if not p:
        return JSONResponse({"error": "run not found"}, status_code=404)
    return _tpl(request, "matrix.html",
                {"me": me, "p": p, "build_id": build_id,
                 "asic_sel": asic, "os_sel": os, "fail_only": fail == "1"})


# ---- 页面：异常汇总 ----

@app.get("/run/{build_id}/issues")
def issues_page(request: Request, build_id: int):
    me, redir = _need_login(request)
    if redir:
        return redir
    p = reads.batch_payload(backend, build_id)
    if not p:
        return JSONResponse({"error": "run not found"}, status_code=404)
    # 失败配置补充最新分析摘要 + 最新执行的报错/审查信息（供异常汇总展示）
    failed = []
    for c in p["failed_cells"]:
        latest_execs = sorted(c["latest"].values(),
                              key=lambda e: e["execution_id"], reverse=True)
        analysis = None
        for e in latest_execs:
            a = backend.latest_analysis_for_case(e["execution_id"])
            if a:
                analysis = a
                break
        last = latest_execs[0] if latest_execs else {}
        human = (last.get("effective") and
                 agg.map_status(last.get("effective")) == "fail" and
                 agg.map_status(last.get("result")) != "fail")
        failed.append({"cell": c, "analysis": analysis,
                       "error": last.get("error"),
                       "human": human, "reviewer": last.get("reviewer"),
                       "blocking": any(e.get("blocking") == "Blocking"
                                       for e in latest_execs)})
    return _tpl(request, "issues.html",
                {"me": me, "p": p, "failed": failed, "build_id": build_id})
    latest = rows[-1]
    det = reads.case_detail(backend, latest["case_execution_id"])
    # 视图（上游口径）不含 execution_started_at，从原始执行行补上
    raw_exec = det.get("execution") or {}
    if raw_exec.get("execution_started_at"):
        latest["execution_started_at"] = raw_exec["execution_started_at"]
    return _tpl(request, "case.html",
                                      {"me": me, "det": det, "history": rows,
                                       # 执行信息块用视图行（含 effective_result/build_id），
                                       # det.execution 是原始表行（无这两列）
                                       "latest": latest,
                                       "build_id": build_id, "suite": suite,
                                       "case": case, "asic": asic})


# ---- 页面：失败详情 ----

@app.get("/run/{build_id}/case/{suite}/{case}/{asic}")
def case_page(request: Request, build_id: int, suite: str, case: str, asic: str):
    me, redir = _need_login(request)
    if redir:
        return redir
    downs = backend.downstream_builds(build_id)
    ids = [build_id] + [d["build_id"] for d in downs]
    rows = backend.dashboard_rows(build_ids=ids, suite_name=suite,
                                  case_name=case, asic_name=asic)
    if not rows:
        return JSONResponse({"error": "case not found"}, status_code=404)
    rows.sort(key=lambda r: r["case_execution_id"])
    latest = rows[-1]
    det = reads.case_detail(backend, latest["case_execution_id"])
    # 视图（上游口径）不含 execution_started_at，从原始执行行补上
    raw_exec = det.get("execution") or {}
    if raw_exec.get("execution_started_at"):
        latest["execution_started_at"] = raw_exec["execution_started_at"]
    return _tpl(request, "case.html",
                                      {"me": me, "det": det, "history": rows,
                                       # 执行信息块用视图行（含 effective_result/build_id），
                                       # det.execution 是原始表行（无这两列）
                                       "latest": latest,
                                       "build_id": build_id, "suite": suite,
                                       "case": case, "asic": asic})


# ---- JSON：搜索 / 日志 ----

@app.get("/api/search")
def api_search(request: Request, q: str = ""):
    me, _ = _me(request), None
    if _me(request) is None:
        return JSONResponse({"error": "未登录"}, status_code=401)
    q = (q or "").strip()
    if not q:
        return {"q": q, "cases": [], "builds": []}
    r = backend.search(q, limit=20)
    return {"q": q,
            "cases": [{"case_execution_id": c["case_execution_id"],
                       "suite": c["suite_name"], "case": c["case_name"],
                       "asic": c["asic_name"], "build_id": c["build_id"],
                       "status": c["effective_result"]} for c in r["cases"]],
            "builds": [{"build_id": b["build_id"], "job": b["job_full_name"],
                        "build_number": b["build_number"],
                        "kernel_branch": b.get("kernel_branch")}
                       for b in r["builds"]]}


@app.get("/api/log")
def api_log(request: Request, case_execution_id: int):
    if _me(request) is None:
        return JSONResponse({"error": "未登录"}, status_code=401)
    e = backend.case_execution(case_execution_id)
    if not e:
        return JSONResponse({"error": "execution not found"}, status_code=404)
    return {"case": e["case_name"], "status": e["case_status"],
            "error_details": e["error_details"],
            "stdout_excerpt": e["stdout_excerpt"], "stderr_excerpt": e["stderr_excerpt"]}


@app.get("/api/job-log")
def api_job_log(request: Request, build_id: int,
                case_execution_id: int | None = None):
    """Job 级 Jenkins 控制台日志（console 源快照 + 保留对象正文）。

    case_execution_id 可选：只为抽屉取 evidence_refs 里已存的行段；
    引用的快照与本 build 不一致时不会返回任何行号。
    """
    if _me(request) is None:
        return JSONResponse({"error": "未登录"}, status_code=401)
    p = reads.job_log(backend, build_id, case_execution_id)
    if not p:
        return JSONResponse({"error": "该 build 无 console 快照"}, status_code=404)
    return p


# ---- JSON：人工审查 ----

class ReviewBody(BaseModel):
    case_execution_id: int
    reviewer_note: str | None = None
    reviewed_result: str | None = None   # PASS / FAIL / None(回退)
    blocking_decision: str | None = None
    category_id: int | None = None


def _invalidate_review_day(build_id):
    """审查写入后失效"该批次所在天"的概览缓存（§7.3）；定位不到那天则全失效兜底。"""
    try:
        b = backend.build_by_id(build_id)
        started = (b or {}).get("started_at")
        if started is None:
            raise ValueError("build 无开始时间")
        agg.invalidate_day(started.astimezone(timezone.utc).date())
    except Exception:
        agg.invalidate_all()


def _check_review(request: Request, body):
    me = _me(request)
    if me is None:
        return JSONResponse({"error": "未登录"}, status_code=401), None
    if "review" not in me["perms"]:
        return JSONResponse({"error": "当前账号缺少权限：review"}, status_code=403), None
    if body.reviewed_result not in (None, "PASS", "FAIL"):
        return JSONResponse({"error": "reviewed_result 须为 PASS / FAIL 或 null（回退）"}, 400), None
    if body.blocking_decision not in (None, "Blocking", "Non-blocking", "Needs Review"):
        return JSONResponse({"error": "blocking_decision 取值非法"}, 400), None
    return None, me


@app.post("/api/reviews")
def api_review(request: Request, body: ReviewBody):
    err, me = _check_review(request, body)
    if err:
        return err
    rid = backend.append_review(
        case_execution_id=body.case_execution_id, reviewer_id=me["name"],
        reviewed_result=body.reviewed_result,
        blocking_decision=body.blocking_decision,
        category_id=body.category_id, comment=body.reviewer_note)
    # 失效该执行所在天的缓存（执行 → 所属 build → 开始日期）
    try:
        bid = backend.case_execution_build_id(body.case_execution_id)
    except Exception:
        bid = None
    if bid is not None:
        _invalidate_review_day(bid)
    else:
        agg.invalidate_all()
    return {"ok": True, "review_id": rid}


class CellReviewBody(BaseModel):
    """整格审查：不需要 case_execution_id（服务端展开到该格全部执行）。"""
    build_id: int
    suite: str
    case: str
    asic: str
    reviewer_note: str | None = None
    reviewed_result: str | None = None   # PASS / FAIL / None(回退)
    blocking_decision: str | None = None
    category_id: int | None = None


@app.post("/api/reviews/cell")
def api_review_cell(request: Request, body: CellReviewBody):
    """整格审查（D8 策略：写满该格当前批次的全部执行）。"""
    err, me = _check_review(request, body)
    if err:
        return err
    # 执行挂在下游 build 上：展开 Trigger + 全部下游
    downs = backend.downstream_builds(body.build_id)
    ids = [body.build_id] + [d["build_id"] for d in downs]
    rows = backend.dashboard_rows(build_ids=ids, suite_name=body.suite,
                                  case_name=body.case, asic_name=body.asic)
    if not rows:
        return JSONResponse({"error": "格子无执行记录"}, status_code=404)
    items = [dict(case_execution_id=r["case_execution_id"], reviewer_id=me["name"],
                  reviewed_result=body.reviewed_result,
                  blocking_decision=body.blocking_decision,
                  category_id=body.category_id, comment=body.reviewer_note)
             for r in rows]
    ids = backend.append_reviews(items)
    _invalidate_review_day(body.build_id)
    return {"ok": True, "review_ids": ids, "applied_to": len(ids)}


# ---- JSON：用户管理 ----

@app.get("/api/admin/users")
def admin_users(request: Request):
    me = _me(request)
    if me is None:
        return JSONResponse({"error": "未登录"}, status_code=401)
    if "manage_users" not in me["perms"]:
        return JSONResponse({"error": "当前账号缺少权限：manage_users"}, status_code=403)
    return {"users": auth.list_users(), "groups": auth.list_groups()}


class UserBody(BaseModel):
    username: str
    password: str
    group_id: int


@app.post("/api/admin/users")
def admin_create_user(request: Request, body: UserBody):
    me = _me(request)
    if me is None or "manage_users" not in me["perms"]:
        return JSONResponse({"error": "无权限"}, status_code=403)
    try:
        u = auth.create_user(body.username.strip(), body.password, body.group_id)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True, "user": u}


class UserUpdateBody(BaseModel):
    group_id: int | None = None
    password: str | None = None


class GroupPermsBody(BaseModel):
    perms: list[str] = []


def _admin_me(request):
    """manage_users 校验：返回 (me, 错误响应)。"""
    me = _me(request)
    if me is None:
        return None, JSONResponse({"error": "未登录"}, status_code=401)
    if "manage_users" not in me["perms"]:
        return None, JSONResponse({"error": "当前账号缺少权限：manage_users"},
                                  status_code=403)
    return me, None


@app.get("/admin/users")
def admin_users_page(request: Request):
    """用户管理页面（manage_users）。"""
    me, redir = _need_login(request)
    if redir:
        return redir
    if "manage_users" not in me["perms"]:
        return JSONResponse({"error": "当前账号缺少权限：manage_users"},
                            status_code=403)
    return _tpl(request, "admin.html",
                                      {"me": me, "users": auth.list_users(),
                                       "groups": auth.list_groups(),
                                       "perms": auth.PERMS})


@app.put("/api/admin/users/{uid}")
def admin_update_user(request: Request, uid: int, body: UserUpdateBody):
    me, err = _admin_me(request)
    if err:
        return err
    try:
        auth.update_user(uid, group_id=body.group_id, password=body.password,
                         acting_id=me["id"],
                         keep_token=request.cookies.get(auth.COOKIE))
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True}


@app.delete("/api/admin/users/{uid}")
def admin_delete_user(request: Request, uid: int):
    me, err = _admin_me(request)
    if err:
        return err
    try:
        auth.delete_user(uid, me["id"])
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True}


@app.put("/api/admin/groups/{gid}/perms")
def admin_set_group_perms(request: Request, gid: int, body: GroupPermsBody):
    me, err = _admin_me(request)
    if err:
        return err
    try:
        auth.set_group_perms(gid, body.perms, acting_id=me["id"])
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return {"ok": True}
