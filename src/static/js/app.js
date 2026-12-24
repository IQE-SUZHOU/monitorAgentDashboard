// 少量交互（D13）：登录/退出、全局搜索、日志摘录、人工审查（矩阵快捷 + 详情页表单）

// ---- i18n：客户端 UI 文本（window.__LANG__ 由 base.html 注入；只译显示文本，
//      写入数据库的内容（如审查备注）保持中文源语言） ----
const JS_DICT = {
  "登录失败": "login failed",
  "审查失败": "review failed",
  "提交失败": "submit failed",
  "已提交，刷新中…": "submitted, refreshing…",
  "（无日志内容）": "(no log content)",
  "用例": "case",
  "构建": "build",
  "无匹配": "no matches",
  "已创建，刷新中…": "created, refreshing…",
  "创建失败": "create failed",
  "已更新用户组，刷新中…": "group updated, refreshing…",
  "更新失败": "update failed",
  "请输入新密码": "enter a new password",
  "密码已修改，刷新中…": "password changed, refreshing…",
  "修改失败": "change failed",
  "删除该用户？其登录会话会一并清除。": "Delete this user? Their sessions will be removed.",
  "已删除，刷新中…": "deleted, refreshing…",
  "删除失败": "delete failed",
  "权限已保存": "permissions saved",
  "保存失败": "save failed",
  "两次输入的新密码不一致": "new passwords do not match",
  "密码已修改": "password changed",
};
function jt(s) {
  const lang = window.__LANG__ || "zh";
  return (lang === "en" && JS_DICT[s]) ? JS_DICT[s] : s;
}

// ---- 登录 / 退出 ----
document.getElementById("login-form")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const res = await fetch("/api/login", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: f.username.value, password: f.password.value })
  });
  const data = await res.json();
  if (data.ok) location.href = "/";
  else document.getElementById("login-error").textContent = data.error || jt("登录失败");
});
document.getElementById("logout-btn")?.addEventListener("click", async () => {
  await fetch("/api/logout", { method: "POST" });
  location.href = "/login";
});
// 语言切换：写 cookie ma_lang 后整页刷新（服务端按 cookie 渲染）
document.getElementById("lang-toggle")?.addEventListener("click", async () => {
  const next = (window.__LANG__ === "en") ? "zh" : "en";
  await fetch("/api/lang", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ lang: next })
  });
  location.reload();
});

// 用户菜单：顶栏芯片点开下拉（用户管理 / 退出登录）；点外部或 Esc 关闭
const userBox = document.getElementById("user-box");
document.getElementById("user-chip")?.addEventListener("click", (ev) => {
  ev.stopPropagation();
  userBox?.classList.toggle("open");
});
document.addEventListener("click", (ev) => {
  if (userBox?.classList.contains("open") && !userBox.contains(ev.target)) {
    userBox.classList.remove("open");
  }
});

// ---- 全局搜索（180ms 防抖 + 请求序号防竞态） ----
const searchInput = document.getElementById("global-search");
const searchBox = document.getElementById("search-results");
let searchSeq = 0, searchTimer = null;
searchInput?.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const q = searchInput.value.trim();
    if (!q) { searchBox.classList.add("hidden"); return; }
    const seq = ++searchSeq;
    const res = await fetch("/api/search?q=" + encodeURIComponent(q));
    if (!res.ok) return;
    const data = await res.json();
    if (seq !== searchSeq) return;
    let html = "";
    for (const c of data.cases) {
      html += `<a href="/run/${c.build_id}/case/${encodeURIComponent(c.suite)}/${encodeURIComponent(c.case)}/${encodeURIComponent(c.asic)}">${jt("用例")} ${c.suite}/${c.case} · ${c.asic} · ${c.status}</a>`;
    }
    for (const b of data.builds) {
      html += `<a href="/run/${b.build_id}">${jt("构建")} ${b.job} #${b.build_number}${b.branch ? " · " + b.branch : ""}</a>`;
    }
    searchBox.innerHTML = html || `<a class="dim">${jt("无匹配")}</a>`;
    searchBox.classList.remove("hidden");
  }, 180);
});
document.addEventListener("click", (ev) => {
  if (!searchBox?.contains(ev.target) && ev.target !== searchInput) searchBox?.classList.add("hidden");
});

