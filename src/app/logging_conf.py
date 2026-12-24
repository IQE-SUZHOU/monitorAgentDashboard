# -*- coding: utf-8 -*-
"""运行日志配置：标准输出 + 可选按大小轮转文件。

环境变量：
- LOG_LEVEL         默认 INFO（DEBUG / INFO / WARNING / ERROR / CRITICAL）
- LOG_DIR           写文件的目录（相对工程根或绝对路径）；不设只打控制台
                    （容器 / k8s 场景由 stdout 收集，不落容器文件系统）
- LOG_MAX_BYTES     单文件上限字节，默认 10485760（10 MiB）
- LOG_BACKUP_COUNT  历史文件保留数，默认 5
"""
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
_configured = False


def _pos_int_env(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        val = 0
    if val <= 0:
        raise SystemExit("环境变量 %s 须为正整数：%r" % (name, raw))
    return val


def configure_logging():
    """配置根 logger 与 uvicorn 文件日志；返回日志文件路径（未启用文件日志返回 None）。"""
    global _configured
    if _configured:
        return None
    level_name = os.environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO"
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        raise SystemExit(
            "环境变量 LOG_LEVEL 非法：%r（可选 DEBUG/INFO/WARNING/ERROR/CRITICAL）"
            % level_name)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    file_handler = None
    log_file = None
    log_dir_raw = os.environ.get("LOG_DIR", "").strip()
    if log_dir_raw:
        log_dir = Path(log_dir_raw)
        if not log_dir.is_absolute():
            log_dir = BASE / log_dir
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            log_file = log_dir / "app.log"
            file_handler = RotatingFileHandler(
                str(log_file),
                maxBytes=_pos_int_env("LOG_MAX_BYTES", 10 * 1024 * 1024),
                backupCount=_pos_int_env("LOG_BACKUP_COUNT", 5),
                encoding="utf-8")
        except OSError as e:
            raise SystemExit("无法初始化日志文件 %s：%s" % (log_dir, e))
        file_handler.setFormatter(fmt)
    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(console)
    if file_handler is not None:
        root.addHandler(file_handler)
        # uvicorn 自带控制台 handler（propagate=False）：只追加文件 handler，避免控制台重复
        lg = logging.getLogger("uvicorn")
        lg.addHandler(file_handler)
        if lg.level == logging.NOTSET or lg.level > level:
            lg.setLevel(level)
    # 访问日志统一由应用中间件 monitoragent.access 输出；关闭 uvicorn 自带 access logger 防重复
    logging.getLogger("uvicorn.access").disabled = True
    _configured = True
    return str(log_file) if log_file else None
