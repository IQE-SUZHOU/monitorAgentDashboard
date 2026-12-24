#!/usr/bin/env bash
# =============================================================================
# monitorAgentDashboard —— 配套数据库部署脚本（服务器侧）
# =============================================================================
#
# 流程：先探测环境与目标库现状，再决定做什么。**数据库可能是 docker 起的，也可能是
# 已经构建好的**（宿主机/共享 PostgreSQL：role、库、表已就绪，甚至已有数据）——
# 表可能已经建好（甚至全建好）、库里可能已有数据，脚本不会假装它们不存在，也不会
# 往有数据的库里写 mock。
#
#   MODE=auto（默认）  先探测环境，再走下面某一条：
#                        · 已有容器 monitoragent-postgres → 按 local-docker 复用（不重建、不动卷）
#                        · 应用连接串能直连目标库（已构建好的库）→ 按 remote-sql 只补缺失结构
#                        · MONITORAGENT_ADMIN_URL 可连 → 按 remote-sql 幂等建 role/库/表
#                        · 都没有 → 按 local-docker 在本机 docker 新建容器
#   MODE=local-docker  在**本机**起/复用专用 PostgreSQL 16 容器，然后建缺失的对象
#   MODE=remote-sql    对**已存在的** PostgreSQL 实例：
#                        · role/库已建好（应用连接串可直连）→ 跳过建 role/库，只补结构
#                        · 还没建好 → 用 MONITORAGENT_ADMIN_URL 幂等建 role/库，再补结构
#   MODE=status        只读盘点/体检，不写任何东西
#   MODE=dry-run       只报计划（含 auto 会选哪条路径）；能给连接信息时也顺带只读盘点（不写）
#
# 它**不**做：构建应用镜像（build_image.sh）、部署应用（deploy_image.sh）。
# 部署方式、目录结构等运维说明见仓库根 OPERATIONS.md。
#
# 三层职责（脚本内部按此分段）：
#   实例层  docker 容器 / role / database                —— 已存在就复用，不改口令
#   结构层  建表脚本（init-schema.sql / init-extra.sql）与迁移脚本（migrate-*.sql）
#           表与索引都是 IF NOT EXISTS：**已存在的表不会被 CREATE TABLE 修补**（缺列、
#           旧版 CHECK 都得靠迁移）。所以顺序是判定的：
#             · 表已存在但结构是旧版 → 先迁移补列，再跑建表脚本
#               （init-schema.sql 的索引引用 kernel_branch，旧版表没这列，先跑建表会 ERROR）
#             · 表缺失 → 先建表，再看是否还需要迁移
#             · 已是新版且齐 → 什么都不跑（不 DROP VIEW、不动数据）
#           已有数据的库要跑迁移，必须 MONITORAGENT_DB_ALLOW_DATA=yes 显式放行
#   数据层  scripts/seed_full.py / seed_demo.py / seed_users.py —— 默认不灌；
#           **只要库里已有业务数据就不灌 mock**（SEED=auto 只在空库灌；
#           SEED=full|demo 遇到有数据也跳过，除非 SEED_OVERRIDE=yes）
#
# 用法（口令一律走环境变量或 deploy/secrets.env，脚本里不写死口令）：
#   MODE=dry-run bash deploy/deploy_db.sh
#   MODE=status MONITORAGENT_DB_PASSWORD='***' bash deploy/deploy_db.sh
#   MONITORAGENT_DB_PASSWORD='***' CONFIRM=yes bash deploy/deploy_db.sh   # auto：自动判定 docker / 已有库
#   # 数据库已构建好（宿主机/共享 PostgreSQL，role+库已就绪）：给应用连接信息即可
#   MONITORAGENT_DB_PASSWORD='***' CONFIRM=yes MONITORAGENT_DB_HOST=10.x MONITORAGENT_DB_PORT=5432 bash deploy/deploy_db.sh
#   # 已有 PostgreSQL 实例但 role/库还没建：加管理员连接串幂等建
#   MONITORAGENT_DB_PASSWORD='***' CONFIRM=yes MODE=remote-sql \
#     MONITORAGENT_ADMIN_URL=postgresql://postgres:***@10.96.75.0:5432/postgres bash deploy/deploy_db.sh
#   SEED=auto CONFIRM=yes MONITORAGENT_DB_PASSWORD='***' bash deploy/deploy_db.sh  # 空库才灌演示数据
#
# 可配变量：
#   MONITORAGENT_DB_IMAGE/CONTAINER/VOLUME  postgres:16 / monitoragent-postgres / monitoragent-pgdata
#   PULL_IMAGE                              auto（默认，本地没有该镜像时才 pull）| always | never
#   RECREATE_CONTAINER=yes                 允许删掉已有容器、用当前配置重建（**数据卷保留**）
#   MONITORAGENT_DB_HOST/PORT               127.0.0.1 / 5432（应用侧连接；指向已构建好的库就改这里）
#   MONITORAGENT_DB_BIND                    127.0.0.1（docker 对外监听；放开局才写 0.0.0.0）
#   MONITORAGENT_DB_ROLE / MONITORAGENT_DB  monitoragent / monitoragent
#   MONITORAGENT_DB_PASSWORD                业务 role 口令（写库模式必填，无默认值）
#   MONITORAGENT_ADMIN_URL                  remote-sql 建 role/库用的管理员连接串（role/库已就绪时可省）
#   MONITORAGENT_PSQL                       psql 客户端路径（不给则自动找/退回容器内）
#   SEED                                    none（默认）| auto | full | demo
#   SEED_OVERRIDE=yes                       明知库里有数据仍强行灌演示数据（seed 带 --force，会删旧行）
#   MONITORAGENT_DB_ALLOW_DATA=yes         明知库里有数据仍允许跑迁移（迁移会 DROP 废弃列）
#   MIGRATIONS                              auto（默认，只在"列结构漂移"时跑：缺关键列或有废弃列）| force | skip
#   MONITORAGENT_DB_REPAIR_CHECK=yes       允许脚本放宽已有表的 source_kind CHECK（只放宽，不改行）
#   CONFIRM                                 写库模式必须 CONFIRM=yes
set -uo pipefail
cd "$(dirname "$0")/.."

