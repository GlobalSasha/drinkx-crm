# CLAUDE.md — DrinkX Smart AI CRM

Context for any Claude session in this repo. Read first before doing anything.

## What this is

Production build of **Smart AI CRM for DrinkX** — B2B CRM that sells smart coffee stations
to retail / HoReCa / QSR / gas stations. Takes over from a clickable HTML prototype that
lives separately at `~/Desktop/crm-prototype/` and is deployed to
https://globalsasha.github.io/drinkx-crm-prototype/.

Single source of truth for product decisions: **`docs/PRD-v2.0.md`** (consolidated PRD,
988 lines, covers IA, all screens, AI architecture, data model, phases).

Single source of truth for execution: **`docs/brain/`** — start with
`00_CURRENT_STATE.md` for where the codebase is, then `04_NEXT_SPRINT.md` for
what to do next. (The old root-level `AUTOPILOT.md` has been archived to
`docs/brain/AUTOPILOT_ARCHIVE_sprint1.md`.)

## How to operate in this repo

1. Read `docs/brain/00_CURRENT_STATE.md` for current state, then
   `docs/brain/04_NEXT_SPRINT.md` for what to do next.
2. Find the first `- [ ]` item under the current sprint
3. Do that one item. Keep changes surgical
4. Tick the checkbox in `docs/brain/04_NEXT_SPRINT.md` when done
5. Commit with a clear message — one logical change per commit
6. If you uncover scope creep, write a new item into `04_NEXT_SPRINT.md`
   instead of expanding the current one

## Codebase shape

```
apps/
  web/         # Next.js 15 (App Router) — frontend
  api/         # FastAPI — backend, package-per-domain (NOT layered)
infra/
  docker/      # docker-compose for local dev (Postgres + Redis)
  supabase/    # SQL migrations
docs/
  PRD-v2.0.md          # consolidated product spec
  brain/
    00_CURRENT_STATE.md  # snapshot of where the codebase is
    04_NEXT_SPRINT.md    # current sprint spec + checkboxes
CLAUDE.md      # this file
```

## Backend conventions (apps/api)

- Python 3.12+, async-first
- Package-per-domain — every domain gets `models.py`, `schemas.py`, `repositories.py`,
  `services.py`, `tasks.py` (Celery), `routers.py`, `events.py`
- Domains: `auth, leads, pipelines, contacts, inbox, enrichment, automation,
  assignment, activity, followups, quote, template, forms, knowledge, notifications,
  import_export, scheduled, projects, common`
- Long AI tasks NEVER block REST. POST creates a job entity, returns 202, Celery
  worker fills it; client subscribes via WebSocket
- Pydantic schemas for AI outputs use `Optional` + defaults — never raise on missing
  fields. See PRD §7.2 for the canonical `ResearchOutput` example
- Stage transitions go through `app/automation/stage_change.py` (pre/post hooks)
- База лидов: выборка описывается одним `LeadSelection`
  (`app/leads/selection.py`), им пользуются список, счётчики, экспорт и
  выдача «по фильтру». Отбор и порядок — в базе. Подробности:
  `docs/LEAD_POOL_SELECTION.md`
- Списки задач (`/tasks`, `/me/tasks`, `/leads/{id}/tasks`) — один контракт:
  отбор и сортировка в базе до среза, курсорная страница, счётчики по всей
  выборке. Порядок и причины: `docs/TASK_LISTS.md`

## Frontend conventions (apps/web)

- Next.js 15, App Router, TypeScript strict
- shadcn/ui + Tailwind, Zustand for client state, TanStack Query for server state
- Apple system fonts for service-grade screens; **taste-soft variant** uses
  Plus Jakarta Sans + JetBrains Mono with double-bezel cards (see prototype
  `index-soft-full.html` for the pattern)
- Mobile-first responsive — desktop-only is not acceptable
- Маршруты — по `apps/web/app/(app)/`, а не по плану IA: `/today`, `/triage`,
  `/incoming`, `/pipeline`, `/projects`, `/leads/[id]`, `/leads-pool`, `/forecast`, `/tasks`,
  `/team`, `/companies`, `/client-folders`, `/automations`, `/forms`, `/knowledge`, `/audit`,
  `/guide`, `/settings`. Маршрутов `/inbox`, `/segments`, `/onboarding` нет
- `/kp` и `/dealer-matrix` — разделы CRM с меню, внутри фрейм: готовые
  `app/embed/kp/kp.html` и `app/embed/dealer-matrix/dealer-matrix.html` отдают
  `route.ts` рядом с ними, вне `(app)`. В `public/` не класть — путь с расширением открыт без входа.
  Маршрут сам спрашивает у API `/auth/me`: middleware знает только про вход
  через Google, а приглашён ли человек в CRM — только бэкенд. Любой новый
  маршрут вне `(app)` обязан делать так же.
  Файл собирается в репозитории `drinkx-sales-configurator`, здесь не правится
