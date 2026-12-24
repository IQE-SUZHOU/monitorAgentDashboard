#!/usr/bin/env bash
# monitorAgentDashboard：把一个**已经在 Harbor 里的镜像**部署到 k8s，从不构建镜像
# （那是 build_image.sh 的事）。
#
# 部署范围（务必先看）：
#   * 命名空间 monitor-agent，Deployment monitoragent-dashboard，Service NodePort
#     （默认 30105）。不碰其它命名空间/工作负载。
#   * 数据库：infra-database 的共享 postgres，库 monitoragent（独立 role，
#     不与任何现有库混用）。SETUP=1 时幂等建 role/库/表并执行 schema SQL。
#
# 用法（三种模式，最危险的那个不在默认位上）：
#   MODE=status  bash deploy/deploy_image.sh                    # 只看现状（只读）
#   MODE=dry-run IMAGE_TAG=<tag> bash deploy/deploy_image.sh    # 渲染清单 + kubectl diff（只读）
#   MODE=deploy  IMAGE_TAG=<tag> CONFIRM=yes bash deploy/deploy_image.sh   # 真部署
#   MODE=deploy  IMAGE_TAG=<旧 tag> CONFIRM=yes SETUP=0 ...     # 回滚 = 旧 tag 再部署一次（SETUP=0 不碰数据）
#
# 安全闸门：MODE=deploy 必须同时 CONFIRM=yes，否则直接拒绝——给「手滑点 Build」
# 和「自动化误触发」兜底。Jenkins 任务 monitorAgentDashboard_deploy-image 也守这条。
#
# 变量：
#   IMAGE_TAG   要部署的 tag（构建段 ##TAG=）。不给则取 deploy/.last_build（status 模式除外）
#   SETUP       1（默认）= 一并做建 role/库/表、写 Secret；0 = 只换镜像与清单（回滚更保守）
#   CONFIRM     deploy 模式必须为 yes
#   NS / NODE_PORT / UI  一般不用改，默认 monitor-agent / 30105 / http://172.31.0.3:30105
#
# 凭据：deploy/secrets.env 或 ~/.secrets/monitoragent.env
#   （SETUP=1 或建 imagePullSecret 需要 MONITORAGENT_DB_PASSWORD / HARBOR_USER / HARBOR_PASS）
set -euo pipefail
cd "$(dirname "$0")/.."

NS="${NS:-monitor-agent}"
MODE="${MODE:-status}"
SETUP="${SETUP:-1}"
DEPLOY_NAME="monitoragent-dashboard"
APP_LABEL="app=monitoragent-dashboard"
PORT=8767
NODE_PORT="${NODE_PORT:-30105}"
UI="${UI:-http://172.31.0.3:${NODE_PORT}}"
# 共享 postgres（infra-database 命名空间；jsd 上直连只能走 ClusterIP 10.96.75.0）
PG_NS="infra-database"
PG_DEPLOY="postgres"
PG_DB="monitoragent"
PG_ROLE="monitoragent"
PG_CLUSTER_HOST="postgres.infra-database.svc.cluster.local"
SCHEMA_FILES="deploy/init-schema.sql deploy/init-extra.sql deploy/migrate-20261222-kernel-fields.sql"

case "$MODE" in
  status|dry-run|deploy) ;;
  *) echo "✗ MODE 只支持 status / dry-run / deploy（收到：$MODE）"; exit 2 ;;
esac
if [ "$MODE" = "deploy" ] && [ "${CONFIRM:-}" != "yes" ]; then
  echo "✗ MODE=deploy 但 CONFIRM 不是 yes —— 已拒绝，集群一个字节都没动。"
  echo "  确认要上线就 CONFIRM=yes 重跑；只想看会改什么就 MODE=dry-run。"
  exit 2
fi

# ── 凭据 ────────────────────────────────────────────────────────────────
SECRETS_ENV="${SECRETS_ENV:-}"
if [ -z "$SECRETS_ENV" ]; then
  for _cand in deploy/secrets.env "$HOME/.secrets/monitoragent.env"; do
    [ -f "$_cand" ] && { SECRETS_ENV="$_cand"; break; }
  done
fi
if [ -n "${SECRETS_ENV:-}" ] && [ -f "$SECRETS_ENV" ]; then
  set -a; . "$SECRETS_ENV"; set +a
  echo "== 0) 已载入凭据 $SECRETS_ENV"
elif [ "$MODE" != "status" ]; then
  echo "✗ 没找到凭据文件：deploy/secrets.env（本机克隆）与 ~/.secrets/monitoragent.env 都不存在"
  echo "  做法：cp deploy/secrets.env.example deploy/secrets.env 填真实值（或放 ~/.secrets/monitoragent.env）"
  exit 1
fi

REGISTRY="${HARBOR_REGISTRY:-172.31.0.3:7777}"
REPO="${IMAGE_REPO:-$REGISTRY/monitoragent/dashboard}"