MODE="${MODE:-auto}"
SEED="${SEED:-none}"
SEED_OVERRIDE="${SEED_OVERRIDE:-no}"
CONFIRM="${CONFIRM:-no}"
MIGRATIONS="${MIGRATIONS:-auto}"
ALLOW_DATA="${MONITORAGENT_DB_ALLOW_DATA:-no}"
IMAGE="${MONITORAGENT_DB_IMAGE:-postgres:16}"
CONTAINER="${MONITORAGENT_DB_CONTAINER:-monitoragent-postgres}"
VOLUME="${MONITORAGENT_DB_VOLUME:-monitoragent-pgdata}"
DB_HOST="${MONITORAGENT_DB_HOST:-127.0.0.1}"
DB_PORT="${MONITORAGENT_DB_PORT:-5432}"
DB_BIND="${MONITORAGENT_DB_BIND:-127.0.0.1}"
DB_ROLE="${MONITORAGENT_DB_ROLE:-monitoragent}"
DB_NAME="${MONITORAGENT_DB:-monitoragent}"
DB_PASS="${MONITORAGENT_DB_PASSWORD:-}"
ADMIN_URL="${MONITORAGENT_ADMIN_URL:-}"

if [ -f deploy/secrets.env ]; then
  set -a; . deploy/secrets.env; set +a
  DB_PASS="${MONITORAGENT_DB_PASSWORD:-$DB_PASS}"
  ADMIN_URL="${MONITORAGENT_ADMIN_URL:-$ADMIN_URL}"
fi

# 期望对象：上游 12 表 + 我方 3 表
EXPECTED=(jenkins_instances jenkins_jobs jenkins_builds jenkins_build_causes
          jenkins_fetch_runs jenkins_source_snapshots jenkins_environment_snapshots
          jenkins_case_executions jenkins_resource_observations issue_categories
          agent_analysis_results manual_review_results user_groups users sessions)
NEED_SQL=""
for t in "${EXPECTED[@]}"; do NEED_SQL+="('$t'),"; done
NEED_SQL="${NEED_SQL%,}"

say()  { printf '%s\n' "$*"; }
fail() { printf '× %s\n' "$*" >&2; exit 1; }

case "$MODE" in auto|local-docker|remote-sql|status|dry-run) ;; *)
  fail "MODE 只能是 auto / local-docker / remote-sql / status / dry-run" ;;
esac
case "$SEED" in none|auto|full|demo) ;; *) fail "SEED 只能是 none / auto / full / demo" ;; esac
case "$MIGRATIONS" in auto|force|skip) ;; *) fail "MIGRATIONS 只能是 auto / force / skip" ;; esac

SCHEMA_BASE=(deploy/init-schema.sql deploy/init-extra.sql)
MIGRATE_FILES=()
while IFS= read -r f; do MIGRATE_FILES+=("$f"); done < <(ls deploy/migrate-*.sql 2>/dev/null | sort)
for f in "${SCHEMA_BASE[@]}"; do [ -f "$f" ] || fail "缺少 $f"; done

WRITE_MODE=0
if [ "$MODE" = auto ] || [ "$MODE" = local-docker ] || [ "$MODE" = remote-sql ]; then
  WRITE_MODE=1
  [ -n "$DB_PASS" ] || fail "$MODE 会写库：必须给 MONITORAGENT_DB_PASSWORD（脚本不内置口令）"
  [ "$CONFIRM" = "yes" ] || fail "$MODE 会写库：必须同时 CONFIRM=yes（防止手滑）"
fi

# ── psql 通道 ───────────────────────────────────────────────────────────────
PSQL_BIN="${MONITORAGENT_PSQL:-}"
if [ -z "$PSQL_BIN" ]; then
  if [ "$MODE" = local-docker ]; then PSQL_BIN="docker-exec"
  elif command -v psql >/dev/null 2>&1; then PSQL_BIN="psql"
  elif [ "$MODE" != auto ] && [ "$MODE" != dry-run ] && docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$CONTAINER"; then PSQL_BIN="docker-exec"
  elif { [ "$MODE" = auto ] || [ "$MODE" = dry-run ]; } && docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$CONTAINER"; then PSQL_BIN="docker-exec"
  elif [ "$MODE" = auto ] || [ "$MODE" = dry-run ]; then PSQL_BIN=""   # 稍后探测；可能走 docker 新建容器或已建好的库
  else fail "找不到 psql 客户端（remote-sql/status 需要）；或用 MONITORAGENT_PSQL 指定路径"; fi
fi

