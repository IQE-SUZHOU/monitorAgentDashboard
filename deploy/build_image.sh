#!/usr/bin/env bash
# monitorAgentDashboard：只构建镜像 + 推 Harbor，**从不接触集群**（部署是 deploy_image.sh 的事）。
#
# 用法：
#   bash deploy/build_image.sh              # 自动生成 tag，构建并推送
#   PUSH=0 bash deploy/build_image.sh       # 只构建不推送（验证用，Harbor 里不会多出任何东西）
#   TAG=mytag bash deploy/build_image.sh    # 指定 tag（仍拒绝带空格/斜杠的脏值）
#
# tag 形如 <YYYYmmdd-HHMM>-<git短sha>[-dirty]，例 20261223-1530-f9324d31：
#   带时间戳 + git sha ⇒ 每次构建 tag 唯一，绝不复用旧 tag。
#   （同 tag 重推不会让节点上的镜像缓存失效——k8s imagePullPolicy=IfNotPresent 下
#    旧字节不会被换掉，所以 tag 唯一是硬性要求。）
#
# 谁在调这个脚本：
#   * Jenkins 任务 monitorAgentDashboard_build-image（监控 main 分支，有变动就调本脚本）
#   * 人工（与 CI 同一条路径，不会出现两套逻辑漂移）
#
# 产出契约（Jenkins 靠这些机器可读行取结果，别改格式）：
#   ##IMAGE= / ##TAG= / ##DIGEST= / ##GIT_SHA= / ##PUSHED=
#   同一份内容落 deploy/.last_build（gitignored），供 deploy_image.sh 与下游取用。
#
# 凭据来源（优先级）：显式 SECRETS_ENV → 仓库内 deploy/secrets.env → 仓库外
# ~/.secrets/monitoragent.env（600）。Jenkins 干净克隆里没有 gitignored 的
# secrets.env，只认仓库内路径会一路跑到 docker login 才炸，所以第三条不是冗余。
set -euo pipefail
cd "$(dirname "$0")/.."

PUSH="${PUSH:-1}"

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
fi

REGISTRY="${HARBOR_REGISTRY:-172.31.0.3:7777}"
REPO="${IMAGE_REPO:-$REGISTRY/monitoragent/dashboard}"

# ── tag ────────────────────────────────────────────────────────────────
GIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo nogit)$(git diff --quiet 2>/dev/null || echo -dirty)"
if [ -n "${TAG:-}" ]; then
  case "$TAG" in
    *[!A-Za-z0-9._-]*) echo "✗ TAG 含非法字符（只允许字母数字 . _ -）：[$TAG]"; exit 2 ;;
  esac
else
  TAG="$(date +%Y%m%d-%H%M)-${GIT_SHA}"
fi
IMAGE="$REPO:$TAG"

# ── 构建 ────────────────────────────────────────────────────────────────
echo "== 1) 构建镜像 $IMAGE（git=$GIT_SHA）"
docker build \
  --build-arg BUILD_VERSION="$TAG" \
  --build-arg GIT_SHA="$GIT_SHA" \
  -t "$IMAGE" .

# ── 镜像内自检：检的是真正要上线的那份代码和依赖（比宿主环境更算数）──
echo "== 2) 镜像内自检"
docker run --rm --entrypoint python -e HOME=/tmp "$IMAGE" \
  -c "import src.app.main; print('import OK:', src.app.main.app.title)"

# ── 推送 ────────────────────────────────────────────────────────────────
if [ "$PUSH" = "1" ]; then
  : "${HARBOR_USER:?缺少 HARBOR_USER：cp deploy/secrets.env.example deploy/secrets.env，或放 ~/.secrets/monitoragent.env}"
  : "${HARBOR_PASS:?缺少 HARBOR_PASS}"
  echo "== 3) 推送 Harbor（$REGISTRY，账号 $HARBOR_USER）"
  printf '%s' "$HARBOR_PASS" | docker login "$REGISTRY" -u "$HARBOR_USER" --password-stdin >/dev/null
  docker push "$IMAGE"
  PUSHED=1
else
  echo "== 3) PUSH=0 → 不推送（镜像只留在构建机本地）"
  PUSHED=0
fi

# digest 只在真推上去之后才报：containerd 镜像存储下本地构建也有「本地 digest」，
# 没推过就没有追溯意义。
if [ "$PUSHED" = "1" ]; then
  DIGEST="$(docker inspect --format='{{index .RepoDigests 0}}' "$IMAGE" 2>/dev/null || echo 未取到)"
else
  DIGEST="未推送"
fi

# ── 状态落盘 + 机器可读收口 ─────────────────────────────────────────────
STATE="$(dirname "$0")/.last_build"
{
  echo "TAG=$TAG"
  echo "IMAGE=$IMAGE"
  echo "DIGEST=\"$DIGEST\""
  echo "GIT_SHA=$GIT_SHA"
  echo "PUSHED=$PUSHED"
  echo "BUILT_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "$STATE"

echo "##IMAGE=$IMAGE"
echo "##TAG=$TAG"
echo "##DIGEST=$DIGEST"
echo "##GIT_SHA=$GIT_SHA"
echo "##PUSHED=$PUSHED"