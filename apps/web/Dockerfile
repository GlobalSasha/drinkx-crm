# Multi-stage Next.js production build (standalone output).
# Node 22 because corepack auto-upgrades to pnpm 11 which requires it
# (older node:20-alpine + pnpm 11 fails with `node:sqlite` builtin missing).
FROM node:22-alpine AS base
RUN corepack enable

# ---- Deps (cache layer) ----
# Версии библиотек — строго из pnpm-lock.yaml. Он лежит в корне репозитория
# (одна рабочая область на корень и apps/web), а контекст этого образа —
# apps/web, поэтому корневые файлы приходят отдельным контекстом `workspace`
# (docker-compose.yml, additional_contexts). Раньше lockfile сюда не попадал,
# `--frozen-lockfile` падал и `|| pnpm install` молча ставил самые свежие
# версии — так выкладка 13.12.2026 упала на только что вышедшем rollup.
# Запасного пути больше нет: lockfile не совпал с package.json — сборка падает.
FROM base AS deps
WORKDIR /ws
COPY --from=workspace package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY package.json apps/web/package.json
RUN pnpm install --frozen-lockfile

# ---- Build ----
FROM base AS builder
COPY --from=deps /ws /ws
WORKDIR /ws/apps/web
COPY . .

# NEXT_PUBLIC_* must be present at build time — Next.js inlines them into the
# client bundle. Runtime env (docker-compose `environment`) is too late: the
# bundle is already shipped with `undefined` baked in and createBrowserClient
# throws on first render.
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_SUPABASE_URL
ARG NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY
ARG NEXT_PUBLIC_SENTRY_DSN
ENV NEXT_TELEMETRY_DISABLED=1 \
    NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL} \
    NEXT_PUBLIC_SUPABASE_URL=${NEXT_PUBLIC_SUPABASE_URL} \
    NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY=${NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY} \
    NEXT_PUBLIC_SENTRY_DSN=${NEXT_PUBLIC_SENTRY_DSN}

RUN pnpm build

# ---- Runner ----
FROM base AS runner
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

RUN addgroup --system --gid 1001 nodejs && \
    adduser --system --uid 1001 nextjs

# Copy standalone build (next.config standalone output). Корень трассировки —
# рабочая область (next.config outputFileTracingRoot), поэтому сервер лежит в
# standalone/apps/web, а общие node_modules — в standalone/node_modules.
COPY --from=builder --chown=nextjs:nodejs /ws/apps/web/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /ws/apps/web/.next/static ./apps/web/.next/static
COPY --from=builder --chown=nextjs:nodejs /ws/apps/web/public ./apps/web/public

# Build-time version stamp — see the note in apps/api/Dockerfile. ARG scope is
# per-stage, so it is re-declared here rather than inherited from the builder.
ARG GIT_SHA=unknown
ENV DRINKX_GIT_SHA=${GIT_SHA}

# Image-level revision — see the note in apps/api/Dockerfile. This is what the
# deploy gate compares; the ENV above is only for convenience inside the app.
LABEL org.opencontainers.image.revision=${GIT_SHA}

USER nextjs
EXPOSE 3000

CMD ["node", "apps/web/server.js"]