app_url()      { printf 'postgresql://%s:%s@%s:%s/%s' "$DB_ROLE" "$DB_PASS" "$DB_HOST" "$DB_PORT" "$DB_NAME"; }
masked_url()   { printf 'postgresql://%s:***@%s:%s/%s' "$DB_ROLE" "$DB_HOST" "$DB_PORT" "$DB_NAME"; }

run_sql() {          # <url> <sql>
  local url="$1" sql="$2"
  if [ "$PSQL_BIN" = "docker-exec" ]; then
    docker exec -i "$CONTAINER" psql -v ON_ERROR_STOP=1 -U "$DB_ROLE" -d "$DB_NAME" -q -c "$sql" >/dev/null
  else
    "$PSQL_BIN" "$url" -v ON_ERROR_STOP=1 -q -c "$sql" >/dev/null
  fi
}
run_sql_file() {     # <url> <file>；返回码 = psql 返回码，NOTICE 收进 SQL_LOG/NOTICE_CNT
  local url="$1" file="$2" rc=0
  SQL_LOG="$(mktemp)"; NOTICE_CNT=0
  if [ "$PSQL_BIN" = "docker-exec" ]; then
    docker exec -i "$CONTAINER" psql -v ON_ERROR_STOP=1 -U "$DB_ROLE" -d "$DB_NAME" -f - < "$file" 2>"$SQL_LOG" >/dev/null || rc=$?
  else
    "$PSQL_BIN" "$url" -v ON_ERROR_STOP=1 -f "$file" 2>"$SQL_LOG" >/dev/null || rc=$?
  fi
  NOTICE_CNT="$(grep -c -i "already exists, skipping\|does not exist, skipping" "$SQL_LOG" 2>/dev/null || true)"
  NOTICE_CNT="${NOTICE_CNT:-0}"
  return "$rc"
}
sql_ok() {   # 成功时的简短一行
  if [ "${NOTICE_CNT:-0}" -gt 0 ]; then
    say "OK（$NOTICE_CNT 条对象已存在，跳过）"
  else
    say "OK"
  fi
}
sql_die() {  # 失败时把 psql 的报错摊开
  [ -s "${SQL_LOG:-}" ] && sed 's/^/     /' "$SQL_LOG" >&2
  rm -f "${SQL_LOG:-}"
  fail "$1"
}
run_sql_cap() {      # <url> <sql>；报错收进 SQL_LOG（给 sql_die 用）
  local url="$1" sql="$2" rc=0
  SQL_LOG="$(mktemp)"
  if [ "$PSQL_BIN" = "docker-exec" ]; then
    docker exec -i "$CONTAINER" psql -v ON_ERROR_STOP=1 -U "$DB_ROLE" -d "$DB_NAME" -q -c "$sql" 2>"$SQL_LOG" >/dev/null || rc=$?
  else
    "$PSQL_BIN" "$url" -v ON_ERROR_STOP=1 -q -c "$sql" 2>"$SQL_LOG" >/dev/null || rc=$?
  fi
  return "$rc"
}
ask() {              # <url> <sql> → 单值/多行
  local url="$1" sql="$2"
  if [ "$PSQL_BIN" = "docker-exec" ]; then
    docker exec -i "$CONTAINER" psql -v ON_ERROR_STOP=1 -U "$DB_ROLE" -d "$DB_NAME" -tAc "$sql" 2>/dev/null
  else
    "$PSQL_BIN" "$url" -v ON_ERROR_STOP=1 -tAc "$sql" 2>/dev/null
  fi
}

# ── docker 辅助（只做只读探测；容器已存在就复用，绝不擅自重建）───────────────
container_exists() { docker ps -a --format '{{.Names}}' 2>/dev/null | grep -qx "$CONTAINER"; }
volume_exists()    { docker volume inspect "$VOLUME" >/dev/null 2>&1; }
image_exists()     { docker image inspect "$IMAGE" >/dev/null 2>&1; }
port_taken() {   # 谁占着宿主机这个端口
  if command -v ss >/dev/null 2>&1; then
    ss -tlnp 2>/dev/null | grep -q ":${DB_PORT} " && return 0
  fi
  [ -n "$(docker ps --format '{{.Ports}}' 2>/dev/null | grep ":$DB_PORT->" )" ] && return 0
  return 1
}
published_port() {  # 已有容器实际对外映射的宿主机端口（可能与我们想要的不一样）
  docker port "$CONTAINER" 5432/tcp 2>/dev/null | sed -E 's/.*:([0-9]+)$/\1/' | head -1
}
container_env() { docker inspect -f "{{range .Config.Env}}{{println .}}{{end}}" "$CONTAINER" 2>/dev/null | grep -E "^$1=" | head -1 | cut -d= -f2-; }
container_vol() { docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Name}}{{end}}{{end}}' "$CONTAINER" 2>/dev/null; }
container_state() { docker inspect -f '{{.State.Status}}' "$CONTAINER" 2>/dev/null; }
container_image() { docker inspect -f '{{.Config.Image}}' "$CONTAINER" 2>/dev/null; }

