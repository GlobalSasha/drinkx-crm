# Plan 037: Fix production env forwarding, nginx `/api/` & `/api/mcp` routing, Redis eviction, migration race/drift, Sentry in Celery, and CI/deploy bugs

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**:
> `git diff --stat 79265f4..HEAD -- infra/production/docker-compose.yml infra/production/.env.example infra/production/nginx/crm.drinkx.tech.conf infra/production/deploy.sh infra/production/logs.sh apps/api/Dockerfile apps/api/app/scheduled/celery_app.py apps/api/app/leads/models.py apps/api/scripts/alembic_drift_policy.py apps/api/scripts/check_migrations.py apps/api/alembic/versions/20260909_0058_task_assignee_and_standalone.py apps/api/alembic/versions/20261214_0070_lead_deal_items.py apps/web/middleware.ts apps/web/next.config.mjs .github/workflows/quality.yml package.json apps/web/package.json`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: M
- **Risk**: MED (nginx & live `.env` changes require careful coordination with the prod VPS)
- **Depends on**: none (coordinate nginx `X-Forwarded-Host` with Plan 028)
- **Category**: dx + infra + security + perf
- **Planned at**: commit `79265f4`, 2026-12-14
- **Bugs covered**: `BUG-51`, `BUG-52`, `BUG-53`, `BUG-54`, `BUG-55`, `BUG-56`, `BUG-57`, `BUG-58`

## Why this matters

Eight verified infrastructure, routing, database, and deploy defects cause
silent production misconfigurations and outage risks:
1. (`BUG-51`) **26 `config.py` settings are omitted from `docker-compose.yml` `&api-env`**
   (`BOOTSTRAP_ADMIN_EMAILS`, `AUTOMATION_HTTP_SIGNING_SECRET`, all
   Telegram/Mango/SaluteSpeech keys, `GMAIL_*`, `IMPORT_MAX_UPLOAD_MB`,
   `LEAD_AGENT_AUTO_SUGGESTIONS_ENABLED`, etc.) — setting them in prod `.env`
   has zero effect in containers.
2. (`BUG-52`) Nginx `location /api/ { proxy_pass http://127.0.0.1:8000/; }`
   strips `/api/`, while 9 external-facing routers declare `/api/...`
   (`/api/public/forms`, `/api/inbox`, `/api/webhooks`) and `.env.example` sets
   `API_BASE_URL=https://crm.drinkx.tech` → 404 on public forms, Gmail OAuth
   callback, and Telegram/Mango webhooks; `FormEditor.tsx:825` mixes `/api/api/`
   and `/api/` in the same modal.
3. (`BUG-53`) `/api/mcp` returns Starlette's `307` downgrading `https://` to
   `http://crm.drinkx.tech/mcp/` (dropping `/api` because uvicorn lacks
   `--proxy-headers`), and nginx's 120s `proxy_read_timeout` kills MCP SSE streams.
4. (`BUG-54`) Redis runs with `--maxmemory-policy allkeys-lru` on shared DB 0,
   which can silently evict non-expiring Celery broker queues and
   `ai_budget_month:*` spend caps under memory pressure.
5. (`BUG-55`) `worker` and `beat` start before `api` finishes
   `alembic upgrade head`, risking `UndefinedColumnError` on schema deploys.
6. (`BUG-56`) Sentry is never initialized in `celery_app.py`, so background
   worker/beat exceptions never reach Sentry even when `SENTRY_DSN` is set.
7. (`BUG-57`) ORM-vs-Alembic schema drift (`leads.deal_items` is `JSON` in ORM
   vs `JSONB` in migration `0070` and missing from `alembic_drift_policy.py`;
   `ck_leads_deal_brand`/`ck_leads_commercial_model` missing from `Lead.__table_args__`;
   `alembic check` not run in `check_migrations.py`); missing hot/FK indexes on
   `comment_insight_scans`, `budget_suggestions.lead_id`, `comment_insights.lead_id`,
   and `activities.workspace_id`; `downgrade()` transaction/table-rewrite hazards
   in `0058` and `0070`.
