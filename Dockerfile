# syntax=docker/dockerfile:1
# 宏基建设差旅借款与报销系统 —— 单镜像一键启动（React 构建产物由 FastAPI 托管 + API）

# ---------- 阶段 1：构建 React + TypeScript 前端 ----------
FROM node:22-alpine AS web
WORKDIR /web
# 已配置 npmmirror 镜像（与题目环境一致）；如构建环境可直连官方源可删除此行
RUN npm config set registry https://registry.npmmirror.com
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 阶段 2：FastAPI 后端 + 静态产物 ----------
FROM python:3.12-slim AS api
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
    PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn \
    APP_DB_PATH=/data/app.db
WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
# 前端构建产物放到 FastAPI 默认静态目录 /app/static
COPY --from=web /web/dist ./static

RUN mkdir -p /data
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=8s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5).status==200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
