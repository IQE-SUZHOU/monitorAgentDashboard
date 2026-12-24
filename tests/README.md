# tests

本目录预留给后续单元测试。当前回归由 `scripts/` 下两个脚本承担：

| 脚本 | 层次 | 覆盖 | 前置 |
| --- | --- | --- | --- |
| `scripts/check_storage.py` | 访问层（StorageAPI 口径） | 18 项：灌临时数据 → 逐方法验证 → 视图生效结果（审查 PASS → 生效 PASS；回退 → 恢复机器结果）→ 搜索 → 源快照按 kind 取回（含 console 快照的 blob_uri/保留字节数，且不伪造 HTTP 200）→ 清理 | 数据库已起（`deploy/start-db.sh`） |
| `scripts/smoke_routes.py` | HTTP（页面 + JSON 接口，129 项） | 未登录跳转与 401；全部页面路由 200/404；JSON 接口取值与 400；Job 级日志接口（带行号正文、不存在的 build 404、带 `case_execution_id` 时返回取自 `evidence_refs` 的定位行段）；中英渲染；前端 id/class 契约（含修改密码表单、证据行、Job 日志按钮、用例页执行记录/完整日志入口）与布局契约（矩阵"只看失败"开关位于工具条、`.switch` 药丸样式规则存在）；审查闭环（放行 → 生效 PASS → 回退 → 恢复，append-only 留痕）；用户管理与密码闭环（非法用户名被拒、新建任意用户组账号、非管理员菜单无用户管理入口且接口 403、本人改密吊销其他会话、管理员重置密码、组调整、自锁保护、删号）；写库记录收尾清理 | 数据库已起 + 演示数据 + 服务已起（默认 `127.0.0.1:8767`，默认账号 `amd / admin123`） |

```bash
.venv/bin/python scripts/check_storage.py
.venv/bin/python scripts/smoke_routes.py            # 可加 --base http://127.0.0.1:8767
```

两者都自带临时数据清理：`check_storage.py` 用 `__smoke__` 标记数据并删除；
`smoke_routes.py` 按接口返回的 `review_id` 删除自己写入的审查记录，
并删除自建的临时用户（`smokevisitor` / `smokeadmin`）。

**改动后必跑**：任何访问层口径、聚合口径、模板结构或 JS 契约的改动，都要两个脚本都过；
`smoke_routes.py` 的契约清单对应 `src/static/js/app.js` 依赖的 id/class，
模板里改名等于破坏前端。

尚未自动化、目前靠手工的部分：与预览版的视觉对照（headless Chrome 双出图 + 取像素）、
以及 `app.js` 行为的 jsdom 复测（Job 日志抽屉带行号渲染与用例行段高亮、格子弹窗开关与证据标签、
`review-form` 提交 payload、`log-btn` 存在）。jsdom 复测要注意四点：jsdom 不给
`window.fetch`（要注入 Node fetch 并手动带会话 cookie），要先把 cookie 塞进
jsdom 的 CookieJar（只设请求头的话，页面内 fetch 会掉登录态），`<script src=…>` 外链脚本
默认不加载（要把 `app.js` 内联进 HTML，且用 `re.sub(..., lambda m: …)` 代替字符串替换，
否则 `re.sub` 会把 JS 里的 `\n` 当转义吃掉 → `SyntaxError`），并且 jsdom **没有**
`Element.prototype.scrollIntoView`（`app.js` 里这类定位调用必须 try/catch，否则整个抽屉会被
catch 分支换成"读取失败"）。预览版是 hash 路由的单页应用，截图直接给它
`--virtual-time-budget=6000` 加 `#/run/<id>/matrix` 这类地址即可。
后续把单元测试写进本目录时，优先把这两块自动化。