// ---- 矩阵格快捷审查（整格：放行/确认/回退，D8 策略=写满该格全部执行） ----
document.querySelectorAll(".cell-actions .rv").forEach((btn) => {
  btn.addEventListener("click", async (ev) => {
    ev.preventDefault();
    const cell = btn.closest(".cell");
    const v = btn.dataset.v;
    const body = {
      build_id: parseInt(cell.dataset.build, 10),
      suite: cell.dataset.suite, case: cell.dataset.case, asic: cell.dataset.asic,
      reviewed_result: v === "null" ? null : v,
      // 备注写入数据库：保持中文源语言，不随界面语言翻译
      reviewer_note: v === "null" ? "回退到机器原始结果" : "矩阵快捷审查"
    };
    const res = await fetch("/api/reviews/cell", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    });
    const data = await res.json();
    if (data.ok) location.reload();
    else alert(data.error || jt("审查失败"));
  });
});

// ---- 失败详情：日志摘录 ----
document.getElementById("log-btn")?.addEventListener("click", async (ev) => {
  const cid = ev.target.dataset.case;
  const res = await fetch("/api/log?case_execution_id=" + cid);
  const data = await res.json();
  const view = document.getElementById("log-view");
  view.classList.remove("hidden");
  view.textContent = [data.error_details, data.stdout_excerpt, data.stderr_excerpt]
    .filter(Boolean).join("\n----\n") || jt("（无日志内容）");
});

// ---- 失败详情：审查表单（执行级） ----
document.getElementById("review-form")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const v = f.querySelector('input[name=result]:checked').value;
  const body = {
    case_execution_id: parseInt(document.getElementById("rv-case").value, 10),
    reviewed_result: v === "null" ? null : v,
      // 备注写入数据库：保持中文源语言，不随界面语言翻译
    reviewer_note: document.getElementById("rv-note").value || null
  };
  const res = await fetch("/api/reviews", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  });
  const data = await res.json();
  const msg = document.getElementById("rv-msg");
  if (data.ok) { msg.textContent = jt("已提交，刷新中…"); setTimeout(() => location.reload(), 400); }
  else msg.textContent = data.error || jt("提交失败");
});

// ---- 修改本人密码（/account/password，所有登录用户） ----
document.getElementById("pw-form")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const msg = document.getElementById("pw-msg");
  if (f.new_password.value !== f.confirm_password.value) {
    msg.className = "error";
    msg.textContent = jt("两次输入的新密码不一致");
    return;
  }
  const res = await fetch("/api/me/password", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ old_password: f.old_password.value,
                           new_password: f.new_password.value })
  });
  const data = await res.json();
  if (data.ok) {
    f.reset();
    msg.className = "tx-ok";
    msg.textContent = jt("密码已修改");
  } else {
    msg.className = "error";
    msg.textContent = data.error || jt("修改失败");
  }
});

// ---- 用户管理（/admin/users，manage_users） ----
const adminMsg = document.getElementById("admin-msg");
function adminSay(text) { if (adminMsg) adminMsg.textContent = text; }

document.getElementById("user-create")?.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = ev.target;
  const res = await fetch("/api/admin/users", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: f.username.value, password: f.password.value,
                           group_id: Number(f.group_id.value) })
  });
  const data = await res.json();
  if (data.ok) { adminSay(jt("已创建，刷新中…")); setTimeout(() => location.reload(), 400); }
  else adminSay(data.error || jt("创建失败"));
});

