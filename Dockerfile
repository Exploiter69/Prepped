# Prepped — College Computer Lab / On-Premises LAN Container
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PREPPED_DATA_DIR=/data \
    PREPPED_PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        espeak-ng \
        curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 prepped
WORKDIR /app

COPY pyproject.toml README.md ./
COPY prepped/ ./prepped/
COPY static/ ./static/
COPY curriculum/ ./curriculum/
COPY content/ ./content/
COPY scenarios/ ./scenarios/
COPY scripts/ ./scripts/

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -e ".[voice-cloud]" \
    && mkdir -p /data /app/models \
    && chown -R prepped:prepped /app /data

USER prepped
VOLUME ["/data", "/app/models"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

CMD ["python", "-m", "uvicorn", "prepped.main:app", "--host", "0.0.0.0", "--port", "8000"]