8. (`BUG-58`) `deploy.sh:152,371` runs `docker compose ps` without `--env-file "$ENV_FILE"`
   (swallowing diagnostics on failure) and `logs.sh` hardcodes `.env`; nginx
   `location /karta/` and `/karta-login` drop server security headers via
   `add_header` override and `/503.html` serves `application/octet-stream`;
   `apps/web/middleware.ts` runs Supabase `getUser()` on `/sw.js` & `/icons/*`
   and `/sw.js` has no `Cache-Control: no-cache`; `apps/api/Dockerfile:17` has
   an unpinned `|| uv sync --no-dev` fallback, `quality.yml` uses Node 20 vs
   prod Node 22 and `uv sync` without `--frozen`, and root vs web `packageManager`
   split `pnpm@9.15.0` vs `pnpm@10.18.0`.

## Current state

- `infra/production/docker-compose.yml:48, 78-125, 163-194` — Redis `allkeys-lru`;
  `&api-env` missing 26 keys; `worker`/`beat` depend only on `postgres` and `redis`.
- `infra/production/nginx/crm.drinkx.tech.conf:44-94, 108-135` — `/karta/` and
  `/karta-login` override server `add_header`; `/api/` strips prefix; `/503.html`
  uses `add_header Content-Type` without `default_type`; `location /` does not
  set `X-Forwarded-Host $host`.
- `infra/production/deploy.sh:152, 371` & `infra/production/logs.sh:14` — missing
  `--env-file "$ENV_FILE"`.
- `apps/api/Dockerfile:10, 17, 64` — `uv:latest`, `uv sync --frozen --no-dev || uv sync --no-dev`,
  `uvicorn` without `--proxy-headers`.
- `apps/api/app/scheduled/celery_app.py:27-30` — calls `configure_logging(_s)`
  only, never `init_sentry_if_dsn(_s)`.
- `apps/api/scripts/alembic_drift_policy.py:125-134` & `check_migrations.py:68-139`
  — `("leads", "deal_items")` missing; `alembic check` not executed.
- `apps/web/middleware.ts:10-22, 50` — `updateSession(request)` runs before
  `isPublic` static-file check.
- `.github/workflows/quality.yml:90, 159, 190` — `uv sync` without `--frozen`;
  `node-version: 20`. Root `package.json:15` has `pnpm@9.15.0` vs
  `apps/web/package.json:5` `pnpm@10.18.0`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Release gate tests | `python3 infra/production/tests/test_deploy_release_gate.py && python3 infra/production/tests/test_release_build_context.py && python3 infra/production/tests/test_release_pipeline_wiring.py` | all pass |
| Shell syntax | `bash -n infra/production/deploy.sh infra/production/logs.sh` | exit 0 |
| Compose config check | `POSTGRES_PASSWORD=x docker compose -f infra/production/docker-compose.yml config >/dev/null` | exit 0 |
| Alembic chain + check | `cd apps/api && DATABASE_URL=postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_migrations_test uv run python scripts/check_migrations.py` | exit 0 (CI with PG) |
| Web checks | `pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` | all exit 0 |

## Scope

**In scope**:
- `infra/production/docker-compose.yml`
- `infra/production/.env.example`
- `infra/production/nginx/crm.drinkx.tech.conf`
- `infra/production/deploy.sh`
- `infra/production/logs.sh`
- `apps/api/Dockerfile`
- `apps/api/app/scheduled/celery_app.py`
- `apps/api/app/leads/models.py`
- `apps/api/app/insights/models.py`
- `apps/api/app/activity/models.py`
- `apps/api/scripts/alembic_drift_policy.py`
- `apps/api/scripts/check_migrations.py`
- `apps/api/alembic/versions/20260909_0058_task_assignee_and_standalone.py`
- `apps/api/alembic/versions/20261214_0070_lead_deal_items.py`
- `apps/api/alembic/versions/20261214_0072_hot_query_indexes.py` (new migration)
- `apps/web/middleware.ts`
- `apps/web/next.config.mjs`
- `apps/web/components/forms/FormEditor.tsx` (align curl base URL with `embed_snippet` once nginx rule is finalized)
- `.github/workflows/quality.yml`
- `package.json`
- Tests under `apps/api/tests/` and `infra/production/tests/`

