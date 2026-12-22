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
