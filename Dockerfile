FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Optional Playwright Chromium installation (off by default to keep image lean)
ARG INSTALL_PLAYWRIGHT=false

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt \
    && if [ "$INSTALL_PLAYWRIGHT" = "true" ]; then python -m playwright install --with-deps chromium; fi

COPY . .

# Create runtime directories and run as non-root user
RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/uploads/cvs /app/logs /app/credentials \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request, os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/api/health', timeout=4)" || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
