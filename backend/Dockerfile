FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

RUN pip install --no-cache-dir "uv>=0.8,<1.0"

# DejaVu Sans carries full Cyrillic/Ukrainian coverage; the chart renderer
# loads it explicitly so Ukrainian labels never fall back to tofu boxes.
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Install runtime dependencies first so source edits do not invalidate this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY scripts ./scripts
COPY docker-entrypoint.sh ./docker-entrypoint.sh

RUN python -c "from pathlib import Path; path = Path('/app/docker-entrypoint.sh'); path.write_bytes(path.read_bytes().replace(b'\r\n', b'\n'))" \
    && uv sync --frozen --no-dev \
    && chmod +x /app/docker-entrypoint.sh \
    && groupadd --system voltpulse \
    && useradd --system --gid voltpulse --create-home voltpulse \
    && chown -R voltpulse:voltpulse /app

USER voltpulse

EXPOSE 8000

ENTRYPOINT ["/app/docker-entrypoint.sh"]