# ── 解析 IMAGE_TAG ──────────────────────────────────────────────────────
IMAGE_TAG="${IMAGE_TAG:-}"
if [ "$MODE" != "status" ] && [ -z "$IMAGE_TAG" ]; then
  if [ -f deploy/.last_build ]; then
    # shellcheck disable=SC1091
    . deploy/.last_build
    IMAGE_TAG="${TAG:-}"
    echo "   未给 IMAGE_TAG，取 deploy/.last_build：$IMAGE_TAG"
  fi
fi
if [ "$MODE" != "status" ]; then
  [ -n "$IMAGE_TAG" ] || { echo "✗ 没有 IMAGE_TAG（构建段的 ##TAG=，或先跑 build_image.sh 生成 .last_build）"; exit 2; }
  case "$IMAGE_TAG" in *[!A-Za-z0-9._-]*) echo "✗ IMAGE_TAG 含非法字符：[$IMAGE_TAG]"; exit 2 ;; esac
  IMAGE="$REPO:$IMAGE_TAG"
fi

# psql 走 kubectl exec 进共享 postgres pod（本地 socket trust，免宿主装 psql）
pg_admin() { kubectl -n "$PG_NS" exec -i "deploy/$PG_DEPLOY" -- psql -U postgres -v ON_ERROR_STOP=1 "$@"; }
pg_app()   { kubectl -n "$PG_NS" exec -i "deploy/$PG_DEPLOY" -- psql -U "$PG_ROLE" -d "$PG_DB" -v ON_ERROR_STOP=1 "$@"; }

# ── status：只看现状 ────────────────────────────────────────────────────
if [ "$MODE" = "status" ]; then
  echo "== k8s 现状（$NS）"
  if kubectl get ns "$NS" -o name >/dev/null 2>&1; then
    kubectl -n "$NS" get deploy,svc,pods -l "$APP_LABEL" -o wide 2>/dev/null || true
    echo "-- 当前镜像（回滚锚点看这里，别只看 tag，tag 内容可被覆盖）"
    kubectl -n "$NS" get deploy "$DEPLOY_NAME" \
      -o jsonpath='{range .spec.template.spec.containers[*]}{.name}={.image}{"\n"}{end}' 2>/dev/null || true
    kubectl -n "$NS" get pods -l "$APP_LABEL" \
      -o jsonpath='{range .items[*]}{.metadata.name}{"  imageID="}{.status.containerStatuses[0].imageID}{"  ready="}{.status.containerStatuses[0].ready}{"\n"}{end}' 2>/dev/null || true
  else
    echo "   命名空间 $NS 还不存在（首次部署前正常）"
  fi
  echo "== Harbor 现有 tag（monitoragent/dashboard）"
  curl -s -g --noproxy '*' -m 10 \
       ${HARBOR_USER:+-u "$HARBOR_USER:$HARBOR_PASS"} \
       "$REGISTRY/v2/monitoragent/dashboard/tags/list" || echo "   （查不到：未配凭据或仓库还没有镜像）"
  echo
  [ -f deploy/.last_build ] && { echo "== 最近一次构建（deploy/.last_build）"; cat deploy/.last_build; }
  exit 0
fi

