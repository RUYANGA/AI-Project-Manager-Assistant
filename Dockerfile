# syntax=docker/dockerfile:1

# ---------------------------------------------------------------- stage 1: build dependencies
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

# Install dependencies into an isolated virtual environment that the runtime stage copies as-is.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
# Build-only tooling (pip, setuptools, wheel) is removed so it is not copied into the final image.
RUN pip install -r requirements.txt \
 && pip uninstall -y pip setuptools wheel

# ---------------------------------------------------------------- stage 2: runtime
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="AI Project Manager Assistant" \
      org.opencontainers.image.description="FastAPI project manager assistant using LLM tool calling"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Unprivileged user with a fixed UID, so file permissions are predictable on mounted volumes.
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --home-dir /app --shell /usr/sbin/nologin app

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=app:app src ./src
COPY --chown=app:app scripts ./scripts

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4)"]

CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
