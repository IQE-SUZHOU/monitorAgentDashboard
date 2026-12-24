# monitorAgentDashboard — FastAPI + Jinja2 服务端渲染看板
#
# 目录结构契约（勿破坏）：src/app/main.py 里 BASE = parents[2]（工程根），
# templates/static 都在 src/ 下，所以镜像必须保留工程布局（/app/src/...），
# 运行时工作目录 /app，入口 uvicorn src.app.main:app。
FROM python:3.12-slim

ARG BUILD_VERSION=dev
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.title="monitorAgentDashboard" \
      org.opencontainers.image.version="${BUILD_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}"

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src

# 非 root 运行（uid 10001，与 k8s securityContext 对应，别改单边）
RUN useradd -u 10001 -m appuser
USER 10001

EXPOSE 8767
# 访问日志由应用中间件统一输出（monitoragent.access），关闭 uvicorn 自带 access log 避免重复
CMD ["uvicorn", "src.app.main:app", "--host", "0.0.0.0", "--port", "8767", "--no-access-log"]