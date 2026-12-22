#!/usr/bin/env bash
# 停止数据库。开发完成后彻底清理用: ./stop-db.sh --purge
set -euo pipefail
CONTAINER=monitoragent-postgres
VOLUME=monitoragent-pgdata

if ! docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "容器不存在，无需停止。"
  exit 0
fi

if [[ "${1:-}" == "--purge" ]]; then
  echo "将删除容器与数据卷（数据不可恢复），3 秒后执行，Ctrl+C 可取消..."
  sleep 3
  docker stop "$CONTAINER" >/dev/null
  docker rm "$CONTAINER" >/dev/null
  docker volume rm "$VOLUME" >/dev/null
  echo "已删除容器与数据卷。"
else
  docker stop "$CONTAINER" >/dev/null
  echo "已停止（数据保留）。彻底清理请加 --purge"
fi