document.querySelectorAll("tr[data-uid]").forEach((tr) => {
  const uid = tr.dataset.uid;
  tr.querySelector(".u-save")?.addEventListener("click", async () => {
    const res = await fetch("/api/admin/users/" + uid, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group_id: Number(tr.querySelector(".u-group").value) })
    });
    const data = await res.json();
    if (data.ok) { adminSay(jt("已更新用户组，刷新中…")); setTimeout(() => location.reload(), 400); }
    else adminSay(data.error || jt("更新失败"));
  });
  tr.querySelector(".u-pw-save")?.addEventListener("click", async () => {
    const pw = tr.querySelector(".u-pw").value;
    if (!pw) { adminSay(jt("请输入新密码")); return; }
    const res = await fetch("/api/admin/users/" + uid, {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: pw })
    });
    const data = await res.json();
    if (data.ok) { adminSay(jt("密码已修改，刷新中…")); setTimeout(() => location.reload(), 400); }
    else adminSay(data.error || jt("修改失败"));
  });
  tr.querySelector(".u-del")?.addEventListener("click", async () => {
    if (!confirm(jt("删除该用户？其登录会话会一并清除。"))) return;
    const res = await fetch("/api/admin/users/" + uid, { method: "DELETE" });
    const data = await res.json();
    if (data.ok) { adminSay(jt("已删除，刷新中…")); setTimeout(() => location.reload(), 400); }
    else adminSay(data.error || jt("删除失败"));
  });
});

document.querySelectorAll("tr[data-gid]").forEach((tr) => {
  tr.querySelector(".g-save")?.addEventListener("click", async () => {
    const perms = Array.from(tr.querySelectorAll(".g-perm:checked")).map(c => c.value);
    const res = await fetch("/api/admin/groups/" + tr.dataset.gid + "/perms", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ perms })
    });
    const data = await res.json();
    if (data.ok) adminSay(jt("权限已保存"));
    else adminSay(data.error || jt("保存失败"));
  });
});

// ---- P6 概览页：分支卡展开/收起、热图维度切换、热图抽屉 ----
const DRAWER_DICT = {
  "失败清单": "failed configs",
  "阻塞": "Blocking",
  "人工不通过": "manual fail",
  "批次": "batch",
  "失败详情 →": "failure details →",
  "当日该平台无失败配置。": "No failed configs for this platform on this day.",
  "加载中…": "loading…",
  "加载失败": "load failed",
};
function jtd(s) {
  const lang = window.__LANG__ || "zh";
  return (lang === "en" && DRAWER_DICT[s]) ? DRAWER_DICT[s] : s;
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// 展开/收起分支卡
document.addEventListener("click", (ev) => {
  const btn = ev.target.closest('[data-action="ov-toggle"]');
  if (!btn) return;
  const card = btn.closest(".branch-card");
  card.classList.toggle("collapsed");
  btn.querySelector(".caret")?.classList.toggle("open");
});

// 热图维度切换（ASIC/OS，作用域=所在分支卡）
document.addEventListener("click", (ev) => {
  const btn = ev.target.closest('[data-action="heat-dim"]');
  if (!btn) return;
  const wrap = btn.closest(".heat-wrap");
  const dim = btn.dataset.dim;
  wrap.querySelectorAll('[data-action="heat-dim"]').forEach((b) =>
    b.classList.toggle("on", b === btn));
  wrap.querySelectorAll(".heat-dim-ASIC, .heat-dim-OS").forEach((el) =>
    el.classList.toggle("hidden", !el.classList.contains("heat-dim-" + dim)));
});

// 热图格子 → 抽屉（当日该平台失败清单）
function closeDrawer() {
  document.getElementById("drawer-root").innerHTML = "";
}
document.addEventListener("click", async (ev) => {
  if (ev.target.closest(".drawer") || ev.target.closest(".drawer-backdrop")) return;
  const cell = ev.target.closest('[data-action="heat-cell"]');
  if (!cell) return;
  const { branch, dim, row, day } = cell.dataset;
  const root = document.getElementById("drawer-root");
  if (!root) return;
  root.innerHTML = `<div class="drawer-backdrop"></div>
    <aside class="drawer">
      <div class="drawer-head">
        <div><h3>${esc(branch)} · ${esc(dim)} ${esc(row)}</h3>
          <p class="sub">${esc(day)} · ${jtd("失败清单")}</p></div>
        <button class="icon-btn" type="button" title="close">✕</button>
      </div>
      <div class="drawer-body"><p class="tx-mut">${jtd("加载中…")}</p></div>
    </aside>`;
  root.querySelector(".icon-btn").addEventListener("click", closeDrawer);
  root.querySelector(".drawer-backdrop").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", function onEsc(e) {
    if (e.key === "Escape") { closeDrawer(); document.removeEventListener("keydown", onEsc); }
  });
  const qs = new URLSearchParams({ branch, dim, row, day });
  let items = [];
  try {
    const res = await fetch("/api/heat-fails?" + qs);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "");
    items = data.fails || [];
  } catch (e) {
    root.querySelector(".drawer-body").innerHTML =
      `<p class="tx-err">${esc(jtd("加载失败"))}${e.message ? ": " + esc(e.message) : ""}</p>`;
    return;
  }
  if (!items.length) {
    root.querySelector(".drawer-body").innerHTML = `<p class="tx-mut">${jtd("当日该平台无失败配置。")}</p>`;
    return;
  }
  let html = "";
  for (const it of items) {
    let badge;
    if (it.badge === "blocking") badge = `<span class="badge b-bad sm">${jtd("阻塞")}</span>`;
    else if (it.badge === "human_fail")
      badge = `<span class="badge b-mid sm">${jtd("人工不通过")}${it.reviewer ? " · " + esc(it.reviewer) : ""}</span>`;
    else badge = `<span class="badge b-bad sm">Failed</span>`;
    const meta = [`${esc(it.asic)} · ${esc(it.os)}`,
      `${jtd("批次")} <a class="run-link" href="/run/${it.build_id}">#${esc(it.build_number)}</a>`]
      .join(" · ");
    const raw = it.raw ? `<div class="fail-item-meta tx-mut">${esc(String(it.raw).slice(0, 160))}${String(it.raw).length > 160 ? "…" : ""}</div>` : "";
    html += `<div class="fail-item">
      <div class="fail-item-top"><span class="mono">${esc(it.suite)}/${esc(it.case)}</span>${badge}</div>
      <div class="fail-item-meta">${meta}</div>${raw}
      <a class="btn sm" href="/run/${it.build_id}/case/${encodeURIComponent(it.suite)}/${encodeURIComponent(it.case)}/${encodeURIComponent(it.asic)}">${jtd("失败详情 →")}</a>
    </div>`;
  }
  root.querySelector(".drawer-body").innerHTML = html;
});

