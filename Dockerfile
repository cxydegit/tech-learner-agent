FROM python:3.12-slim

ARG GIT_COMMIT=unknown
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    GIT_COMMIT=${GIT_COMMIT} \
    TZ=Asia/Shanghai \
    DATA_DIR=/data \
    WEB_HOST=0.0.0.0 \
    WEB_PORT=8000

# libgomp1: onnxruntime（chromadb 依赖）需要；curl: 容器 HEALTHCHECK 用
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 依赖层：只有 requirements.txt 变化才重装依赖（含全部传递依赖的钉版）。
# 改代码不会再触发这一层，重建从 ~20 分钟降到秒级。与 pyproject.toml 的
# dependencies 保持同步——新增运行依赖时两处都要改。
COPY pyproject.toml README.md requirements.txt ./
RUN pip install --no-cache-dir -i https://mirrors.aliyun.com/pypi/simple/ \
        --no-deps -r requirements.txt

# 源码层：--no-build-isolation 用上一层的 setuptools 构建本包，全程不联网。
COPY src ./src
RUN pip install --no-cache-dir --no-build-isolation --no-deps \
        -i https://mirrors.aliyun.com/pypi/simple/ .

RUN useradd --create-home --uid 10001 app \
    && mkdir -p /data \
    && chown -R app:app /data
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/healthz || exit 1

CMD ["tech-learner-web"]
