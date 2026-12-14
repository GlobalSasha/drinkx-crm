FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install uv (fast Python package manager)
# Pinned: `latest` let two builds of one commit get different uv versions.
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /usr/local/bin/uv

# Build context is the repo root (see infra/production/docker-compose.yml).
# All source paths are repo-relative; image layout under /app stays the same.

# Install deps first for caching
COPY apps/api/pyproject.toml apps/api/uv.lock* ./
# No fallback: a uv.lock out of step with pyproject.toml must fail the build,
# not silently resolve fresh versions.
RUN uv sync --frozen --no-dev --no-install-project

# Copy source
COPY apps/api/app ./app
COPY apps/api/alembic ./alembic
COPY apps/api/alembic.ini ./
COPY apps/api/scripts ./scripts
COPY apps/api/knowledge ./knowledge

# Lead AI Agent — Sprint 3.1 reads `docs/skills/lead-ai-agent-skill.md`
# and `docs/knowledge/agent/product-foundation.md` from the filesystem
# at process start. Without this COPY the agent runs with an empty
# foundation block and a one-shot `lead_agent.knowledge.repo_root_missing`
# warning — degraded but functional. With it, prompts include the full
# 7k-char product context.
COPY docs ./docs

# Install the project itself now that its source is in place, and forbid `uv run`
# from syncing at start-up. Without UV_NO_SYNC every container start re-created
# the environment: `uv run` adds the dev group back by default, so each restart
# downloaded ruff, mypy and pytest from PyPI (32 of the API's 61 seconds on
# 2026-11-05, which ran out the deploy's health window) and could not start at
# all without network. Everything the app needs is installed here, at build time.
RUN uv sync --frozen --no-dev
ENV UV_NO_SYNC=1

# Build-time version stamp. Read back by infra/production/deploy.sh (via
# `printenv DRINKX_GIT_SHA` inside the running container) and by GET /health,
# to prove the release that is running is the one that was shipped.
#
# Deliberately baked into the image and NOT set as a compose `environment:`
# value: a runtime variable can be attached to a stale image and would make the
# check pass without anything being rebuilt. Declared here, after the COPYs, so
# a new SHA does not invalidate the dependency layer.
ARG GIT_SHA=unknown
ENV DRINKX_GIT_SHA=${GIT_SHA}

# The same revision as an image LABEL. The deploy gate reads THIS, not the
# container's environment: `docker run -e DRINKX_GIT_SHA=...` can override an
# ENV at start-up, so a container's environment proves nothing about which
# image it came from. Labels belong to the image and cannot be set at run time.
LABEL org.opencontainers.image.revision=${GIT_SHA}

EXPOSE 8000

# Run migrations on startup, then boot the API.
# In multi-replica deployments only one replica should run migrations — fine for now (single replica).
# --proxy-headers: trust X-Forwarded-Proto from host nginx, so redirects the
# app builds (e.g. /mcp -> /mcp/) keep https. The port is published on the
# host's 127.0.0.1 only, and nginx reaches the container from the docker
# bridge gateway (not 127.0.0.1), hence "*". Client IP for rate limits is
# still taken from X-Real-IP (app/forms/public_routers.py).
CMD ["sh", "-c", "uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=*"]