// ---- Job 级 Jenkins 日志抽屉（console 源快照 + 保留对象正文，带行号） ----
Object.assign(DRAWER_DICT, {
  "Jenkins 日志": "Jenkins log",
  "正在读取…": "loading…",
  "读取失败": "load failed",
  "日志不可用": "log not available",
  "已截断": "truncated",
  "无日志内容": "(no log content)",
  "可用性": "availability",
  "未归档": "not archived",
  "本用例行段": "this case at lines",
  "行段在显示范围外": "case lines outside the shown range",
});
document.addEventListener("click", async (ev) => {
  const btn = ev.target.closest('[data-action="open-job-log"]');
  if (!btn) return;
  const root = document.getElementById("drawer-root");
  if (!root) return;
  root.innerHTML = `<div class="drawer-backdrop"></div>
    <aside class="drawer wide">
      <div class="drawer-head">
        <div><h3>${jtd("Jenkins 日志")}</h3>
          <p class="sub">${jtd("正在读取…")}</p></div>
        <button class="icon-btn" type="button" title="close">✕</button>
      </div>
      <div class="drawer-body"><p class="tx-mut">${jtd("正在读取…")}</p></div>
    </aside>`;
  root.querySelector(".icon-btn").addEventListener("click", closeDrawer);
  root.querySelector(".drawer-backdrop").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", function onEsc(e) {
    if (e.key === "Escape") { closeDrawer(); document.removeEventListener("keydown", onEsc); }
  });
  try {
    let url = "/api/job-log?build_id=" + encodeURIComponent(btn.dataset.build);
    if (btn.dataset.caseExec) url += "&case_execution_id=" + encodeURIComponent(btn.dataset.caseExec);
    const res = await fetch(url);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
    const body = root.querySelector(".drawer-body");
    const f = data.focus || null;
    body.className = "drawer-body log-body mono";
    body.innerHTML = (data.lines || []).length
      ? data.lines.map((l) => `<div class="log-line ${esc(l.level)}` +
          `${f && l.n >= f.line_start && l.n <= f.line_end ? " focus" : ""}">` +
          `<span class="ln">${l.n}</span>${esc(l.text)}</div>`).join("")
      : `<p class="tx-mut">${jtd("无日志内容")}</p>`;
    root.querySelector(".drawer-head h3").textContent = data.title || jtd("Jenkins 日志");
    const sub = (data.sub || "") + (data.truncated ? " · " + jtd("已截断") : "");
    root.querySelector(".drawer-head .sub").textContent = f
      ? `${sub} · ${jtd("本用例行段")} L${f.line_start}–L${f.line_end}`
      : sub;
    if (f) {
      const hit = body.querySelector(".log-line.focus");
      // 定位失败（如无 scrollIntoView）不该把已读到的日志弄没：只降级为不滚动
      if (hit) {
        try { hit.scrollIntoView({ block: "center" }); } catch (err) { /* 忽略 */ }
      } else root.querySelector(".drawer-head .sub").textContent +=
        " · " + jtd("行段在显示范围外");
    }
  } catch (e) {
    root.querySelector(".drawer-body").innerHTML =
      `<p class="tx-err">${jtd("读取失败")}${e.message ? ": " + esc(e.message) : ""}</p>`;
  }
});

