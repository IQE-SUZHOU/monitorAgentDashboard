#!/usr/bin/env bash
# =============================================================================
# monitorAgentDashboard —— 启动 Web 服务（前台运行，供 nohup / systemd 调用）
# =============================================================================
# 默认监听 0.0.0.0:8767，服务器/局域网内其他机器可通过 http://服务器IP:8767 访问；
# 只给本机调试就 APP_HOST=127.0.0.1。
#
# 变量：
#   APP_HOST            默认 0.0.0.0（对外暴露；只给本机用设 127.0.0.1）
#   APP_PORT            默认 8767；端口被占用直接报错退出，不会自动换端口
#   LOG_DIR             默认 var/log（写 <LOG_DIR>/app.log，按大小轮转）
#   LOG_LEVEL           默认 INFO（DEBUG / INFO / WARNING / ERROR / CRITICAL）
#   LOG_MAX_BYTES       单日志文件上限字节，默认 10485760（10 MiB）
#   LOG_BACKUP_COUNT    历史日志保留个数，默认 5
#   STORAGE_BACKEND     默认 direct（数据库直连）；api 需运行环境带上游 src.storage
#   DATABASE_URL        默认 postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent
#
# 停止：bash deploy/stop-app.sh（默认按 APP_PORT=8767 找进程）
# 日志：tail -f var/log/app.log
# 部署/端口/外网访问说明见仓库根 OPERATIONS.md。
set -euo pipefail
cd "$(dirname "$0")/.."

APP_HOST="${APP_HOST:-0.0.0.0}"
APP_PORT="${APP_PORT:-8767}"
LOG_DIR="${LOG_DIR:-var/log}"
LOG_LEVEL="${LOG_LEVEL:-INFO}"

case "$APP_PORT" in
  ''|*[!0-9]*) echo "✗ APP_PORT 须为数字端口（收到：$APP_PORT）"; exit 2 ;;
esac
if [ "$APP_PORT" -lt 1 ] || [ "$APP_PORT" -gt 65535 ]; then
  echo "✗ APP_PORT 超出范围 1-65535（收到：$APP_PORT）"; exit 2
fi
if [ ! -x .venv/bin/uvicorn ]; then
  echo "✗ 缺 .venv/bin/uvicorn：先在工程根执行 python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
  exit 2
fi
if ss -ltn "sport = :$APP_PORT" 2>/dev/null | grep -q LISTEN; then
  echo "✗ 端口 $APP_PORT 已被占用（看进程：ss -ltnp 'sport = :$APP_PORT'）"
  echo "  换端口用 APP_PORT=其他端口，或先停掉旧进程：bash deploy/stop-app.sh"
  exit 1
fi

mkdir -p "$LOG_DIR"
export LOG_DIR LOG_LEVEL
echo "启动 monitorAgentDashboard：http://${APP_HOST}:${APP_PORT}（日志目录 ${LOG_DIR}）"
exec .venv/bin/uvicorn src.app.main:app --host "$APP_HOST" --port "$APP_PORT" --no-access-log