auto_pick() {   # 只读探测：输出 "<mode>|<说明>"；auto 与 dry-run 共用
  if command -v docker >/dev/null 2>&1 && container_exists; then
    printf 'local-docker|已有容器 %s（%s）→ 复用（不重建、不动数据卷）' "$CONTAINER" "$(container_state)"
  elif [ -n "$PSQL_BIN" ] && [ "$PSQL_BIN" != "docker-exec" ] && ask "$(app_url)" "SELECT 1" >/dev/null 2>&1; then
    printf 'remote-sql|目标库 %s 已可直接连接（已建好的库）→ 只补缺失结构（不需要管理员连接串）' "$(masked_url)"
  elif [ -n "$PSQL_BIN" ] && [ "$PSQL_BIN" != "docker-exec" ] && [ -n "$ADMIN_URL" ] && ask "$ADMIN_URL" "SELECT 1" >/dev/null 2>&1; then
    printf 'remote-sql|已有 PostgreSQL 实例可连（MONITORAGENT_ADMIN_URL）→ 幂等建 role/库/表'
  elif command -v docker >/dev/null 2>&1; then
    printf 'local-docker|没有可直接连接的库 → 在本机 docker 起库（%s:%s）' "$DB_BIND" "$DB_PORT"
  else
    printf 'none|探不到可用的数据库：本机没有 docker，也连不上目标库（%s）和管理员连接串' "$(masked_url)"
  fi
}

# ── 盘点：库里到底已经有什么 ─────────────────────────────────────────────────
# 产出变量：TABLES_HAVE TABLES_MISS VIEW_OK KIND_OK DRIFT_COLS LEGACY_COLS
#           COUNTS_HAS（业务数据是否存在）COUNTS_TXT
survey() {
  local url="$1"
  TABLES_HAVE="$(ask "$url" "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'")"
  TABLES_HAVE="${TABLES_HAVE:-0}"
  TABLES_MISS="$(ask "$url" "WITH need(t) AS (VALUES $NEED_SQL) SELECT COALESCE(string_agg(t,', ' ORDER BY t),'无') FROM need WHERE t NOT IN (SELECT table_name FROM information_schema.tables WHERE table_schema='public')")"
  TABLES_MISS="${TABLES_MISS:-查询失败}"
  VIEW_OK="$(ask "$url" "SELECT CASE WHEN to_regclass('public.v_dashboard_case_results') IS NOT NULL THEN 1 ELSE 0 END")"
  CORE_OK="$(ask "$url" "SELECT CASE WHEN to_regclass('public.jenkins_builds') IS NOT NULL THEN 1 ELSE 0 END")"
  KIND_OK="$(ask "$url" "SELECT CASE WHEN EXISTS (SELECT 1 FROM pg_constraint c JOIN pg_class r ON r.oid=c.conrelid WHERE r.relname='jenkins_source_snapshots' AND c.contype='c' AND pg_get_constraintdef(c.oid) LIKE '%console%') THEN 1 ELSE 0 END")"
  # 已有表里缺关键列 = 真漂移（CREATE TABLE IF NOT EXISTS 不会修补已存在的表）
  DRIFT_COLS="$(ask "$url" "WITH need(tb,col) AS (VALUES
      ('jenkins_builds','kernel_branch'),('jenkins_builds','kernel_commit_id'),
      ('jenkins_builds','kernel_osdb_build_id'),('jenkins_builds','trigger_run_id'),
      ('jenkins_source_snapshots','blob_uri'),('jenkins_source_snapshots','original_bytes'),
      ('jenkins_environment_snapshots','sku_name'),('jenkins_environment_snapshots','device_name'),
      ('agent_analysis_results','evidence_refs'),('manual_review_results','blocking_decision'))
    SELECT COALESCE(string_agg(tb||'.'||col, ', ' ORDER BY tb,col),'无') FROM need n
    WHERE to_regclass('public.'||n.tb) IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM information_schema.columns c
                      WHERE c.table_schema='public' AND c.table_name=n.tb AND c.column_name=n.col)")"
  DRIFT_COLS="${DRIFT_COLS:-查询失败}"
  LEGACY_COLS="$(ask "$url" "SELECT COALESCE(string_agg(column_name, ', '), '无') FROM information_schema.columns
    WHERE table_schema='public' AND table_name='jenkins_builds'
      AND column_name IN ('branch','commit_sha','biz_version')")"
  COUNTS_TXT=""; COUNTS_HAS=0
  for t in jenkins_builds jenkins_case_executions jenkins_source_snapshots agent_analysis_results users; do
    if [ "$(ask "$url" "SELECT CASE WHEN to_regclass('public.$t') IS NOT NULL THEN 1 ELSE 0 END")" = "1" ]; then
      n="$(ask "$url" "SELECT count(*) FROM $t")"; n="${n:-?}"
      COUNTS_TXT+="$t=$n "
      case "$t" in users) ;; *) [ "$n" != "0" ] && COUNTS_HAS=1 ;; esac
    else
      COUNTS_TXT+="$t=（表不存在） "
    fi
  done
}

report() {  # 打印盘点结果 + 返回判定字符串
  say "   基表：$TABLES_HAVE 张（期望 15 = 上游 12 + 我方 3）；缺失：$TABLES_MISS"
  say "   视图 v_dashboard_case_results：$([ "$VIEW_OK" = "1" ] && echo 已存在 || echo 缺失)"
  say "   废弃列（branch/commit_sha/biz_version）：$LEGACY_COLS"
  say "   已有表里缺的关键列：$DRIFT_COLS"
  say "   source_kind CHECK 含 console：$([ "$KIND_OK" = "1" ] && echo 是 || echo 否)"
  say "   数据行数：$COUNTS_TXT"
}

