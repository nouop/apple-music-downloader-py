# Apple Music Downloader — Docker 镜像（Web Server + CLI）

FROM python:3.12-slim AS builder

WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gpac \
    ffmpeg \
    bento4 \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖
COPY pyproject.toml .
RUN pip install --no-cache-dir poetry && \
    poetry config virtualenvs.create false && \
    poetry install --no-dev --no-interaction --no-ansi

# 复制源码 + 前端
COPY am_downloader/ ./am_downloader/
COPY cmd/ ./cmd/
COPY frontend/ ./frontend/

# 创建下载目录
RUN mkdir -p "AM-DL downloads" "AM-DL-Atmos downloads" "AM-DL-AAC downloads" "AM-DL-MV downloads"

# Web 服务端口
EXPOSE 8000

# 默认启动 Web 服务器
ENTRYPOINT ["python", "-m", "am_downloader.server"]
CMD ["--host", "0.0.0.0", "--port", "8000"]