// ---- 批次页：下游 Job 展开/收起（>12 个默认折叠） ----
JS_DICT["展开全部"] = "expand all";
JS_DICT["收起"] = "collapse";
document.addEventListener("click", (ev) => {
  const btn = ev.target.closest('[data-action="fanout-toggle"]');
  if (!btn) return;
  const extra = btn.closest(".fanout-main")?.querySelector(".fanout-extra");
  if (!extra) return;
  const nowHidden = extra.classList.toggle("hidden");
  const total = extra.querySelectorAll(".job-card").length +
    btn.closest(".fanout-main").querySelectorAll(".fanout-jobs:first-of-type .job-card").length;
  btn.textContent = (nowHidden ? jt("展开全部") + " " + total : jt("收起"));
});

// ---- 矩阵页：搜索过滤 + 套件展开/收起 + 展开/收起全部 ----
function mxToggleSuite(sr, open) {
  sr.querySelector(".caret")?.classList.toggle("open", open);
  let el = sr.nextElementSibling;
  while (el && !el.classList.contains("suite-row")) {
    el.classList.toggle("hidden", !open);
    el = el.nextElementSibling;
  }
}
const mxSearch = document.getElementById("mx-search");
mxSearch?.addEventListener("input", () => {
  const q = mxSearch.value.trim().toLowerCase();
  document.querySelectorAll("#mx-table .case-row").forEach((tr) => {
    tr.classList.toggle("hidden", !!q && !tr.dataset.search.includes(q));
  });
  document.querySelectorAll("#mx-table .suite-row").forEach((sr) => {
    let el = sr.nextElementSibling, any = false;
    while (el && !el.classList.contains("suite-row")) {
      if (!el.classList.contains("hidden")) any = true;
      el = el.nextElementSibling;
    }
    sr.classList.toggle("hidden", !!q && !any);
  });
});
document.addEventListener("click", (ev) => {
  const sr = ev.target.closest('[data-action="mx-suite"]');
  if (sr) {
    mxToggleSuite(sr, !sr.querySelector(".caret").classList.contains("open"));
    return;
  }
  if (ev.target.closest('[data-action="mx-expand"]')) {
    document.querySelectorAll("#mx-table .suite-row").forEach((s) => mxToggleSuite(s, true));
    return;
  }
  if (ev.target.closest('[data-action="mx-collapse"]')) {
    document.querySelectorAll("#mx-table .suite-row").forEach((s) => mxToggleSuite(s, false));
  }
});

// 矩阵页：只看失败开关（开关在工具条上，用 form 属性挂回筛选表单）
const mxFail = document.getElementById("mx-failed");
mxFail?.addEventListener("change", () => {
  document.getElementById("mx-fail-hidden").value = mxFail.checked ? "1" : "0";
  (mxFail.form || mxFail.closest("form")).submit();
});