# ── dry-run：报计划（能连上就顺带只读盘点）──────────────────────────────────
if [ "$MODE" = dry-run ]; then
  say "== dry-run（不写任何东西）"
  say "  容器/卷    : $CONTAINER / $VOLUME（$IMAGE，监听 $DB_BIND:$DB_PORT）"
  say "  role / 库  : $DB_ROLE / $DB_NAME   连接串 $(masked_url)"
  say "  结构脚本   : ${SCHEMA_BASE[*]}${MIGRATE_FILES:+ + ${MIGRATE_FILES[*]}}"
  say "  迁移策略   : MIGRATIONS=$MIGRATIONS（auto = 只在检测到漂移时跑）"
  say "  演示数据   : SEED=$SEED"
  IFS='|' read -r guess why <<< "$(auto_pick)"
  say "  auto 会选  : $guess — $why"
  if [ -z "$PSQL_BIN" ]; then
    say "  （本机没有 psql 客户端，也没有现成容器 → 无法探测目标库；只打印计划）"
  else
    survey "$(app_url)"
    if [ "$TABLES_MISS" = "查询失败" ]; then
      say "  （连不上目标库 → 无法探测已有哪些表；真跑时会先盘点）"
    else
      say "  目标库现状（只读探测，不写）："
      report
      say "  由此判定：建表需要=$( [ "$TABLES_MISS" != "无" ] || [ "$VIEW_OK" != "1" ] && echo 是 || echo 否 )，迁移需要=$( { [ "$DRIFT_COLS" != "无" ] || [ "$LEGACY_COLS" != "无" ] || [ "$KIND_OK" != "1" ]; } && echo 是 || echo 否 )"
    fi
  fi
  exit 0
fi

# ── 实例层：容器 / role / 库（已经建好的就复用，绝不擅自重建）────────────────
describe_container() {
  say "   容器 $CONTAINER：状态 $(container_state)，镜像 $(container_image)，"
  say "     数据卷 $(container_vol)，对外端口 $(docker port "$CONTAINER" 5432/tcp 2>/dev/null | tr '\n' ' ' || echo '（无映射）')"
  say "     镜像内默认 role/库：$(container_env POSTGRES_USER) / $(container_env POSTGRES_DB)"
}

if command -v docker >/dev/null 2>&1 && container_exists; then
  say "== 已存在的容器（先看清它，不动它）"
  describe_container
fi

# ── auto 判定：数据库可能是 docker 起的，也可能是已经构建好的 ─────────────────
if [ "$MODE" = auto ]; then
  say "== auto：先探测环境（数据库是 docker 起的，还是已经构建好的）"
  IFS='|' read -r picked why <<< "$(auto_pick)"
  say "   → 按 $picked 执行：$why"
  if [ "$picked" = none ]; then
    fail "auto 探不到可用的数据库。
   已构建好的 PostgreSQL：设 MONITORAGENT_DB_HOST/PORT/ROLE/DB/PASSWORD 指向它（需要宿主机 psql 或 MONITORAGENT_PSQL）
   已有实例但还没建 role/库：MONITORAGENT_PSQL=… MODE=remote-sql MONITORAGENT_ADMIN_URL=… 建 role/库
   或在本机装好 docker 后重跑"
  fi
  MODE="$picked"
fi

