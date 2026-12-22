#!/usr/bin/env bash
# 一键启动本地 PostgreSQL（纯 docker 命令，无需 compose 插件）
# 首次启动（空数据卷）自动执行 init-schema.sql / init-extra.sql
set -euo pipefail
cd "$(dirname "$0")"
CONTAINER=monitoragent-postgres
VOLUME=monitoragent-pgdata

if docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  echo "容器已存在，启动它..."
  docker start "$CONTAINER" >/dev/null
else
  echo "创建并启动容器（首次会自动建表）..."
  docker run -d --name "$CONTAINER" \
    -e POSTGRES_USER=monitoragent \
    -e POSTGRES_PASSWORD=monitoragent \
    -e POSTGRES_DB=monitoragent \
    -p 5432:5432 \
    -v "$VOLUME":/var/lib/postgresql/data \
    -v "$PWD/init-schema.sql":/docker-entrypoint-initdb.d/01-init-schema.sql:ro \
    -v "$PWD/init-extra.sql":/docker-entrypoint-initdb.d/02-init-extra.sql:ro \
    --restart unless-stopped \
    postgres:16 >/dev/null
fi

echo "等待数据库就绪..."
for i in $(seq 1 60); do
  if docker exec "$CONTAINER" pg_isready -U monitoragent -d monitoragent >/dev/null 2>&1; then
    echo "数据库已就绪。"
    echo "DATABASE_URL=postgresql://monitoragent:monitoragent@127.0.0.1:5432/monitoragent"
    exit 0
  fi
  sleep 1
done
echo "数据库启动超时，请检查: docker logs $CONTAINER" >&2
exit 1