- Контракты выборок и списков описаны не здесь: база лидов —
  `docs/LEAD_POOL_SELECTION.md`, задачи — `docs/TASK_LISTS.md`,
  папки клиентов на Google Диске — `docs/GOOGLE_DRIVE.md`

## Anti-patterns — do NOT introduce

1. Sync REST for long AI tasks
2. LLM with raw SQL access (only whitelisted views)
3. Multi-agent for the sake of it
4. AI auto-actions without human-in-the-loop
5. Metadata-driven DSL for everything (only fields/forms/navigation)
6. Monolithic `cron/` scripts (use Celery beat with explicit registry)
7. Output schemas without fallback defaults

## External services and accounts

| Service | Used for | How to get creds |
|---|---|---|
| Supabase | Auth + Storage (lead files) only, **not** the app DB | env: `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_JWT_SECRET` |
| Postgres 16 | App DB — own container on the prod server | env: `DATABASE_URL` (compose builds it from `POSTGRES_*`) |
| Redis 7 | Celery broker + result backend — own container on the prod server | env: `REDIS_URL` |
| MiMo | Primary LLM (chain `mimo → anthropic → gemini → deepseek`, `LLM_FALLBACK_CHAIN`) | env: `MIMO_API_KEY` |
| Anthropic / Gemini / DeepSeek | LLM fallbacks | env: `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY` |
| OpenAI | Audio transcription (Whisper) for lead files | env: `OPENAI_API_KEY` |
| Brave Search | Web research | env: `BRAVE_API_KEY` |
| HH.ru | Vacancies signal | public, no key |
| Apify | (Phase 1.5+) scrapers | env: `APIFY_TOKEN` |
| Google OAuth | Sign-in | env: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| Sentry | Errors | env: `SENTRY_DSN` |
| Web Push | Уведомления на телефон при закрытой CRM | env: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT`; пара ключей — `python -m app.notifications.push keys`; пустые ключи = выключено |

Локально фронтенд читает `apps/web/.env.local` (конвенция Next.js), а API —
`apps/api/.env`: `pydantic-settings` подхватывает файл ровно с этим именем
(`app/config.py`), и `.env.local` рядом с ним молча не читается — настройки
тогда остаются дефолтными, без единого предупреждения. Production env vars
live on the bare-metal server in `/opt/drinkx-crm/infra/production/.env`
(`shared/.env` пока нет — см. «Deployment» ниже) and in GitHub Actions
secrets — see `infra/production/`. NEVER commit real keys.

## Deployment

Production runs on a bare-metal server (`crm.drinkx.tech` / `77.105.168.227`),
NOT Vercel/Railway. Earlier docs reflected the original plan — this section
is the canonical truth.

- **Trigger**: every push to `main` fires `.github/workflows/deploy.yml` (job
  «Deploy to crm.drinkx.tech»), after the mandatory checks in `quality.yml` pass
  on that exact commit. The workflow ships a `git archive` of the commit to the
  server, unpacks it into a clean `/opt/drinkx-crm/releases/<sha>/`, and runs
  `infra/production/deploy.sh` from there — `docker compose build` of `web`,
  `api`, `worker`, `beat`, health checks, then a check that the running
  containers came from the images this build produced. The server never talks
  to GitHub and nothing is `git pull`ed there. Secrets live outside every
  release tree: `deploy.sh` takes `/opt/drinkx-crm/shared/.env` if it exists,
  else `/opt/drinkx-crm/infra/production/.env`. Today the server has no
  `shared/` folder, so production reads `infra/production/.env`. Details and
  rollback: `infra/production/RELEASE_GATE.md`.
- **Frontend (`apps/web`)**: Next.js 15 inside the `web` container; built via
  `pnpm build` during `docker compose build`.
- **Backend (`apps/api`)**: FastAPI in `api`; Celery worker in `worker`;
  Celery beat in `beat`. All three share the same image.
- **DB**: Postgres in the `drinkx-postgres-1` container on the same
  server (Supabase is used only for Auth and file Storage).
- **Backups**: `infra/production/backup-db.sh` — daily `pg_dump` at
  03:15 UTC (cron, set up once with `backup-db.sh install`) into
  `/opt/drinkx-crm/backups`, last 14 days kept. Same disk as the DB —
  not an off-site copy.
- **Redis**: Redis 7 in the `drinkx-redis-1` container on the same server
  (Celery broker + result backend).
- **Logs / errors**: `docker compose logs <service>` on the server; Sentry
  captures runtime errors (`SENTRY_DSN`).

If a deploy fails, check `gh run list --workflow "Deploy to crm.drinkx.tech"`
and pull the failed step's logs via `gh run view <id> --log-failed`.

## Pre-PR checklist

`tsc --noEmit` is **not enough** for `apps/web` — Next.js 15 build-time checks
(typed routes, Suspense boundaries around `useSearchParams`, RSC import
constraints) only fire during `next build`. Three deploys in May 2026 were
killed by errors that `tsc` happily passed. Before opening a frontend PR:

1. `npm run typecheck` (catches the obvious TS errors)
2. `npm run lint`
3. `pnpm build` from `apps/web` — **mandatory** when the PR adds/edits any
   `<Link href={...}>` with a non-literal href, calls `useSearchParams`,
   `useRouter`, or otherwise touches App-Router routing semantics.

For backend changes: `python -m py_compile` on touched modules + `pytest`
(at minimum collection: `pytest --collect-only`).

## Руководство `/guide` — в том же PR, что и фича

Менеджеры и руководители учатся по `/guide` (crm.drinkx.tech/guide), поэтому он
обязан совпадать с продуктом. Любой PR, который добавляет, убирает или
переименовывает то, что видит пользователь (экран, пункт меню, кнопку, вкладку,
поле, правило подсчёта, права роли), в том же PR правит:

1. `apps/web/lib/releases.ts` — запись в «Что нового»: в начало массива, если
   это самый свежий релиз, иначе по дате. Пишем простым языком, что изменилось
   и где это найти.
2. `apps/web/app/(app)/guide/page.tsx` — раздел, где фича описана: в версии
   менеджера, руководителя или в обеих. Новый экран — новый `<Section>` и пункт
   `TOC`. Удалённую фичу из текста убираем, а не оставляем «на потом».

Текст сверяем с живым компонентом: подписи кнопок и вкладок — дословно. Чисто
технический PR (рефакторинг, инфраструктура, тесты) гайд не трогает — тогда в
описании PR пишем «гайд не меняется». Подробности:
`docs/brain/06_OPERATING_PROTOCOL.md` → «Manager-facing docs».
Проверка «Guide check» (`.github/workflows/guide-check.yml`) краснеет, если PR
меняет `apps/web/app` или `apps/web/components`, а гайд — нет. Выкладку она не
блокирует; снимается обновлением гайда или галочкой «Гайд не меняется».

## When you finish a unit of work

1. Tick the checkbox in `docs/brain/04_NEXT_SPRINT.md`
   — and if users see the change, update `/guide` + «Что нового» in the same PR
     (section above)
2. Commit with a one-line summary that mentions the sprint gate (e.g. `G1`, `G2`)
3. If tests pass, push
4. If you blocked on something (env var, account, decision), write a `> [BLOCKED]`
   note under the item describing what you need from the human

## Useful URLs

- Prototype (live): https://globalsasha.github.io/drinkx-crm-prototype/
- Prototype repo: https://github.com/GlobalSasha/drinkx-crm-prototype
- Production repo: TBD
- PRD: `docs/PRD-v2.0.md`
- Source data: `~/Downloads/drinkx-client-map-v0.5-linkedin-industry-enriched/`

## Design & UI Rules
- Always follow anthropic/frontend-design skill for any UI work
- Use vercel-labs/agent-skills rules for React and Next.js components
- Spacing scale: 4-8-12-16-24-32px only, no arbitrary values
- No Inter, Roboto, or Arial fonts

## Installing skills

Repo-local skills live in `.agents/skills/<name>/` (the real files) and are
exposed to Claude via a symlink in `.claude/skills/<name>` →
`../../.agents/skills/<name>`. `skills-lock.json` (repo root) tracks each
skill's GitHub source and a sha256 of its `SKILL.md`.

To add a skill from a GitHub repo (e.g. `owner/repo` with `skills/<name>/SKILL.md`):

1. Download the skill dir into `.agents/skills/<name>/` — include `SKILL.md`
   and any `references/` the skill reads at runtime.
2. Symlink it: `ln -sf ../../.agents/skills/<name> .claude/skills/<name>`
3. Add an alphabetically-sorted entry to `skills-lock.json`:
   `{ "source": "owner/repo", "sourceType": "github",
      "skillPath": "skills/<name>/SKILL.md",
      "computedHash": "<sha256 of SKILL.md>" }`

The skill then appears in the Skill tool list and is invocable as `/<name>`.
