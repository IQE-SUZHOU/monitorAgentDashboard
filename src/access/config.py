# -*- coding: utf-8 -*-
"""访问层配置：全部来自环境变量，有本地开发默认值。"""
import os

# api = 上游 StorageAPI（主）；direct = SQLAlchemy 直连（backup）
STORAGE_BACKEND = os.environ.get("STORAGE_BACKEND", "direct")

# 本地开发默认连本机 Docker PG（deploy/start-db.sh 打印的同一地址）
DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent",
)

# Trigger job 名清单（逗号分隔）。trigger_run_id 字段（D11）可用时优先用它识别
# Trigger；字段未就位时按此清单兜底。
TRIGGER_JOB_NAMES = [n.strip() for n in os.environ.get("TRIGGER_JOB_NAMES", "").split(",") if n.strip()]
