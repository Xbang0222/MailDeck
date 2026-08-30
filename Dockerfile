# syntax=docker/dockerfile:1
#
# 先构建响应式 SPA，再与 Flask 后端一起打包。Node.js 不进入运行镜像。

FROM node:22-bookworm-slim AS frontend
WORKDIR /frontend

COPY ant-design-pro/ ./
ENV HUSKY=0 CI=true
RUN npm ci --ignore-scripts --no-audit --no-fund
ENV NODE_ENV=production
RUN npx max setup && npm run build

FROM python:3.11-slim

WORKDIR /app

ARG BUILD_SHA=unknown
ARG BUILD_BRANCH=unknown
ARG BUILD_TIME=unknown

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    BUILD_SHA=${BUILD_SHA} \
    BUILD_BRANCH=${BUILD_BRANCH} \
    BUILD_TIME=${BUILD_TIME} \
    GUNICORN_WORKERS=1 \
    GUNICORN_THREADS=8 \
    GUNICORN_TIMEOUT=120

COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install -r requirements.txt

COPY . .
COPY --from=frontend /frontend/dist /app/ant-design-pro/dist

RUN mkdir -p /app/data && chmod +x /app/scripts/start-gunicorn.sh

EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python","-c","import urllib.request as u; u.urlopen('http://localhost:5000/healthz', timeout=4).read()"]

CMD ["scripts/start-gunicorn.sh"]
