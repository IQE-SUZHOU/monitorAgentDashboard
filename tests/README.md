# tests

本目录预留给后续单元测试。当前回归由 `scripts/` 下两个脚本承担：

| 脚本 | 层次 | 覆盖 | 前置 |
| --- | --- | --- | --- |
| `scripts/check_storage.py` | 访问层（StorageAPI 口径） | 17 项：灌临时数据 → 逐方法验证 → 视图生效结果（审查 PASS → 生效 PASS；回退 → 恢复机器结果）→ 搜索 → 清理 | 数据库已起（`deploy/start-db.sh`） |
| `scripts/smoke_routes.py` | HTTP（页面 + JSON 接口） | 未登录跳转与 401；全部页面路由 200/404；JSON 接口取值与 400；中英渲染；前端 id/class 契约；审查闭环（放行 → 生效 PASS → 回退 → 恢复，append-only 留痕）；写库记录收尾清理 | 数据库已起 + 演示数据 + 服务已起（默认 `127.0.0.1:8767`） |

```bash
.venv/bin/python scripts/check_storage.py
.venv/bin/python scripts/smoke_routes.py            # 可加 --base http://127.0.0.1:8767
```

两者都自带临时数据清理：`check_storage.py` 用 `__smoke__` 标记数据并删除；
`smoke_routes.py` 按接口返回的 `review_id` 删除自己写入的审查记录。

**改动后必跑**：任何访问层口径、聚合口径、模板结构或 JS 契约的改动，都要两个脚本都过；
`smoke_routes.py` 的契约清单对应 `src/static/js/app.js` 依赖的 id/class，
模板里改名等于破坏前端。

尚未自动化、目前靠手工的部分：与预览版的视觉对照（headless Chrome 双出图 + 取像素）、
以及 `app.js` 行为的 jsdom 复测（格子弹窗开关、`review-form` 提交 payload、
`log-btn` 存在）。后续把单元测试写进本目录时，优先补这两块的自动化。