if [ "$MODE" = local-docker ]; then
  command -v docker >/dev/null 2>&1 || fail "local-docker 模式需要 docker"
  if container_exists; then
    say "== 实例：容器 $CONTAINER 已存在 → 复用（不重建、不删卷、不 initdb）"
    if [ "$(container_state)" != "running" ]; then
      docker start "$CONTAINER" >/dev/null && say "   已启动（原状态 $(container_state)）"
    fi
    real_port="$(published_port)"
    if [ "${RECREATE_CONTAINER:-no}" != "yes" ] && [ -n "$real_port" ] && [ "$real_port" != "$DB_PORT" ]; then
      say "   ! 该容器实际映射在宿主机端口 $real_port（不是 $DB_PORT）→ 本次按 $real_port 报告连接串"
      say "     要改成 $DB_PORT 得重建容器：RECREATE_CONTAINER=yes MONITORAGENT_DB_PORT=$DB_PORT bash deploy/deploy_db.sh"
      DB_PORT="$real_port"
    elif [ -z "$real_port" ]; then
      say "   ! 该容器没有对外端口：本脚本用 docker exec 建表没问题，但应用连不上 TCP。"
      say "     要么重建容器加端口（RECREATE_CONTAINER=yes），要么按 remote-sql 连它"
    fi
    if [ "$(container_image)" != "$IMAGE" ]; then
      say "   镜像与 MONITORAGENT_IMAGE 不同（容器 $(container_image) vs 想要 $IMAGE）→ 不换镜像（换=重建）"
    fi
    cdb="$(container_env POSTGRES_DB)"; cru="$(container_env POSTGRES_USER)"
    if [ -n "$cdb" ] && [ "$cdb" != "$DB_NAME" ]; then
      say "   该容器镜像 initdb 建的默认库是 $cdb；本脚本要的是 $DB_NAME → 缺的话在容器内 createdb 补"
    fi
    if [ "${RECREATE_CONTAINER:-no}" = "yes" ]; then
      say "   RECREATE_CONTAINER=yes → 删容器但**保留数据卷 $VOLUME**，用当前配置重建（数据不丢）"
      docker stop "$CONTAINER" >/dev/null 2>&1; docker rm "$CONTAINER" >/dev/null
    fi
  fi

  if ! container_exists; then
    if volume_exists; then
      say "== 实例：容器不存在，但数据卷 $VOLUME 已存在 → 用同一个卷重建容器（已有数据保留）"
      say "   卷非空 → 镜像的 initdb/entrypoint 脚本不会再跑；建表与迁移全部由本脚本负责"
    else
      say "== 实例：全新数据卷 $VOLUME（首次启动时镜像会 initdb）"
    fi
    if port_taken; then
      fail "宿主机 $DB_BIND:$DB_PORT 已被别的进程/容器占着：这套库可能早就部署好了。
   它是已构建好的 PostgreSQL：设 MONITORAGENT_DB_HOST/PORT/ROLE/DB/PASSWORD 指向它（MODE=auto/remote-sql，需 psql 客户端）
   已有实例但 role/库还没建：MODE=remote-sql MONITORAGENT_ADMIN_URL=… bash deploy/deploy_db.sh
   或换端口：MONITORAGENT_DB_PORT=<别的端口> bash deploy/deploy_db.sh"
    fi
    if ! image_exists; then
      if [ "${PULL_IMAGE:-auto}" = "never" ]; then
        fail "本地没有镜像 $IMAGE 且 PULL_IMAGE=never；先手工 docker pull $IMAGE 或改 MONITORAGENT_DB_IMAGE"
      fi
      say "== 本地没有镜像 $IMAGE → docker pull"
      docker pull "$IMAGE" >/dev/null || fail "docker pull $IMAGE 失败（离线环境请预先导入镜像）"
    fi
    say "== 创建容器 $CONTAINER（$IMAGE，$DB_BIND:$DB_PORT，卷 $VOLUME）"
    say "   建表由本脚本的结构层完成（不依赖镜像的 initdb 挂载，卷已存在时那个挂载不会再跑）"
    docker run -d --name "$CONTAINER" \
      -e POSTGRES_USER="$DB_ROLE" -e POSTGRES_PASSWORD="$DB_PASS" -e POSTGRES_DB="$DB_NAME" \
      -p "${DB_BIND}:${DB_PORT}:5432" \
      -v "$VOLUME":/var/lib/postgresql/data \
      --restart unless-stopped "$IMAGE" >/dev/null || fail "docker run 失败"
  fi

  say "== 等待 pg_isready …"
  for _ in $(seq 1 60); do
    docker exec "$CONTAINER" pg_isready -U "$DB_ROLE" -d "$DB_NAME" >/dev/null 2>&1 && break
    sleep 1
  done
  docker exec "$CONTAINER" pg_isready -U "$DB_ROLE" -d "$DB_NAME" >/dev/null 2>&1 \
    || fail "数据库没起来，看 docker logs $CONTAINER（库名不对时看容器里的 POSTGRES_DB）"
  PSQL_BIN="docker-exec"
fi
URL="$(app_url)"

