#!/usr/bin/env bash
# =============================================================================
# monitorAgentDashboard —— 停止监听指定端口的 Web 服务
# =============================================================================
# 按端口找到监听进程，并校验命令确实是 src.app.main:app，避免误杀同端口其他服务。
# 默认 APP_PORT=8767；换过端口启动就带同一个 APP_PORT：
#   APP_PORT=9000 bash deploy/stop-app.sh
set -euo pipefail

APP_PORT="${APP_PORT:-8767}"
case "$APP_PORT" in
  ''|*[!0-9]*) echo "✗ APP_PORT 须为数字端口（收到：$APP_PORT）"; exit 2 ;;
esac

PIDS="$(ss -ltnp "sport = :$APP_PORT" 2>/dev/null | grep -oP 'pid=\K[0-9]+' | sort -u || true)"
if [ -z "$PIDS" ]; then
  echo "端口 $APP_PORT 上没有监听进程，无需停止。"
  exit 0
fi
for pid in $PIDS; do
  CMD="$(ps -p "$pid" -o args= 2>/dev/null || true)"
  case "$CMD" in
    *src.app.main:app*) ;;
    *) echo "✗ 端口 $APP_PORT 上的 pid=$pid 不是 monitorAgentDashboard（$CMD），拒绝停止"; exit 1 ;;
  esac
done

echo "停止端口 $APP_PORT 上的 monitorAgentDashboard 进程：$PIDS"
kill $PIDS
for i in $(seq 1 20); do
  if ! ss -ltn "sport = :$APP_PORT" 2>/dev/null | grep -q LISTEN; then
    echo "已停止（端口 $APP_PORT 已释放）。"
    exit 0
  fi
  sleep 0.5
done
echo "✗ 进程未在 10 秒内退出，请手工检查：ps -fp $PIDS（必要时 kill -9）"
exit 1
