FROM python:3.13-slim

# 保持与已验收的 Python 3.13 环境一致。
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app/backend

# 使用独立的统一部署依赖清单，不再依赖各阶段文件名。
COPY requirements-deploy.txt ./
RUN python -m pip install --no-cache-dir -r requirements-deploy.txt

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

# API、MCP 和迁移服务共用同一构建定义，由 Compose 指定各自启动命令。
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