**Out of scope**:
- Live VPS nginx reload (`/etc/nginx/sites-available/crm.drinkx.tech.conf` is NOT
  applied automatically by `deploy.sh` — operator must verify `API_BASE_URL` on
  the server and apply nginx changes manually with `nginx -t && systemctl reload nginx`,
  noted in Maintenance notes)

## Git workflow

- Branch: `fix/037-infra-config-nginx-redis-db-ci`
- Commit message: `G1: проброс env в compose, правки nginx/Redis/Sentry, индексы и проверка миграций`
- Do NOT push or open a PR unless instructed.

## Steps

### Step 1: Forward all missing `config.py` vars in `docker-compose.yml`, fix Redis policy, and eliminate migration race (`BUG-51`, `BUG-54`, `BUG-55`)

1. In `infra/production/docker-compose.yml`:
   - Under `&api-env`, add explicit `${VAR:-<default>}` entries for all 26
     missing `Settings` fields (`BOOTSTRAP_ADMIN_EMAILS`,
     `AUTOMATION_HTTP_SIGNING_SECRET`, `TELEGRAM_BOT_TOKEN`,
     `TELEGRAM_WEBHOOK_SECRET`, `DEFAULT_WORKSPACE_ID`, `MANGO_API_KEY`,
     `MANGO_API_SALT`, `MANGO_API_BASE`, `STT_PROVIDER`, `SALUTE_CLIENT_ID`,
     `SALUTE_CLIENT_SECRET`, `SALUTE_SCOPE`, `GMAIL_SCOPES`,
     `GMAIL_HISTORY_MONTHS`, `GMAIL_SYNC_INTERVAL_MINUTES`,
     `GMAIL_MAX_BODY_CHARS`, `IMPORT_MAX_UPLOAD_MB`,
     `LEAD_AGENT_AUTO_SUGGESTIONS_ENABLED`, `GEMINI_MODEL`, `DEEPSEEK_MODEL`,
     `LOG_LEVEL`, `WORKSPACE_NAME`, `SUPABASE_STORAGE_BUCKET`,
     `AI_MAX_PARALLEL_JOBS`, `AI_MAX_ENRICHMENTS_PER_LEAD_PER_DAY`,
     `FORM_RATE_LIMIT_PER_MINUTE`). Mirror missing keys in
     `infra/production/.env.example`.
   - On `redis` (`:48`): change `--maxmemory-policy allkeys-lru` to
     `--maxmemory-policy noeviction` (and raise `--maxmemory` to `512mb`), and
     in `apps/api/app/scheduled/celery_app.py` add `result_expires=3600` so
     Celery task results never grow Redis unboundedly.
   - On `worker` (`:163-167`) and `beat` (`:190-194`): add
     `api: { condition: service_healthy }` to `depends_on` so migrations run by
     `api` complete before workers boot.

**Verify**:
`POSTGRES_PASSWORD=test docker compose -f infra/production/docker-compose.yml config >/dev/null` → exit 0.

### Step 2: Initialize Sentry in Celery (`BUG-56`) and harden `apps/api/Dockerfile` (`BUG-53a`, `BUG-58d`)

1. In `apps/api/app/scheduled/celery_app.py:27-30`, import and call
   `init_sentry_if_dsn(_s)` right after `configure_logging(_s)`.
2. In `apps/api/Dockerfile`:
   - Pin `ghcr.io/astral-sh/uv:0.6.14` (or current locked version) instead of `:latest`.
   - Line 17: remove `|| uv sync --no-dev` so build fails fast on stale `uv.lock`:
     `RUN uv sync --frozen --no-dev`.
   - Line 64: add `--proxy-headers --forwarded-allow-ips="127.0.0.1"` to `uvicorn`.

**Verify**:
`cd apps/api && python3 -m py_compile app/scheduled/celery_app.py` → exit 0.

### Step 3: Fix `deploy.sh` & `logs.sh` `--env-file` (`BUG-58a`), nginx routing & headers (`BUG-52`, `BUG-53b`, `BUG-58b`)