# ── 镜像存在性校验（Harbor 端说了算）────────────────────────────────────
: "${HARBOR_USER:?缺 HARBOR_USER（imagePullSecret 也要用）}"
: "${HARBOR_PASS:?缺 HARBOR_PASS}"
echo "== 1) 校验镜像在 Harbor：$IMAGE"
CODE=$(curl -s -g --noproxy '*' -m 15 -o /dev/null -w '%{http_code}' \
  -u "$HARBOR_USER:$HARBOR_PASS" \
  -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.v2+json, application/vnd.docker.distribution.manifest.list.v2+json' \
  "$REGISTRY/v2/monitoragent/dashboard/manifests/$IMAGE_TAG")
if [ "$CODE" != "200" ]; then
  echo "✗ Harbor 里没有 $IMAGE（HTTP $CODE）—— 先跑 build_image.sh 推送，或核对 tag"
  exit 1
fi
echo "   镜像在 Harbor，继续"

# ── SETUP：建库建表 + Secret（幂等）─────────────────────────────────────
if [ "$SETUP" = "1" ]; then
  echo "== 2) 数据库准备（$PG_NS/$PG_DEPLOY，库 $PG_DB，幂等）"
  : "${MONITORAGENT_DB_PASSWORD:?SETUP=1 需要 MONITORAGENT_DB_PASSWORD（monitoragent role 的口令）}"
  if [ "$(pg_admin -tAc "SELECT 1 FROM pg_roles WHERE rolname='$PG_ROLE'")" != "1" ]; then
    pg_admin -c "CREATE ROLE $PG_ROLE LOGIN PASSWORD '$MONITORAGENT_DB_PASSWORD'"
    echo "   已创建 role $PG_ROLE"
  else
    echo "   role $PG_ROLE 已存在"
  fi
  if [ "$(pg_admin -tAc "SELECT 1 FROM pg_database WHERE datname='$PG_DB'")" != "1" ]; then
    pg_admin -c "CREATE DATABASE $PG_DB OWNER $PG_ROLE"
    echo "   已创建库 $PG_DB"
  else
    echo "   库 $PG_DB 已存在"
  fi
  for f in $SCHEMA_FILES; do
    if [ -f "$f" ]; then
      pg_app < "$f" >/dev/null
      echo "   已执行 $f（幂等）"
    else
      echo "   ! 跳过 $f（文件不存在）"
    fi
  done
  TBL=$(pg_app -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
  echo "   当前 public 表/视图数：$TBL"
else
  echo "== 2) SETUP=0 → 跳过建库建表与 Secret（只换镜像与清单）"
fi

# ── 命名空间与 Secret ───────────────────────────────────────────────────
echo "== 3) 命名空间与 Secret（$NS）"
kubectl get ns "$NS" -o name >/dev/null 2>&1 || kubectl apply -f deploy/k8s/10-namespace.yaml
if [ "$SETUP" = "1" ]; then
  kubectl -n "$NS" create secret generic monitoragent-db \
    --from-literal=DATABASE_URL="postgresql://$PG_ROLE:$MONITORAGENT_DB_PASSWORD@$PG_CLUSTER_HOST:5432/$PG_DB" \
    --dry-run=client -o yaml | kubectl apply -f -
fi
kubectl -n "$NS" create secret docker-registry harbor-pull \
  --docker-server="$REGISTRY" \
  --docker-username="$HARBOR_USER" \
  --docker-password="$HARBOR_PASS" \
  --dry-run=client -o yaml | kubectl apply -f -
echo "   Secret 就绪（monitoragent-db / harbor-pull）"

# ── 渲染清单 ────────────────────────────────────────────────────────────
render_manifest() {
  sed -e "s#__IMAGE__#$IMAGE#g" -e "s#__NODE_PORT__#$NODE_PORT#g" deploy/k8s/20-dashboard.yaml
}
[ -f deploy/k8s/20-dashboard.yaml ] || { echo "✗ 缺 deploy/k8s/20-dashboard.yaml"; exit 2; }

if [ "$MODE" = "dry-run" ]; then
  echo "== 4) dry-run：渲染清单 + kubectl diff（只读，不改集群）"
  render_manifest | kubectl diff -f - || true   # diff 有差异退 1，属正常诊断输出
  echo "   （上方即本次将发生的变更；确认无误后 MODE=deploy CONFIRM=yes 重跑）"
  exit 0
fi

# ── deploy：apply + 盯 rollout ──────────────────────────────────────────
echo "== 4) 部署前锚点（回滚用）"
kubectl -n "$NS" get deploy "$DEPLOY_NAME" \
  -o jsonpath='{range .spec.template.spec.containers[*]}{.name}={.image}{"\n"}{end}' 2>/dev/null || echo "   （首次部署，无旧锚点）"

echo "== 5) apply + rollout（$IMAGE）"
render_manifest | kubectl apply -f -
if ! kubectl -n "$NS" rollout status "deploy/$DEPLOY_NAME" --timeout=300s; then
  echo "✗ rollout 300s 没完成。排查："
  kubectl -n "$NS" get pods -l "$APP_LABEL" || true
  kubectl -n "$NS" describe pods -l "$APP_LABEL" 2>/dev/null | tail -25 || true
  kubectl -n "$NS" logs "deploy/$DEPLOY_NAME" --tail=20 2>/dev/null || true
  echo "回滚：MODE=deploy CONFIRM=yes SETUP=0 IMAGE_TAG=<上面锚点里的旧 tag> 重跑"
  exit 1
fi

# ── 验收：Pod Ready ≠ 验收，证明「起来了 + 库通了」──────────────────────
echo "== 6) 验收"
OK=0
for i in $(seq 1 30); do
  BODY=$(curl -s --noproxy '*' -m 5 "$UI/healthz" || true)
  echo "[$i] healthz: ${BODY:-（连不上）}"
  if echo "$BODY" | grep -Eq '"ok":[[:space:]]*true'; then OK=1; break; fi
  sleep 5
done
if [ "$OK" != "1" ]; then
  echo "✗ /healthz 30 次还没 ok（约 2.5 分钟）。排查："
  kubectl -n "$NS" get pods -l "$APP_LABEL" || true
  kubectl -n "$NS" describe pods -l "$APP_LABEL" | tail -30 || true
  kubectl -n "$NS" logs "deploy/$DEPLOY_NAME" --tail=30 || true
  echo "回滚：MODE=deploy CONFIRM=yes SETUP=0 IMAGE_TAG=<上面锚点里的旧 tag> 重跑"
  exit 1
fi
TB=$(pg_app -tAc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'" 2>/dev/null || echo "?")
echo "   /healthz ok；public 表/视图数 $TB（应 ≥ 15）"
echo "   UI: $UI/（默认管理员 adm / admin123，首次登录后请尽快修改密码）"
echo "##IMAGE=$IMAGE"
echo "##DEPLOYED=1"