// ---- 矩阵格子弹窗：本次执行 / 用例历史（对齐预览版 overlays.js modal） ----
Object.assign(DRAWER_DICT, {
  "本次执行": "this execution",
  "用例历史": "case history",
  "关闭": "close",
  "查看原始报错": "view raw error",
  "完整解释": "full explanation",
  "人工审查 · 确认通过": "review · confirm pass",
  "确认失败": "confirm fail",
  "回退到机器结果": "revert to machine",
  "AI 分析": "AI analysis",
  "该配置没有执行记录。": "No executions for this config.",
  "同平台共": "same platform has",
  "个环境": "environments",
  "同配置重跑": "same config rerun",
  "次": "times",
  "开始": "started",
  "机器结果": "machine",
  "生效结果": "effective",
  "审查人": "reviewer",
  "在 case 页查看完整历史 →": "view full history in case page →",
  "审查已提交，刷新中…": "review submitted, refreshing…",
});
let cellModal = null;  // {d, tab, envKey, execId}

function closeModal() {
  document.getElementById("modal-root").innerHTML = "";
  cellModal = null;
}
function jsBadge(st) {
  const u = String(st || "").toUpperCase();
  if (u === "SUCCESS" || u === "PASS" || u === "PASSED") return '<span class="badge b-ok">' + esc(u) + "</span>";
  if (u === "FAIL" || u === "FAILED" || u === "FAILURE") return '<span class="badge b-bad">' + esc(u) + "</span>";
  if (u === "RUNNING") return '<span class="badge b-run"><span class="spin"></span>RUNNING</span>';
  return '<span class="badge b-mut">' + esc(st || "—") + "</span>";
}
function jsDur(sec) {
  if (sec == null) return jt("运行中");
  const m = Math.floor(sec / 60), s = Math.round(sec % 60);
  return m ? m + " " + jt("分") + " " + s + " " + jt("秒") : s + " " + jt("秒");
}

async function openCellModal(bid, suite, c, asic, envKey, execId) {
  const qs = new URLSearchParams({ build_id: bid, suite, case: c, asic });
  const res = await fetch("/api/cell-modal?" + qs);
  const data = await res.json();
  if (!res.ok) { alert(data.error || jt("加载失败")); return; }
  cellModal = Object.assign(cellModal || {}, { d: data, envKey: envKey || null,
                                               execId: execId || null });
  renderCellModal();
}