1. In `infra/production/deploy.sh:152` and `371`, pass `${ENV_FILE:+--env-file "$ENV_FILE"}`
   to `docker compose ... ps`.
2. In `infra/production/logs.sh:13-14`, resolve `ENV_FILE` identically to
   `deploy.sh` (`shared/.env` if present, else `/opt/drinkx-crm/infra/production/.env`,
   else `./.env`).
3. In `infra/production/nginx/crm.drinkx.tech.conf`:
   - Add explicit non-stripping location blocks ahead of `location /api/`:
     - `location /api/public/` → `proxy_pass http://127.0.0.1:8000;`
     - `location /api/webhooks/` → `proxy_pass http://127.0.0.1:8000;`
     - `location = /api/inbox/gmail/callback` → `proxy_pass http://127.0.0.1:8000;`
     - `location = /api/mcp` → `proxy_pass http://127.0.0.1:8000/mcp/;` + `proxy_buffering off;` + `proxy_read_timeout 3600s;`
     - `location /api/mcp/` → `proxy_pass http://127.0.0.1:8000/mcp/;` + `proxy_buffering off;` + `proxy_read_timeout 3600s;`
   - In `location /`, add `proxy_set_header X-Forwarded-Host $host;` (closes `BUG-06a` at proxy layer too).
   - Repeat the 4 security `add_header` directives (or use an `include` snippet)
     inside `location /karta/` and `location = /karta-login` so nginx doesn't
     drop HSTS/`X-Frame-Options`/`nosniff`/`Referrer-Policy`.
   - In `location = /503.html`, replace `add_header Content-Type text/plain;`
     with `default_type "text/plain; charset=utf-8";`.

**Verify**:
`bash -n infra/production/deploy.sh infra/production/logs.sh && python3 infra/production/tests/test_deploy_release_gate.py && python3 infra/production/tests/test_release_pipeline_wiring.py` → exit 0.

### Step 4: Fix ORM-vs-Alembic schema drift, add `alembic check` to CI, add missing hot indexes, and fix downgrade hazards (`BUG-57`)

1. In `apps/api/app/leads/models.py:294-304`, add `CheckConstraint` entries for
   `ck_leads_deal_brand` and `ck_leads_commercial_model` matching migrations
   `0060` and `0056`.
2. In `apps/api/scripts/alembic_drift_policy.py:125-134`, add
   `("leads", "deal_items")` to `_JSONB_AS_JSON_COLUMNS` (or switch
   `Lead.deal_items` in `leads/models.py:166` to `postgresql.JSONB` if all tests
   run on Postgres).
3. Create migration `apps/api/alembic/versions/20261214_0072_hot_query_indexes.py`
   (revision `0072_hot_query_indexes`, `down_revision = "0071_budget_suggestion_quote_at"`)
   creating via `autocommit_block()` (`CREATE INDEX CONCURRENTLY IF NOT EXISTS`):
   - `ix_comment_insight_scans_ws_scanned` on `comment_insight_scans (workspace_id, scanned_at DESC)`
   - `ix_budget_suggestions_lead_status` on `budget_suggestions (lead_id, status, created_at)`
   - `ix_comment_insights_lead_id` on `comment_insights (lead_id)`
   - `ix_activities_standalone_ws` on `activities (workspace_id) WHERE lead_id IS NULL`
   Mirror these indexes on the corresponding ORM models (`insights/models.py`,
   `activity/models.py`).
4. In `apps/api/alembic/versions/20260909_0058_task_assignee_and_standalone.py:84-86`,
   move `autocommit_block()` (`DROP INDEX CONCURRENTLY`) before the destructive
   `DELETE` in `downgrade()`. In `20261214_0070_lead_deal_items.py:61`, add
   `WHERE length(deal_equipment) > 50` to the `downgrade()` `UPDATE`.
5. In `apps/api/scripts/check_migrations.py`, add step 5 running
   `run_alembic("check")` and failing on non-zero exit so future ORM drift is
   caught in CI.