# 先建 role/库（remote-sql），再连业务库：库可能本来就还不存在
if [ "$MODE" = remote-sql ]; then
  [ "$PSQL_BIN" != "docker-exec" ] || fail "remote-sql 需要真实 psql 客户端（MONITORAGENT_PSQL 或宿主机 psql）：docker-exec 只能连本机容器默认库"
  if ask "$URL" "SELECT 1" >/dev/null 2>&1; then
    say "== 实例：目标库 $(masked_url) 已可直接连接（已构建好的库：role/库就绪）→ 跳过建 role/库（不需要管理员连接串）"
  else
    [ -n "$ADMIN_URL" ] || fail "应用连接串现在还连不上 $(masked_url)，也没给 MONITORAGENT_ADMIN_URL。
   数据库已构建好：核对 MONITORAGENT_DB_HOST/PORT/ROLE/DB/PASSWORD（库/role 已就绪时不需要管理员连接串）
   实例已有但 role/库还没建：给 MONITORAGENT_ADMIN_URL，脚本会幂等建 role/库/表"
    ask "$ADMIN_URL" "SELECT 1" >/dev/null || fail "连不上管理员实例（MONITORAGENT_ADMIN_URL）"
    say "== 实例：role / 库（已存在就复用）"
    if [ "$(ask "$ADMIN_URL" "SELECT 1 FROM pg_roles WHERE rolname='$DB_ROLE'")" != "1" ]; then
      run_sql "$ADMIN_URL" "CREATE ROLE $DB_ROLE LOGIN PASSWORD '$DB_PASS'"
      say "   role $DB_ROLE 已创建"
    else
      say "   role $DB_ROLE 已存在 → 不改口令（改口令会打挂在旧口令上的应用）"
    fi
    if [ "$(ask "$ADMIN_URL" "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'")" != "1" ]; then
      run_sql "$ADMIN_URL" "CREATE DATABASE $DB_NAME OWNER $DB_ROLE"
      say "   库 $DB_NAME 已创建（owner $DB_ROLE）"
    else
      say "   库 $DB_NAME 已存在 → 复用"
    fi
  fi
fi

ask "$URL" "SELECT 1" >/dev/null || {
  # 库不存在：local-docker 可以在容器内补建；remote-sql 刚建过还连不上，多半是口令不对
  if [ "$MODE" = local-docker ]; then
    say "== 库 $DB_NAME 不存在 → 在容器内建库（owner $DB_ROLE）"
    docker exec -i "$CONTAINER" createdb -U "$DB_ROLE" "$DB_NAME" || fail "createdb 失败"
    ask "$URL" "SELECT 1" >/dev/null || fail "建库后仍连不上 $DB_NAME"
  else
    fail "role $DB_ROLE 连不上 $DB_NAME（$(masked_url)）。role 已存在时脚本不会改它的口令 —— 若 MONITORAGENT_DB_PASSWORD 与库里口令不一致，就是这个原因"
  fi
}

# ── 盘点 ─────────────────────────────────────────────────────────────────────
say "== 盘点目标库现状：$(masked_url)"
survey "$URL"
report

NEED_TABLES=0
[ "$TABLES_MISS" != "无" ] && NEED_TABLES=1
[ "$VIEW_OK" != "1" ] && NEED_TABLES=1
compute_drift() {
  # COL_DRIFT：迁移文件能修的那类（缺列 / 有废弃列）；KIND_OK 单独走约束修补
  COL_DRIFT=0
  { [ "$DRIFT_COLS" != "无" ] || [ "$LEGACY_COLS" != "无" ]; } && COL_DRIFT=1
  DRIFT=0
  { [ "$COL_DRIFT" = "1" ] || [ "$KIND_OK" != "1" ]; } && DRIFT=1
}
compute_drift

# ── 结构层 ───────────────────────────────────────────────────────────────────
if [ "$MODE" = status ]; then
  say ""
  say "== status 模式到此为止（没写任何东西）。判定：建表需要=$NEED_TABLES，迁移需要=$DRIFT，灌数据=$( [ "$COUNTS_HAS" = "1" ] && echo 不需要（已有数据） || echo 可灌 )"
  exit 0
fi

run_base() {
  say "== 结构：跑建表脚本（IF NOT EXISTS：已存在的表不会被改动，只补缺失的表/索引/视图）"
  for f in "${SCHEMA_BASE[@]}"; do
    printf '   %-44s' "$f"
    run_sql_file "$URL" "$f" && sql_ok || sql_die "$f 执行失败（ON_ERROR_STOP 已开，未继续）"
  done
  survey "$URL"; compute_drift
  say "   之后：基表 $TABLES_HAVE，缺失 $TABLES_MISS，视图 $([ "$VIEW_OK" = "1" ] && echo 有 || echo 仍缺)"
  [ "$TABLES_MISS" != "无" ] && fail "仍有缺失表：$TABLES_MISS（多半是权限问题：业务 role 在该库里没有 CREATE 权限）"
}

MIGRATE_RAN=0
run_migrations() {
  case "$MIGRATIONS" in
    skip) say "== 迁移：MIGRATIONS=skip → 不跑 migrate-*.sql"; return 0 ;;
    auto) if [ "$COL_DRIFT" != "1" ]; then
            say "== 迁移：列结构已是新版（关键列齐、无废弃列）→ 不跑迁移（不 DROP VIEW、不动数据）"
            return 0
          fi ;;
  esac
  [ "$MIGRATE_RAN" = "1" ] && return 0
  [ -n "${MIGRATE_FILES[0]:-}" ] || { say "== 迁移：没有 deploy/migrate-*.sql 可用"; return 0; }
  # 迁移会 DROP 废弃列 / 重建视图：有数据的库必须显式放行
  if [ "$COUNTS_HAS" = "1" ] && [ "$ALLOW_DATA" != "yes" ]; then
    say ""
    say "× 结构需要迁移，但库里已有数据（$COUNTS_TXT）"
    say "  migrate-*.sql 会 DROP 列 branch/commit_sha/biz_version 并重建视图 → 有真实数据时不默认执行。"
    say "  确认无妨再跑：MONITORAGENT_DB_ALLOW_DATA=yes CONFIRM=yes MODE=$MODE bash deploy/deploy_db.sh"
    say "  只想看不动手：MODE=status bash deploy/deploy_db.sh"
    exit 1
  fi
  say "== 迁移：检测到结构漂移（缺列 $DRIFT_COLS／废弃列 $LEGACY_COLS／CHECK 旧版），执行 migrate-*.sql"
  [ "$COUNTS_HAS" = "1" ] && say "   ! 库里已有数据，已获 MONITORAGENT_DB_ALLOW_DATA=yes 放行"
  for f in "${MIGRATE_FILES[@]:-}"; do
    [ -n "$f" ] || continue
    printf '   %-44s' "$f"
    run_sql_file "$URL" "$f" && sql_ok || sql_die "$f 执行失败"
  done
  MIGRATE_RAN=1
  survey "$URL"; compute_drift
  say "   之后：废弃列 $LEGACY_COLS，缺列 $DRIFT_COLS，视图 $([ "$VIEW_OK" = "1" ] && echo 有 || echo 仍缺)"
}

# 顺序很关键：已有"旧版表"时先跑迁移。init-schema.sql 里的索引引用 kernel_branch，
# 旧版 jenkins_builds 没这列 → 先跑建表会直接 ERROR（本机实测）。
if [ "$COL_DRIFT" = "1" ] && [ "$CORE_OK" = "1" ]; then
  say "== 判定：表已存在但是旧版列结构 → 先迁移补列，再跑建表脚本补缺失对象"
  run_migrations
  [ "$NEED_TABLES" = "1" ] && run_base
elif [ "$NEED_TABLES" = "1" ]; then
  run_base
  run_migrations
