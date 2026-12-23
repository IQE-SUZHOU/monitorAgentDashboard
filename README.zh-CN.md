# monitorAgentDashboard

[English](README.md) | **中文**

Monitoring Agent 测试看板：把 Jenkins 自动测试结果 → AI 分析 → 人工审查 → 看板展示
串成一条链路，供团队每日查看各测试分支的失败分布、批次进展与失败详情。

当前为内部开发阶段，**未授予开源许可**（保留所有权利）。

## 功能

- **每日概览**：筛选栏（日期/分支/业务版本 + 快捷 chips）、可展开分支卡
  （结论徽章 + Trigger 汇总表）、近 14 天失败热图（ASIC/OS 双维切换、今天蓝框、
  色阶分级）、点格子打开当日该平台失败清单抽屉
- **批次概览 / 测试矩阵 / 异常汇总**：下游 Job 进度、用例×平台矩阵
  （含整格人工审查快捷操作）、失败与 Job 异常汇总；Job 卡与 Job 异常卡可打开
  **Job 级 Jenkins 控制台日志**（右侧抽屉，带行号；数据来自 `console` 源快照）
- **失败详情**：执行信息、原始报错、日志摘录、AI 分析、人工审查（放行/确认/回退，
  append-only，回退 = 追加空审查记录）；证据标签（junit / consoleText / dmesg.txt /
  rocm-smi.txt）由真实源快照与分析引用生成，**没有快照就不显示**
- **用户与权限**：用户/用户组管理，`review`（人工审查）/ `manage_users` 权限
- **中英切换**：cookie 记忆，UI 标签全量翻译（数据叙述保持中文源语言）
- **全局搜索**：用例 / 分支 / commit / 构建号

生效结果口径：`effective_result = COALESCE(最新人工审查结果, 机器结果)`；
失败计数为配置口径（每 suite×case×asic 最新执行），重跑不重复计数，人工放行不计入。

## 技术栈

- 后端：Python 3.12 / FastAPI + Jinja2 服务端渲染（少量 JS 调 JSON 接口）
- 数据库：PostgreSQL 16（本地 Docker），schema 依据项目《Database Design》文档
- 访问层双后端：`STORAGE_BACKEND=direct`（SQLAlchemy 直连，默认）/ `api`（上游 StorageAPI）

## 快速开始

依赖：Python 3.12+、Docker。

```bash
# 1. 启动本地 PostgreSQL（首次自动建表，幂等）
./deploy/start-db.sh

# 2. Python 环境
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 3.（可选）灌演示数据与演示用户
.venv/bin/python scripts/seed_full.py --force   # 完整 mock：Trigger/执行/分析/审查
.venv/bin/python scripts/seed_users.py          # 演示用户

# 4. 启动服务
.venv/bin/uvicorn src.app.main:app --host 127.0.0.1 --port 8767
```

浏览器打开 <http://127.0.0.1:8767>。演示账号：

| 账号 | 密码 | 权限 |
| --- | --- | --- |
| amd | admin123 | 管理员（review + manage_users） |
| 张三 | test123 | 工程师（review） |
| 李四 | test123 | 工程师（review） |

停止数据库：`./deploy/stop-db.sh`；彻底清理（删数据卷）：`./deploy/stop-db.sh --purge`。

## 配置（环境变量）

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `STORAGE_BACKEND` | `direct` | `direct` = SQLAlchemy 直连；`api` = 上游 StorageAPI |
| `DATABASE_URL` | `postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent` | 本地 Docker PG 开发默认值 |
| `TRIGGER_JOB_NAMES` | 空 | Trigger job 名清单（逗号分隔）；`trigger_run_id` 字段可用时优先用它识别 |
| `DEMO_BLOB_DIR` | `var/demo-blobs` | 演示保留对象目录（console / artifact 正文落在这里，seed 与服务共用同一锚点；目录不入库） |

## 自检

```bash
.venv/bin/python scripts/check_storage.py   # 18 项：写入→视图生效结果→读取链路→证据快照→清理

# 全路由冒烟（需先起服务与演示数据）：鉴权 / 页面路由 / JSON 接口取值 /
# 中英渲染 / 前端 id 契约 / 审查闭环；写库的审查记录收尾自动清理
.venv/bin/python scripts/smoke_routes.py
```

## 目录结构

```
deploy/    数据库脚本（init-schema/init-extra/迁移）与启停脚本
scripts/   演示数据灌入（seed_demo/seed_full/seed_users）、存储自检与全路由冒烟
src/
  access/  访问层：StorageBackend 接口 + direct/api 两实现 + 配置
  app/     FastAPI 应用：路由、聚合口径、读取载荷、认证、i18n
  static/  CSS / JS
  templates/ Jinja2 模板
var/       演示保留对象（console / artifact 正文；由 seed_full 生成，不入库）
tests/     预留单元测试（自检见 scripts/check_storage.py 与 scripts/smoke_routes.py）
```

## 文档

项目文档独立于仓库维护（不随仓库分发）：

- `monitorAgentDashboard-项目实现架构.md`（实现架构、D1–D14 决定、实施进度）
- `Database Design.md` / `Database Design-中文版.md`（数据库设计，以此为准）
- `MonitorAgent 业务需求-中文版.md` / `MonitorAgent Business Requirements.md`
- `Database接口说明.md`
- `MonitorAgent数据库评估-结论与决定.md`