**Verify**:
`cd apps/api && python3 -m py_compile scripts/check_migrations.py scripts/alembic_drift_policy.py app/leads/models.py app/insights/models.py app/activity/models.py alembic/versions/20261214_0072_hot_query_indexes.py` → exit 0.

### Step 5: Skip Supabase Auth in middleware for `/sw.js` & static assets, add `no-cache` for `/sw.js`, and align CI Node/uv/pnpm versions (`BUG-58c`, `BUG-58d`)

1. In `apps/web/middleware.ts`:
   - Update `config.matcher` to also exclude `sw\.js`, `manifest\.webmanifest`,
     and `icons/`, OR short-circuit `/\.[a-z0-9]+$/i.test(pathname)` at the top
     of `middleware()` BEFORE calling `await updateSession(request)` (check
     whether any dotted path needs session cookies — none do, they're static
     files).
2. In `apps/web/next.config.mjs`:
   - Add `async headers()` returning `Cache-Control: no-cache, no-store, must-revalidate`
     for `source: "/sw.js"`.
3. In `.github/workflows/quality.yml`:
   - Lines 90 and 159: change `uv sync` → `uv sync --frozen`.
   - Line 190: change `node-version: 20` → `node-version: 22` (matching
     `apps/web/Dockerfile`).
4. In root `package.json:15`, align `"packageManager": "pnpm@10.18.0"` to match
   `apps/web/package.json:5`.

**Verify**:
`pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` → all exit 0.

## Test plan

- Add `apps/api/tests/test_config_compose_parity.py`: parses
  `infra/production/docker-compose.yml` `&api-env` and asserts every field in
  `app.config.Settings.model_fields` (except dev-only exclusions if any) is
  mapped in `&api-env`.
- Run `infra/production/tests/test_deploy_release_gate.py` (add a scenario
  verifying `fail()` passes `--env-file` to `docker compose ps`).
- Run `uv run python scripts/check_migrations.py` in CI against Postgres 16
  (now including `alembic check` and migration `0072`).
- Add Vitest test for `apps/web/middleware.ts` confirming `/sw.js` does not
  invoke `updateSession`.

## Done criteria

- [ ] `POSTGRES_PASSWORD=test docker compose -f infra/production/docker-compose.yml config >/dev/null` exits 0
- [ ] `bash -n infra/production/deploy.sh infra/production/logs.sh` exits 0
- [ ] `python3 infra/production/tests/test_deploy_release_gate.py && python3 infra/production/tests/test_release_build_context.py && python3 infra/production/tests/test_release_pipeline_wiring.py` exits 0
- [ ] `cd apps/api && uv run pytest -q tests/test_config_compose_parity.py` passes
- [ ] `cd apps/api && uv run python scripts/check_migrations.py` passes in CI (single head `0072_hot_query_indexes`, `alembic check` clean)
- [ ] `pnpm --filter web run typecheck && pnpm --filter web run lint && pnpm --filter web run test && pnpm --filter web run build` exits 0
- [ ] No files outside the in-scope list are modified (`git status`)
- [ ] `plans/README.md` status row for `037` updated

## STOP conditions

Stop and report back if:
- Any in-scope file has drifted from the "Current state" excerpts.
- **CRITICAL BEFORE APPLYING STEP 3 NGINX `/api/public/` CHANGES ON PROD**:
  Confirm what `API_BASE_URL` is currently set to in the live server `.env` and
  what redirect URI is registered in Google Cloud Console for Gmail OAuth
  (`/api/inbox/gmail/callback` vs `/api/api/inbox/gmail/callback`) so live
  forms and Gmail OAuth do not break during cutover.
- `alembic check` reports unexpected legacy drift beyond `leads.deal_items` and
  the two CHECK constraints — inspect and report before modifying
  `alembic_drift_policy.py`.

## Maintenance notes

- Reminder: `infra/production/nginx/crm.drinkx.tech.conf` is a git mirror only;
  after merge, apply changes manually on `77.105.168.227` (`cp` → `nginx -t` →
  `systemctl reload nginx`).
- Keep `test_config_compose_parity.py` green so new `Settings` fields can never
  again be silently dropped in production.