else
  say "== 结构：$TABLES_HAVE 张表 + 视图都已存在 → 跳过建表脚本（不会重建、不会清空）"
  run_migrations
fi

if [ "$KIND_OK" != "1" ]; then
  # 已有表的 CHECK 不会被 CREATE TABLE 修补；放宽取值本身不丢数据，但要显式放行才动手
  if [ "${MONITORAGENT_DB_REPAIR_CHECK:-no}" = "yes" ]; then
    say "   补 source_kind CHECK（MONITORAGENT_DB_REPAIR_CHECK=yes）：只放宽取值，不改任何行"
    printf '   %-44s' "ALTER source_kind CHECK"
    run_sql_cap "$URL" "ALTER TABLE jenkins_source_snapshots DROP CONSTRAINT jenkins_source_snapshots_source_kind_check;
ALTER TABLE jenkins_source_snapshots ADD CONSTRAINT jenkins_source_snapshots_source_kind_check CHECK (source_kind IN ('metadata','junit','plan','summary','hw_info','sw_info','console','artifact'))" \
      && say OK || sql_die "补约束失败（多半是库里已有 source_kind 取值不在 8 个之内）"
    survey "$URL"
  else
    say "   ! source_kind CHECK 仍不含 console：已有表的约束不会被 CREATE TABLE 修补。"
    say "     要么加 MONITORAGENT_DB_REPAIR_CHECK=yes 让脚本放宽它（只放宽取值，不改行），"
    say "     要么自己按 deploy/init-schema.sql 的 8 取值手动 ALTER 约束。"
  fi
fi

# 结构没修干净就是没部署成功，别报"完成"
if [ "$DRIFT_COLS" != "无" ]; then
  say "× 仍有表缺关键列：$DRIFT_COLS"
  say "  现有 deploy/migrate-*.sql 覆盖不到这些列 → 需要新写一条迁移（或 MIGRATIONS=status 先看清差异）"
  exit 1
fi

# ── 数据层：有数据就不灌 mock ────────────────────────────────────────────────
say "== 演示数据：SEED=$SEED"
if [ "$COUNTS_HAS" = "1" ] && [ "$SEED_OVERRIDE" != "yes" ]; then
  say "   跳过：库里已有数据（$COUNTS_TXT）→ 不写 mock。要强行覆盖再加 SEED_OVERRIDE=yes"
elif [ "$SEED" = "none" ]; then
  say "   跳过：SEED=none（默认）。要灌演示数据用 SEED=auto（空库才灌）或 SEED=full|demo"
else
  PY=".venv/bin/python"; [ -x "$PY" ] || fail "灌演示数据需要 $PY（应用依赖要装好；容器镜像里不含 scripts/）"
  # 保留对象目录坑（本机踩过）：同一台机器上灌第二套库，若不换 DEMO_BLOB_DIR，
  # 会往同一批 builds/<job>/<number>/… 文件上写正文，把另一套演示库的字节数对不上
  if [ -z "${DEMO_BLOB_DIR:-}" ] && { [ "$DB_NAME" != "monitoragent" ] || [ "$DB_PORT" != "5432" ] || [ "$DB_HOST" != "127.0.0.1" ]; }; then
    fail "目标不是默认演示库，但没设 DEMO_BLOB_DIR：保留对象会写进仓库根 var/demo-blobs，覆盖默认演示库的日志正文（本机真踩过）。
   一起给才行：DEMO_BLOB_DIR=var/$DB_NAME-blobs SEED=$SEED CONFIRM=yes MODE=$MODE bash deploy/deploy_db.sh"
  fi
  if [ "$COUNTS_HAS" = "1" ]; then
    say "   ! SEED_OVERRIDE=yes：seed 带 --force，会先删该演示实例下的既有行"
  fi
  case "$SEED" in
    full) DATABASE_URL="$URL" "$PY" scripts/seed_full.py --force || fail "seed_full 失败" ;;
    demo) DATABASE_URL="$URL" "$PY" scripts/seed_demo.py --force || fail "seed_demo 失败" ;;
    auto) DATABASE_URL="$URL" "$PY" scripts/seed_full.py --force || fail "seed_full 失败" ;;
  esac
  # 账号只在 users 空时补：只创建一个默认管理员 adm / admin123；已有账号就不碰
  UC="$(ask "$URL" "SELECT count(*) FROM users")"; UC="${UC:-0}"
  if [ "$UC" = "0" ]; then
    DATABASE_URL="$URL" "$PY" scripts/seed_users.py || fail "seed_users 失败"
    say "   默认管理员已建：adm / admin123（users 原本为空；请登录后尽快改密）"
  else
    say "   users 已有 $UC 行 → 不建默认管理员"
  fi
  say "   保留对象（console / artifact 正文）落在 ${DEMO_BLOB_DIR:-仓库根 var/demo-blobs}（DEMO_BLOB_DIR 可改址）"
fi

# ── 收尾 ─────────────────────────────────────────────────────────────────────
say "== 完成（MODE=$MODE）。库 $(masked_url)"
say "   应用：DATABASE_URL=$(masked_url) bash deploy/start-app.sh（默认监听 0.0.0.0:8767；只给本机用加 APP_HOST=127.0.0.1）"
say "   自检：.venv/bin/python scripts/check_storage.py && .venv/bin/python scripts/smoke_routes.py"
say "   停库：bash deploy/stop-db.sh（彻底清理加 --purge，会删数据卷）"