function renderCellModal() {
  const m = cellModal, d = m.d, root = document.getElementById("modal-root");
  if (!m.tab) m.tab = "exec";
  const execs = d.execs;
  let body = "";
  if (m.tab === "hist") {
    body = '<table class="trig-table"><thead><tr><th>' + jt("触发时间") + "</th><th>Job</th><th>OS</th>" +
      "<th>" + jt("机器结果") + "</th><th>" + jt("生效结果") + "</th><th>" + jt("审查人") + "</th></tr></thead><tbody>" +
      execs.map((e) => "<tr><td>" + esc(e.started_at || "") + "</td><td class=\"mono\">" +
        esc(e.job) + " #" + esc(e.build_number) + "</td><td>" + esc(e.os || "") + "</td><td>" +
        jsBadge(e.result) + "</td><td>" + jsBadge(e.effective) + "</td><td>" +
        esc(e.reviewer || "") + "</td></tr>").join("") +
      "</tbody></table><div class=\"modal-actions\"><a class=\"btn sm\" href=\"/run/" + d.build_id +
      "/case/" + encodeURIComponent(d.suite) + "/" + encodeURIComponent(d.case) + "/" +
      encodeURIComponent(d.asic) + "\">" + jtd("在 case 页查看完整历史 →") + "</a></div>";
  } else {
    // 按 job|os 分组环境；选中 exec：execId > envKey 组最新 > 全局最新
    const envs = [];
    execs.forEach((e) => {
      const k = e.job + "|" + e.os;
      let g = envs.find((x) => x.key === k);
      if (!g) { g = { key: k, job: e.job, os: e.os, execs: [] }; envs.push(g); }
      g.execs.push(e);
    });
    let cur = m.execId ? execs.find((e) => e.case_execution_id === m.execId) : null;
    if (!cur && m.envKey) {
      const g = envs.find((x) => x.key === m.envKey);
      if (g) cur = g.execs[g.execs.length - 1];
    }
    if (!cur) cur = execs[execs.length - 1];
    let html = "";
    if (envs.length > 1) {
      html += '<div class="rerun-row"><span class="sub">' + jtd("同平台共") + " " + envs.length + " " +
        jtd("个环境") + "：</span>" + envs.map((x) => {
          const last = x.execs[x.execs.length - 1];
          const nf = x.execs.filter((e) => String(e.result).toUpperCase() === "FAILED").length;
          const on = cur.job === x.job && cur.os === x.os;
          return '<button class="chip filter-chip' + (on ? " on" : "") + '" data-action="env-pick" data-env="' +
            esc(x.key) + '">' + esc(x.job) + " · " + esc(x.os) + " · " + esc(last.result) +
            (nf ? " · " + nf + " " + jt("失败") : "") + "</button>";
        }).join("") + "</div>";
    }
    const cfg = execs.filter((e) => e.job === cur.job && e.os === cur.os);
    if (cfg.length > 1) {
      html += '<div class="rerun-row"><span class="sub">' + jtd("同配置重跑") + " " + cfg.length + " " +
        jtd("次") + "：</span>" + cfg.map((e) => {
          const on = e.case_execution_id === cur.case_execution_id;
          return '<button class="chip filter-chip' + (on ? " on" : "") + '" data-action="exec-pick" data-exec="' +
            e.case_execution_id + '">第 ' + (cfg.indexOf(e) + 1) + " " + jt("次") + " · " +
            esc((e.started_at || "").slice(5, 16)) + " · " + esc(e.result) +
            (e === cfg[cfg.length - 1] ? "（" + jt("最新") + "）" : "") + "</button>";
        }).join("") + "</div>";
    }
    html += '<div class="exec-card"><div class="kv-grid">' +
      "<div><label>ASIC</label><span>" + esc(d.asic) + "</span></div>" +
      "<div><label>SKU</label><span>" + esc(cur.sku || "—") + "</span></div>" +
      "<div><label>OS</label><span>" + esc(cur.os || "—") + "</span></div>" +
      "<div><label>Device</label><span>" + esc(cur.device || "—") + "</span></div>" +
      "<div><label>Build</label><span class=\"mono\">" + esc(cur.job) + " #" + esc(cur.build_number) + "</span></div>" +
      "<div><label>" + jt("机器结果") + "</label><span>" + esc(cur.result) + "</span></div>" +
      "<div><label>" + jt("生效结果") + "</label><span>" + esc(cur.effective) + "</span></div>" +
      "<div><label>" + jt("耗时") + "</label><span>" + jsDur(cur.duration_sec) + "</span></div>" +
      "</div>";
    html += '<div class="badge-row">' + jsBadge(cur.result) +
      (cur.blocking === "Blocking" && String(cur.result).toUpperCase() === "FAILED"
        ? '<span class="badge b-bad">Blocking</span>' : "") +
      (cur.reviewed ? '<span class="badge b-info">' + (String(cur.reviewed).toUpperCase() === "PASS"
        ? jt("审查通过") : jt("审查不通过")) + (cur.reviewer ? " · " + esc(cur.reviewer) : "") + "</span>" : "") +
      '<span class="sub">' + esc((cur.started_at || "").slice(0, 16)) + " " + jt("开始") +
      " · " + jt("耗时") + " " + jsDur(cur.duration_sec) + "</span></div>";
    if (String(cur.result).toUpperCase() === "FAILED" && cur.error) {
      html += '<div class="issue-raw mono">' + esc(cur.error) + "</div>";
    }
    if (d.analysis) {
      html += '<div class="issue-basis"><b>' + jtd("AI 分析") + "：</b>" + esc(d.analysis.summary || "") +
        (d.analysis.stage ? " · " + jt("阶段：") + esc(d.analysis.stage) : "") + "</div>";
    }
    html += "</div>";
    // 证据标签：由真实源快照 / 分析引用驱动（没有快照就不显示，不硬编码文件名）
    if (d.evidence && d.evidence.length) {
      html += '<div class="evi-row">' + d.evidence.map((t) =>
        '<span class="tag' + (t.availability !== "available" ? " tag-mut" : "") +
        '" title="' + jtd("可用性") + "：" + esc(t.availability) + " · " + esc(t.path) +
        '">' + esc(t.label || t.path) +
        (t.availability !== "available" ? " · " + jtd("未归档") : "") + "</span>").join("") +
        "</div>";
    }
    // 操作：人工审查（有权限时）+ 完整解释
    const canRv = (window.__PERMS__ || []).includes("review");
    html += '<div class="modal-actions">';
    if (canRv) {
      html += '<button class="btn" data-action="rv-exec" data-exec="' + cur.case_execution_id +
        '" data-verdict="PASS">' + jtd("人工审查 · 确认通过") + "</button>" +
        '<button class="btn ghost" data-action="rv-exec" data-exec="' + cur.case_execution_id +
        '" data-verdict="FAIL">' + jtd("确认失败") + "</button>" +
        (cur.reviewed ? '<button class="btn ghost" data-action="rv-exec" data-exec="' +
          cur.case_execution_id + '" data-verdict="null">' + jtd("回退到机器结果") + "</button>" : "");
    }
    html += '<a class="btn ghost" href="/run/' + d.build_id + "/case/" + encodeURIComponent(d.suite) +
      "/" + encodeURIComponent(d.case) + "/" + encodeURIComponent(d.asic) + '">' +
      jtd("完整解释") + " →</a></div>";
    body = html;
  }
  root.innerHTML =
    '<div class="modal-backdrop" data-action="modal-close"></div>' +
    '<div class="modal" role="dialog" aria-modal="true">' +
    '<div class="modal-head"><div><h2>' + esc(d.case) + "</h2>" +
    '<p class="sub">' + esc(d.suite) + " · " + esc(d.asic) + " · " + jt("批次") + " #" + d.build_id +
    "</p></div><button class=\"icon-btn\" data-action=\"modal-close\" title=\"" + jtd("关闭") + "\">✕</button></div>" +
    '<div class="modal-tabs"><button class="tab' + (m.tab === "exec" ? " on" : "") +
    '" data-action="modal-tab" data-tab="exec">' + jtd("本次执行") + "</button>" +
    '<button class="tab' + (m.tab === "hist" ? " on" : "") +
    '" data-action="modal-tab" data-tab="hist">' + jtd("用例历史") + "</button></div>" +
    '<div class="modal-body">' + body + "</div></div>";
}

