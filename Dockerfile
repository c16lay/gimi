# Not built or run in the environment where it was written. Build it once locally before relying on it:
#   docker build -t gimi . && docker run -p 8000:8000 -e GIMI_DATABASE_URL=... gimi
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv
WORKDIR /app

# Dependencies first, so this layer is reused when only the code changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
# Run as a user without root rights.
RUN useradd --system --no-create-home gimi && mkdir /data && chown gimi /data
USER gimi
WORKDIR /data

EXPOSE 8000
CMD ["gimi", "serve", "--host", "0.0.0.0", "--port", "8000"]
