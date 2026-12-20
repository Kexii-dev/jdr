FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build -- --outDir /static

FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY --from=web /static ./src/jdr/static
RUN uv sync --frozen --no-dev
# Voix française du MJ (Piper), téléchargée une fois à la construction.
RUN uv run --no-sync python -m piper_tts.download_voices fr_FR-tom-medium --data-dir /app/voices

EXPOSE 8000 8443
CMD ["uv", "run", "--no-sync", "python", "-m", "jdr.serve"]