document.addEventListener("click", async (ev) => {
  if (ev.target.closest(".modal-backdrop") || ev.target.closest('[data-action="modal-close"]')) {
    closeModal();
    return;
  }
  const tabBtn = ev.target.closest('[data-action="modal-tab"]');
  if (tabBtn) { cellModal.tab = tabBtn.dataset.tab; renderCellModal(); return; }
  const envBtn = ev.target.closest('[data-action="env-pick"]');
  if (envBtn) { cellModal.envKey = envBtn.dataset.env; cellModal.execId = null; renderCellModal(); return; }
  const exBtn = ev.target.closest('[data-action="exec-pick"]');
  if (exBtn) { cellModal.execId = parseInt(exBtn.dataset.exec, 10); renderCellModal(); return; }
  const rvBtn = ev.target.closest('[data-action="rv-exec"]');
  if (rvBtn) {
    const v = rvBtn.dataset.verdict;
    const res = await fetch("/api/reviews", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ case_execution_id: parseInt(rvBtn.dataset.exec, 10),
                             reviewed_result: v === "null" ? null : v,
                             reviewer_note: "矩阵格子弹窗审查" }),
    });
    const data = await res.json();
    if (data.ok) { closeModal(); alert(jtd("审查已提交，刷新中…")); location.reload(); }
    else alert(data.error || jt("审查失败"));
    return;
  }
  const cellBtn = ev.target.closest('[data-action="cell-open"]');
  if (cellBtn) {
    const bid = location.pathname.split("/")[2];
    await openCellModal(bid, cellBtn.dataset.suite, cellBtn.dataset.case,
                        cellBtn.dataset.asic);
  }
});
Object.assign(DRAWER_DICT, {
  "运行中": "running", "失败": "failed", "最新": "latest", "批次": "batch",
  "触发时间": "triggered at", "耗时": "duration", "阶段：": "stage: ",
  "审查通过": "review pass", "审查不通过": "review fail",
});
