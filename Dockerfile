# syntax=docker/dockerfile:1
FROM python:3.12-slim AS builder
WORKDIR /build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --upgrade pip && pip wheel --no-deps -w /wheels .

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd --system app && useradd --system --gid app --create-home app
WORKDIR /app
COPY --from=builder /wheels /wheels
COPY pyproject.toml README.md ./
RUN pip install --no-cache-dir /wheels/*.whl "uvicorn>=0.30,<1.0" && rm -rf /wheels \
    && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["uvicorn", "observability_otel.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
