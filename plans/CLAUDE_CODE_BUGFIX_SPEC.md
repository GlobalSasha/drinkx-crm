# DrinkX CRM — Unified Bug & Security Remediation Specification for Claude Code

- **Repository**: `GlobalSasha/drinkx-crm` (`apps/api` FastAPI + SQLAlchemy 2 async + Postgres 16 + Redis 7 + Celery; `apps/web` Next.js 15 App Router + React 19 + TypeScript strict + TanStack Query v5 + Zustand)
- **Baseline Commit**: `79265f4` (2026-12-14, Alembic head `0071_budget_suggestion_quote_at`)
- **Total Verified Findings**: **58 bugs & security vulnerabilities** (`BUG-01` through `BUG-58`), organized into **10 PR-sized Tracks (`T1`–`T10`)** mirroring `plans/028-*.md` through `plans/037-*.md`.
- **Verification Standard**: Every finding below was directly inspected and confirmed in source files at commit `79265f4`. No speculative findings are included.

---

## 1. Execution Protocol for Claude Code

Read this section carefully before editing any file.

### 1.1 Hard Operating Rules

1. **Drift check first.** Before starting any track, run:
   ```bash
   git rev-parse --short HEAD
   git diff --stat 79265f4..HEAD -- <track-in-scope-paths>
   ```
   Always open and read each target file before editing. If an excerpt or line range has drifted because of newer commits, verify the bug still exists and adapt cleanly; if product semantics changed materially, STOP and report to the owner before improvising.
2. **One branch and one PR per track.** Never bundle unrelated tracks into a single giant PR. Never commit or push directly to `main` — every push to `main` triggers `.github/workflows/deploy.yml` and auto-deploys to production (`crm.drinkx.tech`).
3. **Never weaken security or add xfail quarantines.** Do not add entries to `_KNOWN_PRE_EXISTING_FAILURES` in `apps/api/tests/conftest.py`. Fix failing tests properly.
4. **Match repository conventions (`CLAUDE.md`).**
   - Backend (`apps/api`): Python 3.12+, async-first, package-per-domain (`models.py`, `schemas.py`, `repositories.py`, `services.py`, `routers.py`). Never block REST on long AI calls. Pydantic AI output schemas must remain resilient. Stage transitions must go through `app/automation/stage_change.py`.
   - Frontend (`apps/web`): Next.js 15 App Router, TypeScript strict, Tailwind spacing scale `4-8-12-16-24-32px` only, TanStack Query v5, Zustand.
   - Commit message style: one-line Russian summary with sprint gate prefix (e.g., `G1: закрыты уязвимости хранилища файлов, /kp, слияния лидов и выхода`).
   - Manager-facing docs check (`.github/workflows/guide-check.yml`): if a PR modifies `apps/web/app` or `apps/web/components` without changing user-facing workflows, check the «Гайд не меняется» box in the PR description. If a PR changes user-visible UI labels or metrics (specifically `T7` / `BudgetCard.tsx` adding rental MRR), update `apps/web/lib/releases.ts` and `apps/web/app/(app)/guide/page.tsx` in the same PR.
   - Update the matching row in `plans/README.md` (`028`–`037`) when a track is completed.
5. **No secrets in code, tests, logs, or docs.** Never print, hardcode, or copy real credentials.

### 1.2 Standard Verification Commands

Run the applicable gates before finishing any track:

| Gate | Command | Pass Condition |
|---|---|---|
| API syntax | `cd apps/api && python3 -m py_compile <touched_files>` | exit 0 |
| API unit & DB tests | `cd apps/api && TEST_DATABASE_URL=postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_test uv run pytest -q <test_files>` | all pass (set `REQUIRE_TEST_DB=1` when Postgres 16 is running; DB tests skip locally if no PG and run in CI `quality.yml`) |
| Alembic chain + drift check | `cd apps/api && DATABASE_URL=postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_migrations_test uv run python scripts/check_migrations.py` | exit 0, single head, idempotent re-run, `alembic check` clean (after `T9`) |
| Web typecheck | `pnpm --filter web run typecheck` | exit 0 |
| Web lint | `pnpm --filter web run lint` | exit 0 (0 errors) |
| Web tests | `pnpm --filter web run test` | all pass (Vitest + jsdom) |
| Web production build | `pnpm --filter web run build` | exit 0 (mandatory — catches typedRoutes, Suspense, RSC issues) |
| Prod compose validation | `POSTGRES_PASSWORD=test docker compose -f infra/production/docker-compose.yml config >/dev/null` | exit 0 |
| Deploy scripts & release gate | `bash -n infra/production/deploy.sh infra/production/logs.sh && python3 infra/production/tests/test_deploy_release_gate.py && python3 infra/production/tests/test_release_build_context.py && python3 infra/production/tests/test_release_pipeline_wiring.py` | all pass |

### 1.3 Execution Order & File-Overlap Dependency Map

Execute in three waves. Within each wave, tracks without shared files can run in parallel:

- **Wave 1 — P0 Critical Security & Silent Data Loss (ship first)**
  - **Track T1** (`plans/028`): Storage `file_url` forgery, `/kp` auth bypass, merge/inbox IDOR, logout push/cache leak, open redirects
  - **Track T2** (`plans/030`): Lead Card silent `deal_amount` wipe, custom-field `InvalidStateError`, `needs_review` no-op, frozen `useMoveStage`, 409 gate envelope, company-lead linking
- **Wave 2 — P1 Backend Crashes, Workers, Lifecycle & Analytics**
  - **Track T3** (`plans/031`): Permanent КП numbering lockout, multi-LPR 500, `DealPatchIn` bricking, webform truncation lead loss, stage bypasses, feed sort/cursor 500s *(coordinate `apps/api/app/leads/schemas.py` after T2)*
  - **Track T4** (`plans/032`): Celery closed-loop Redis/DB crashes, enrichment/import `MissingGreenlet`, `diff_engine` lazy-load, JSON/YAML `Decimal` export, `base_update` kwargs
  - **Track T5** (`plans/033`): Exclude trashed/merged leads everywhere, complete `merge_leads` child migration + `commercial_model`, user-delete pool filter, transfer/participant/claim races *(coordinate `apps/api/app/leads/dedup.py` after T1)*
  - **Track T6** (`plans/029`): Company & Forms access control, form email HTML injection, Plan 014 prompt-fence bypass, call-audio SSRF, MD export ZipSlip, JWKS throttling
  - **Track T7** (`plans/034`): Potential Budget sale-vs-rental split & Lead Card rental label, `stage-dwell` `rot_days` SQL bug, budget suggestion guards, blank-comment queue starvation, digest overwrite & lenient batch ingest
- **Wave 3 — P1/P2 Channels, Production Infrastructure & Frontend Polish**
  - **Track T8** (`plans/035`): Telegram `external_id` drops, Gmail outbound/backfill storms, Automation UUID conditions & `test_fire`, WebForms dedup/validation/clearable fields *(coordinate `forms/lead_factory.py`, `forms/public_routers.py`, `inbox/processor.py`, `automation_builder/services.py` after T3, T4, T6)*
  - **Track T9** (`plans/037`): 26 missing env vars in `docker-compose.yml`, nginx `/api/` & `/api/mcp` routing/headers, Redis eviction policy, migration startup race, Celery Sentry, ORM-vs-Alembic drift + missing indexes + downgrade fixes, `/sw.js` middleware/cache, CI pinning *(coordinate nginx `X-Forwarded-Host` with T1)*
  - **Track T10** (`plans/036`): `FormEditor` stale rotated key & snippet copy, participant read-only UI gaps, pool pagination clamp, Web Push race/dead-sub/backend upsert, pipeline request storms, broken error states *(coordinate `LeadInfoBlock.tsx`, `CustomFieldsPanel.tsx`, `use-leads.ts` after T2)*

---

## 2. Master Bug Index (All 58 Verified Bugs)

| ID | Track | Plan | Prio | Category | Short Title | Primary Evidence |
|---|---|---|---|---|---|---|
| BUG-01 | T1 | 028 | P0 | Security | Forged `file_url` in `POST /leads/{id}/activities` gives arbitrary Supabase Storage read/delete | `apps/api/app/activity/schemas.py:20`, `services.py:766-837`, `files.py:222-243`, `storage/client.py:57,113` |
| BUG-02 | T1 | 028 | P0 | Security | `/kp` cost & profit configurator has no `/auth/me` workspace membership check | `apps/web/app/kp/route.ts:7-26`, `apps/web/middleware.ts:10-46` |
| BUG-03 | T1 | 028 | P0 | Security | `POST /leads/{id}/merge` skips authz on `duplicate_ids`; `/duplicates` leaks colleagues' PII | `apps/api/app/leads/routers.py:429-474`, `leads/dedup.py:30-58,110-164` |
| BUG-04 | T1 | 028 | P0 | Security | `PATCH /api/inbox/messages/{id}/assign` IDOR allows stealing colleagues' Telegram/call messages | `apps/api/app/inbox/routers.py:196-218`, `inbox/message_services.py:587-614` |
| BUG-05 | T1 | 028 | P0 | Security | Sign-out does not clear `QueryClient` cache or unsubscribe Web Push on shared devices | `apps/web/components/layout/AppShell.tsx:50-54`, `AppAccessGate.tsx:39-45`, `lib/push.ts:123-133` |
| BUG-06 | T1 | 028 | P1 | Security | `/auth/callback` trusts client-spoofable `X-Forwarded-Host`; `sw.js` opens external push URLs | `apps/web/app/auth/callback/route.ts:14-20`, `apps/web/public/sw.js:30-46` |
| BUG-07 | T6 | 029 | P1 | Security | `GET /companies/{id}` leaks colleagues'/trashed leads & PII; company mutations lack role gates | `apps/api/app/companies/routers.py:59-225`, `repositories.py:79-133`, `services.py:100-122`, `merge.py:50-105` |
| BUG-08 | T6 | 029 | P1 | Security | `GET /api/forms/inbox` & `/analytics` lack manager/pool scoping and `require_admin_or_head` | `apps/api/app/forms/routers.py:92-151`, `forms/inbox.py:95-159` |
| BUG-09 | T6 | 029 | P1 | Security | Unauthenticated HTML injection in internal form-submission notification email | `apps/api/app/forms/public_routers.py:244-256` |
| BUG-10 | T6 | 029 | P1 | Security | Plan 014 prompt-injection fence escape bypass (`«/UNTRUSTED:web»`) & unwrapped LLM inputs | `apps/api/app/enrichment/sanitize.py:12-28`, `orchestrator.py:299,768`, `jobs.py:498`, `message_tasks.py:36`, `lead_agent/prompts.py:56` |
| BUG-11 | T6 | 029 | P1 | Security | Call-audio download SSRF & no size cap; MD-ZIP `inn` ZipSlip; unthrottled forced JWKS fetch | `apps/api/app/inbox/message_tasks.py:76-89`, `import_export/exporters.py:210-213`, `auth/jwt.py:97-109` |
| BUG-12 | T2 | 030 | P0 | Bug | Clicking Deal Amount row on Lead Card and blurring silently wipes `deal_amount` to `null` | `apps/web/components/lead-card/LeadInfoBlock.tsx:122-125,213-235,518,577` |
| BUG-13 | T2 | 030 | P0 | Bug | Clicking `number`/`date` custom fields throws `InvalidStateError`; `text` caret jumps on keystroke | `apps/web/components/lead-card/CustomFieldsPanel.tsx:105-114,265-286` |
| BUG-14 | T2 | 030 | P0 | Bug | «Подтвердить» (`needs_review: false`) in `/leads-pool` is a silent 200 no-op; stale pool facets | `apps/web/components/leads-pool/NeedsReviewRow.tsx:29-43`, `apps/api/app/leads/schemas.py:65-93` |
| BUG-15 | T2 | 030 | P0 | Bug | `useMoveStage` never invalidates `["lead", id]`, `["stage-durations", id]`, or `["feed", id]` | `apps/web/lib/hooks/use-leads.ts:218-220` |
| BUG-16 | T2 | 030 | P1 | Bug | 409 gate violations never render in `PipelineBoard`/`GateModal` (missing FastAPI `.detail` unwrap) | `apps/web/components/pipeline/PipelineBoard.tsx:89-99`, `GateModal.tsx:66-72`, `leads/routers.py:739-750` |
| BUG-17 | T2 | 030 | P1 | Bug | «Создать лид» on `/companies/[id]` omits `company_id` → orphaned deal not linked to company | `apps/web/app/(app)/companies/[id]/page.tsx:107-116`, `lib/hooks/use-leads.ts:172-180` |
| BUG-18 | T3 | 031 | P1 | Bug | Quote numbering `COUNT(*) + 1` permanently breaks quote creation (500) after deleting a non-latest draft | `apps/api/app/quote/models.py:80`, `quote/services.py:132-135,255-263` |
| BUG-19 | T3 | 031 | P1 | Bug | `check_economic_buyer_for_stage_6_plus` crashes with 500 `MultipleResultsFound` if lead has ≥2 economic buyers | `apps/api/app/automation/stage_change.py:86-92` |
| BUG-20 | T3 | 031 | P1 | Bug | Unbounded `DealPatchIn.deal_quantity`/`deal_amount` commits invalid values and permanently bricks `GET /leads/{id}` | `apps/api/app/leads/schemas.py:26,406,412`, `leads/services.py:720-737`, `leads/deal_items.py:29` |
| BUG-21 | T3 | 031 | P1 | Bug | Webform truncates `phone`/`inn`/`city`/`email` to 300 chars (> DB lengths) → 500 loses leads; `form:<slug>` truncated at 60 | `apps/api/app/forms/lead_factory.py:316-322`, `forms/slug.py:71-72`, `leads/models.py:91,96,110,122` |
| BUG-22 | T3 | 031 | P1 | Bug | `PATCH /leads/{id}` bypasses stage engine/gates/`lost_reason` & FK workspace checks; `/pipeline` same-pipeline bypass & dropped emails | `apps/api/app/leads/schemas.py:44-93`, `leads/services.py:181-286,995-1038`, `leads/routers.py:1016-1046` |
| BUG-23 | T3 | 031 | P1 | Bug | Quote schemas allow negative/NaN numbers & services skip `recipient_contact_id`/`product_id_ref` ownership checks | `apps/api/app/quote/schemas.py:23-70`, `quote/services.py:176-219` |
| BUG-24 | T3 | 031 | P2 | Bug | User-supplied `payload_json.received_at` permanently 500s `/feed`; malformed `cursor` raises uncaught 500 | `apps/api/app/activity/repositories.py:23-29,52-54`, `activity/routers.py:170-190,268-286` |
| BUG-25 | T4 | 032 | P1 | Bug | `MissingGreenlet` after `db.rollback()` in `enrichment/orchestrator.py` strands every failed enrichment at `running` for 5 min | `apps/api/app/enrichment/orchestrator.py:950-988` |
| BUG-26 | T4 | 032 | P1 | Bug | `@lru_cache` async Redis clients & pooled DB factory crash across Celery `asyncio.run()` loops (`Event loop is closed`) | `apps/api/app/enrichment/sources/cache.py:20-23`, `import_export/redis_bytes.py:24-30`, `automation_builder/dispatch.py:142` |
| BUG-27 | T4 | 032 | P1 | Bug | `MissingGreenlet`/`PendingRollbackError` in `scheduled/jobs.py` error paths permanently strands import/export/cron jobs as `running` | `apps/api/app/scheduled/jobs.py:921-932,1095-1100,1319-1333,1380-1391,1465-1476` |
| BUG-28 | T4 | 032 | P1 | Bug | `diff_engine.py:apply_diff_item` accesses lazy `lead.contacts` without `selectinload` → 100% `MissingGreenlet` crash | `apps/api/app/import_export/diff_engine.py:84-87,507-552` |
| BUG-29 | T4 | 032 | P1 | Bug | `export_json` and `export_yaml` crash 100% on `Decimal` `deal_amount` | `apps/api/app/import_export/exporters.py:104,150,154` |
| BUG-30 | T4 | 032 | P1 | Bug | `base_update` passes invalid kwargs `telegram`/`linkedin` to `Contact` (100% `TypeError`), breaks `R_MANUAL` contact_id, lacks savepoints | `apps/api/app/base_update/services.py:262-263,372-373,481-486`, `base_update/orchestrator.py:122-145` |
| BUG-31 | T5 | 033 | P1 | Bug | Trashed leads (`deleted_at`) remain mutable across endpoints & `claim_sprint`; archived tasks commit mutations then return 404 | `apps/api/app/leads/access.py:112-119`, `leads/repositories.py:745-785`, `activity/services.py:606-631`, `activity/routers.py:663-700` |
| BUG-32 | T5 | 033 | P1 | Bug | Merged/archived leads (`archived_at`) remain visible & claimable in `/leads`, `/leads-pool`, exports, rotting, forms inbox/stats | `apps/api/app/leads/selection.py:412-415`, `leads/repositories.py:351,686,745,819`, `leads/rotting.py:46`, `forms/inbox.py:56`, `forms/services.py:330` |
| BUG-33 | T5 | 033 | P1 | Bug | `merge_leads` orphans `Quote`, `Note`, `LeadCustomValue`, `InboxMessage`, `LeadParticipant`, etc.; copies `deal_amount` without `commercial_model`; no row lock | `apps/api/app/leads/dedup.py:65-69,99-164` |
| BUG-34 | T5 | 033 | P1 | Bug | Deleting a user (`return_leads_to_pool`) resurrects won, lost, trashed & rejected leads back into active `/leads-pool` | `apps/api/app/users/repositories.py:78-88` |
| BUG-35 | T5 | 033 | P2 | Bug | Races in `transfer_lead` (stale `old_assigned_to` / leftover participant), `ensure_participant` (500), and pool `claim_lead` (404 vs 409) | `apps/api/app/leads/services.py:433-441`, `leads/participants.py:60-75`, `leads/access.py:149-164` |
| BUG-36 | T7 | 034 | P1 | Bug | Plan 025 regression: `company/budget.py` & `BudgetCard` mix rental MRR + sale sums and omit `assignment_status <> 'deleted'`; `LeadLeftColumn` mislabels rental | `apps/api/app/company/budget.py:31-40,112-160`, `company/repositories.py:74,182,210,525,559,604`, `BudgetCard.tsx:65-166`, `LeadLeftColumn.tsx:46-49` |
| BUG-37 | T7 | 034 | P1 | Bug | `stage-dwell` uses `GREATEST(COALESCE(s.rot_days, 0), 14)`, ignoring `rot_days < 14` on 8/10 default stages | `apps/api/app/leads/analytics.py:104-105`, `pipelines/models.py:71-78` |
| BUG-38 | T7 | 034 | P2 | Bug | `budget_suggestions.decide()` writes hidden expired `close_month`, mutates archived leads, no-ops multi-item quantity | `apps/api/app/company/budget.py:69-72`, `company/budget_suggestions.py:242-263` |
| BUG-39 | T7 | 034 | P2 | Bug | `insights/services.py:pending_comments` drops blank comments after SQL `LIMIT 60` → 60 blank comments starve Voice queue | `apps/api/app/insights/services.py:63-73,205` |
| BUG-40 | T7 | 034 | P2 | Bug | `store_digest` overwrites last good 5-day digest when `accepted == 0`; strict `BudgetSuggestionIn` 422s whole nightly batch on 1 bad item | `apps/api/app/insights/digest.py:70-97`, `insights/schemas.py:202-211`, `tools/voice-worker/voice_worker.py:258` |
| BUG-41 | T8 | 035 | P1 | Bug | `TelegramAdapter` uses `f"tg_{message_id}"` without `chat_id` → Customer B's messages silently dropped on dedup collision | `apps/api/app/inbox/adapters/telegram.py:79,147`, `inbox/message_services.py:180-189` |
| BUG-42 | T8 | 035 | P1 | Bug | Gmail sync routes outbound mail by `from_email`, fires automations & push storms on 6-month backfill, crashes on `user_id=None`, matches trashed leads | `apps/api/app/inbox/processor.py:324,423-497,519-549,612`, `inbox/sync.py:100-114`, `inbox/matcher.py:89-124` |
| BUG-43 | T8 | 035 | P1 | Bug | `automation_builder/condition.py` compares `UUID == str` (always False on `stage_id`/`pipeline_id`); `test_fire` drops emails & runs `http_request` pre-commit | `apps/api/app/automation_builder/condition.py:37-38,58-75`, `routers.py:285-326`, `services.py:1601-1737` |
| BUG-44 | T8 | 035 | P2 | Bug | WebForms repeat submit duplicates `Contact` & overwrites UTM; `required` fields unenforced; non-atomic counter; `update_form` can't clear nullable fields | `apps/api/app/forms/lead_factory.py:335-361`, `embed.py:44,103`, `public_routers.py:265`, `repositories.py:84`, `services.py:209` |
| BUG-45 | T10 | 036 | P2 | Bug | `FormEditor` displays stale revoked S2S key after rotation and copies incomplete embed snippet | `apps/web/app/(app)/forms/page.tsx:49,170-180`, `components/forms/FormEditor.tsx:208-213,365,813` |
| BUG-46 | T10 | 036 | P2 | Bug | Participant read-only gaps on `NotesTab` (silent 403), `CustomFieldsPanel` (403), and `PipelineLeadCard` (draggable DnD) | `apps/web/components/lead-card/LeadCard.tsx:387`, `LeadLeftColumn.tsx:66`, `PipelineLeadCard.tsx:39-49` |
| BUG-47 | T10 | 036 | P2 | Bug | `/leads-pool` strands user on empty page (`51–50 из 50`) with pagination hidden when `total` shrinks | `apps/web/app/(app)/leads-pool/page.tsx:157-160,538-570` |
| BUG-48 | T10 | 036 | P2 | Bug | Web Push `subscribe()` races `serviceWorker.ready`, reuses stale/dead subs, desyncs `PUSH_ON_KEY`; backend `push_subscribe` races to 500 | `apps/web/lib/push.ts:77-118`, `PushSettings.tsx:49-97`, `desktop-notifications.ts:71`, `apps/api/app/notifications/routers.py:134-147` |
| BUG-49 | T10 | 036 | P2 | Bug | `/pipeline` fires uncancelled multi-page request storms on cold load & every keystroke; filter counts include hidden lost leads | `apps/web/app/(app)/pipeline/page.tsx:74-127`, `use-leads.ts:89-110`, `PipelineHeader.tsx:160` |
| BUG-50 | T10 | 036 | P2 | Bug | Error-state & cache gaps: `BaseUpdateSection` failed-as-ready + unhandled upload; `CostsSection` 403/infinite spinner; `use-import` JSON crash/stale pool; `LeadInfoBlock` uncaught save; `/forecast` manager 403s | `BaseUpdateSection.tsx:133-181`, `CostsSection.tsx:36-76`, `use-import.ts:30-88`, `LeadInfoBlock.tsx:406,522`, `forecast/page.tsx:29-30` |
| BUG-51 | T9 | 037 | P1 | Infra | 26 `config.py` settings omitted from `docker-compose.yml` `&api-env` (silently ignored in production) | `apps/api/app/config.py:15-192`, `infra/production/docker-compose.yml:78-125` |
| BUG-52 | T9 | 037 | P1 | Infra | Nginx `/api/` strip breaks `/api/public/forms/*`, `/api/inbox/gmail/callback`, `/api/webhooks/*` with documented `API_BASE_URL` | `infra/production/nginx/crm.drinkx.tech.conf:85-86`, `forms/public_routers.py:40`, `.env.example:69`, `FormEditor.tsx:825` |
| BUG-53 | T9 | 037 | P1 | Infra | `/api/mcp` 307 redirects to `http://` dropping `/api` (missing `--proxy-headers`) and 120s timeout kills SSE | `apps/api/app/main.py:261`, `apps/api/Dockerfile:64`, `nginx/crm.drinkx.tech.conf:85-94` |
| BUG-54 | T9 | 037 | P1 | Infra | Redis `--maxmemory-policy allkeys-lru` on shared DB 0 can evict Celery queues & AI budget counters | `infra/production/docker-compose.yml:48`, `enrichment/budget.py:14-66` |
| BUG-55 | T9 | 037 | P1 | Infra | `worker`/`beat` start before `api` finishes `alembic upgrade head` (migration deploy race) | `infra/production/docker-compose.yml:163-194`, `apps/api/Dockerfile:64` |
| BUG-56 | T9 | 037 | P2 | Infra | Sentry is never initialized in Celery `worker`/`beat` (`celery_app.py`) | `apps/api/app/scheduled/celery_app.py:27-36` |
| BUG-57 | T9 | 037 | P2 | DB/CI | ORM/Alembic drift (`leads.deal_items` JSON vs JSONB, missing CHECKs, `alembic check` not in CI), missing hot/FK indexes (`0058`/`0061`/`0069`), `0058`/`0070` downgrade hazards | `alembic_drift_policy.py:125`, `check_migrations.py:68`, `0058`/`0061`/`0069`/`0070`, `leads/models.py:166,294` |
| BUG-58 | T9 | 037 | P2 | Infra/DX | `deploy.sh` & `logs.sh` missing `--env-file`; nginx `/karta/` drops security headers & `/503.html` wrong MIME; `/sw.js` hits Supabase auth & lacks `no-cache`; Dockerfile unpinned `uv sync` fallback + CI Node 20 vs 22 & pnpm 9 vs 10 | `deploy.sh:152,371`, `logs.sh:14`, `nginx:62,81,134`, `middleware.ts:10,50`, `Dockerfile:17`, `quality.yml:90,159,190`, `package.json:15` |

---

## 3. Detailed Track Specifications

---

### Track T1 (Plan 028) — Critical Security: Storage Forgery, `/kp` Auth Bypass, Merge/Inbox IDOR, Logout & Redirects

- **Branch**: `fix/028-sec-storage-kp-idor-logout`
- **Priority**: P0 | **Effort**: M | **Risk**: LOW | **Depends on**: none
- **In-scope files**:
  - `apps/api/app/activity/schemas.py`, `apps/api/app/activity/services.py`, `apps/api/app/activity/files.py`, `apps/api/app/activity/files_router.py`
  - `apps/api/app/leads/routers.py`, `apps/api/app/leads/dedup.py`
  - `apps/api/app/inbox/routers.py`, `apps/api/app/inbox/message_services.py`
  - `apps/web/app/kp/route.ts`, `apps/web/app/auth/callback/route.ts`
  - `apps/web/components/layout/AppShell.tsx`, `apps/web/components/layout/AppAccessGate.tsx`, `apps/web/public/sw.js`
  - New regression tests under `apps/api/tests/test_sec_028_boundaries.py` and `apps/web/`
- **Out-of-scope**: `apps/api/app/storage/client.py`, `apps/web/app/kp/kp.html`, `infra/production/nginx/crm.drinkx.tech.conf` (Track T9), `leads/dedup.py` child-table migration (Track T5).

#### BUG-01 — Forged `file_url` in `POST /leads/{lead_id}/activities` enables arbitrary Supabase Storage read/delete
- **Evidence**:
  - `apps/api/app/activity/schemas.py:10-35`: `ActivityCreate` inherits `ActivityBase`, which accepts `file_url: str | None = None`, `file_kind: str | None = None`, and `gmail_message_id: str | None = None`.
  - `apps/api/app/activity/services.py:766-839`: `create_activity` accepts `type="file"` (also listed in `_PARTICIPANT_TYPES` at line 837) and persists `payload_dict` directly into `repo.create`.
  - `apps/api/app/activity/files_router.py:312-345` + `apps/api/app/activity/files.py:222-243`: `GET /activities/{id}/download` and `DELETE /activities/{id}/file` check access only against the activity's `lead_id` (the attacker's own lead), then pass `activity.file_url` directly into `SupabaseStorageClient.create_signed_url` / `.delete` (`apps/api/app/storage/client.py:57,113`) using the `service_role` key (`f"{self._base}/storage/v1/object/sign/{self._bucket}/{key}"`).
- **Fix specification**:
  1. In `apps/api/app/activity/schemas.py`, remove `file_url`, `file_kind`, and `gmail_message_id` from `ActivityCreate` (define `ActivityCreate` explicitly with only client-writable fields: `type`, `payload_json`, `task_due_at`, `assignee_user_id`, `reminder_trigger_at`, `channel`, `direction`, `subject`, `body`, `from_identifier`, `to_identifier`). Keep `ActivityOut` unchanged.
  2. In `apps/api/app/activity/services.py`, define `_CLIENT_CREATABLE_TYPES` excluding system/upload-only types (`file`, `stage_change`, `form_submission`, `ai_suggestion`, `lead_assigned`, `system`). First verify via `rg -n "/activities" apps/web/` that no frontend caller legitimately creates `type="file"` via `POST /leads/{id}/activities` (real uploads use `POST /leads/{id}/files` and `POST /leads/{id}/tasks/{task_id}/files`). Reject disallowed types with `ValueError` (HTTP 400). Remove `ActivityType.file.value` from `_PARTICIPANT_TYPES`. Defensively strip `file_url`, `file_kind`, and `gmail_message_id` from `payload_dict` before `repo.create`.
  3. In `apps/api/app/activity/files.py`, add `_assert_valid_storage_key(activity: Activity, *, workspace_id: uuid.UUID) -> str`:
     - Compute `expected_prefix = f"{workspace_id}/{activity.lead_id}/{activity.id}/"`.
     - Verify `isinstance(activity.file_url, str)` and `activity.file_url.startswith(expected_prefix)`.
     - Verify `".."` is not in `activity.file_url.split("/")`, and none of `"\\"`, `"?"`, `"#"`, `"\x00"`, `"\r"`, `"\n"` appear in `activity.file_url`.
     - Call `_assert_valid_storage_key` in both `signed_download_url(activity, workspace_id=workspace_id)` and `delete_file_activity(db, activity, workspace_id=workspace_id)`, passing `user.workspace_id` from `files_router.py:326,344`. Map `ValueError` to HTTP 400/404 in `files_router.py`.
- **Tests**: Posting `type="file"` with `file_url` to `POST /leads/{id}/activities` returns 400/422; calling `signed_download_url` or `delete_file_activity` with a tampered `file_url` outside `{ws}/{lead}/{activity}/` or containing `../` raises `ValueError` and never calls `StorageClient`.

#### BUG-02 — `/kp` cost & profit configurator bypasses CRM workspace membership
- **Evidence**: `apps/web/app/kp/route.ts:18-26` reads `apps/web/app/kp/kp.html` (which embeds DrinkX unit costs, markups, and profit floors) with no `/auth/me` verification. `/kp` sits outside `apps/web/app/(app)/layout.tsx` (`AppAccessGate`), and `apps/web/middleware.ts:10-46` only checks `supabase.auth.getUser()`. Because Supabase Google OAuth issues a valid session for any Google account and invite/deactivation checks only execute in backend `/auth/me` (`apps/api/app/auth/services.py:201-210`), any uninvited external Google user or deactivated ex-employee can visit `/sign-in?next=/kp` and download `kp.html`.
- **Fix specification**:
  1. In `apps/web/app/kp/route.ts`, accept `request: NextRequest`.
  2. When `!devAuthBypassEnabled()`, call `const supabase = await getSupabaseServerClient(); const { data: { session } } = await supabase.auth.getSession();`. If `!session?.access_token`, redirect to `/sign-in?next=/kp`.
  3. Validate the token server-side against backend `GET /auth/me` with `headers: { Authorization: \`Bearer \${session.access_token}\` }` and `cache: "no-store"`. Use `process.env.INTERNAL_API_URL || process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"` (confirm in `infra/production/docker-compose.yml` that `web` can reach `http://api:8000` inside Docker or via `NEXT_PUBLIC_API_URL`, and add `INTERNAL_API_URL=http://api:8000` in T9 if needed).
  4. Only serve `kp.html` when `/auth/me` returns HTTP `200`. Return `403 Forbidden` (or redirect to `/sign-in?error=invite_required`) on 401/403, and fail closed with `503` on upstream error.
- **Tests**: `apps/web/app/kp/route.test.ts` — missing session redirects to `/sign-in`; `/auth/me` returning 403 blocks `kp.html`; `/auth/me` returning 200 serves `kp.html` with `Cache-Control: no-store`.

#### BUG-03 — `POST /leads/{lead_id}/merge` IDOR on `duplicate_ids` and `GET /leads/{lead_id}/duplicates` PII leak
- **Evidence**: `apps/api/app/leads/routers.py:429-474` protects only the path `lead_id` via `lead_access_guard`. `apps/api/app/leads/dedup.py:110-164` loads `duplicate_ids` filtering only by `workspace_id`, `merged_into_id IS NULL`, and `deleted_at IS NULL`, then re-points all activities/contacts/followups onto `master_id` and archives the duplicates. `GET /{lead_id}/duplicates` returns full `LeadOut` objects for colleagues' and pool leads.
- **Fix specification**:
  1. In `apps/api/app/leads/dedup.py`, add `MergeForbidden(Exception)` and accept `actor: User | None = None` in `merge_leads`. When `actor is not None` and `actor.role not in ("admin", "head")`, check `all(may_manage_lead(actor, d) for d in dups)`; raise `MergeForbidden` (mapped to HTTP 403 in `leads/routers.py`) if any duplicate is owned by another manager or in the pool.
  2. In `apps/api/app/leads/routers.py:429-445` (`lead_duplicates`), when `user.role not in ("admin", "head")`, filter returned `find_duplicates` candidates to those passing `may_manage_lead(user, c)` so managers cannot view colleagues' or inaccessible pool leads' PII.
- **Tests**: Manager attempting `POST /leads/{own}/merge` with a colleague's lead ID or pool lead ID receives 403; `GET /leads/{own}/duplicates` excludes colleague/pool leads for a manager; admin/head succeeds.

#### BUG-04 — `PATCH /api/inbox/messages/{message_id}/assign` cross-manager IDOR
- **Evidence**: `apps/api/app/inbox/routers.py:196-218` uses `current_user`, and `apps/api/app/inbox/message_services.py:587-614` (`assign`) checks only `workspace_id` on `InboxMessage` and `Lead.id` — never checking `msg.lead_id is None` or `may_manage_lead(user, target_lead)`. Any manager can reassign a colleague's Telegram/call message + transcript to their own lead and read it.
- **Fix specification**:
  1. Pass `user: User` from `inbox/routers.py:196-218` into `message_services.assign(...)`.
  2. In `message_services.py:587-614`, load the full `Lead` with `Lead.workspace_id == workspace_id`, `Lead.deleted_at.is_(None)`, and `Lead.archived_at.is_(None)`.
  3. If `user.role not in ("admin", "head")`:
     - If `msg.lead_id is not None`, raise `InboxMessageForbidden` (HTTP 403) — only admin/head may re-home already-assigned messages.
     - Require `may_manage_lead(user, target_lead)`; otherwise raise `InboxMessageForbidden` (HTTP 403).
  4. Map `InboxMessageForbidden` to HTTP 403 in `inbox/routers.py`.
- **Tests**: Manager calling `PATCH /api/inbox/messages/{id}/assign` on a message already attached to another manager's lead receives 403; attaching an unassigned message to a colleague's lead receives 403; attaching an unassigned message to own lead succeeds.

#### BUG-05 — Sign-out leaves `QueryClient` cache populated and Web Push subscribed on shared devices
- **Evidence**: `apps/web/components/layout/AppShell.tsx:50-54` and `apps/web/components/layout/AppAccessGate.tsx:39-45` call `supabase.auth.signOut()` and soft-navigate to `/sign-in`. The root `QueryClient` in `apps/web/app/providers.tsx:8-15` retains cached user data (`useMe` has a 5-min `staleTime`), and `disablePush()` (`apps/web/lib/push.ts:123-133`) is never called, leaving the browser's `PushSubscription` bound to the previous user in Postgres.
- **Fix specification**:
  1. In both `AppShell.tsx` (`handleSignOut`) and `AppAccessGate.tsx` (sign-out handler), obtain `queryClient = useQueryClient()`.
  2. Execute `await disablePush().catch(() => {})` BEFORE `await supabase.auth.signOut()` (because `disablePush()` calls authenticated `POST /notifications/push/unsubscribe`).
  3. Call `queryClient.clear()`.
  4. Navigate via `router.replace("/sign-in")` (or `window.location.assign("/sign-in")` in non-test environments so all Zustand stores reset cleanly).
- **Tests**: Vitest test asserting `handleSignOut` invokes `disablePush()`, `supabase.auth.signOut()`, and `queryClient.clear()` in that order.

#### BUG-06 — Open redirects via `X-Forwarded-Host` in `/auth/callback` and unvalidated URL in `public/sw.js`
- **Evidence**:
  - `apps/web/app/auth/callback/route.ts:14-20` reads `request.headers.get("x-forwarded-host") ?? request.headers.get("host")`, while `infra/production/nginx/crm.drinkx.tech.conf:108-117` does not set or strip `X-Forwarded-Host`.
  - `apps/web/public/sw.js:30-46` computes `const target = new URL(path, self.location.origin).href;` without verifying `parsed.origin === self.location.origin` or wrapping in `try/catch`.
- **Fix specification**:
  1. In `apps/web/app/auth/callback/route.ts`, stop reading `x-forwarded-host`. Prefer `process.env.NEXT_PUBLIC_APP_URL` if configured; otherwise read `request.headers.get("host") ?? url.host`, validate it against `/^[a-z0-9.-]+(?::\d+)?$/i`, validate `proto` is strictly `"https"` or `"http"`, and fall back to `url.origin` on mismatch.
  2. In `apps/web/public/sw.js:30-46`, parse `path` inside `try/catch` and require `parsed.origin === self.location.origin`, otherwise fall back to `new URL("/today", self.location.origin).href`.
- **Tests**: `apps/web/app/auth/callback/route.test.ts` verifying spoofed `X-Forwarded-Host: evil.example` is ignored; unit test for `sw.js` URL validation rejecting `https://evil.example` and `//evil.example`.

- **Track T1 Verification Gate**: `py_compile` on all 8 touched Python files + `pytest tests/test_sec_028_boundaries.py` + `pnpm --filter web run typecheck && lint && test && build`.
- **Track T1 STOP Conditions**: Stop if `rg "/activities" apps/web/` reveals any legitimate frontend caller posting `type="file"` or `type="system"`, or if Docker internal API reachability from `web` container to `api` is ambiguous.

---

### Track T2 (Plan 030) — Critical Daily UX: Lead Card Silent Data Loss, Custom-Field Crash, Frozen Stage UI & Broken Actions

- **Branch**: `fix/030-lead-card-data-loss-and-ui-crashes`
- **Priority**: P0 | **Effort**: S | **Risk**: LOW | **Depends on**: none
- **In-scope files**:
  - `apps/web/components/lead-card/LeadInfoBlock.tsx`, `apps/web/components/lead-card/CustomFieldsPanel.tsx`, `apps/web/components/lead-card/GateModal.tsx`
  - `apps/web/components/leads-pool/NeedsReviewRow.tsx`, `apps/web/components/pipeline/PipelineBoard.tsx`
  - `apps/web/lib/hooks/use-leads.ts`, `apps/web/lib/types.ts`
  - `apps/web/app/(app)/companies/[id]/page.tsx`
  - `apps/api/app/leads/schemas.py` (add `needs_review: bool | None = None` to `LeadUpdate`)
  - New regression tests in `apps/web/` and `apps/api/tests/test_leads_needs_review.py`

#### BUG-12 — Deal Amount inline editor silently wipes `deal_amount` to `null` on click+blur
- **Evidence**: `apps/web/components/lead-card/LeadInfoBlock.tsx:213-235` renders the Deal Amount `<Row>` with formatted `value={lead.deal_amount != null ? formatRub(lead.deal_amount) : null}` and `inputType="number"`, omitting `rawValue`. On click, `Row.startEdit()` (`:518`) executes `setDraft(rawValue ?? value ?? "")`, putting `"2\u00a0400\u00a0000 ₽"` into `<input type="number">` (which renders blank). On blur (`:577`), `onDealAmount` (`:122-125`) executes `Number("2\u00a0400\u00a0000 ₽")` → `NaN`, and `JSON.stringify({ deal_amount: NaN })` sends `{"deal_amount": null}` to `PATCH /leads/{id}/deal`.
- **Fix specification**:
  1. Pass `rawValue={lead.deal_amount != null ? String(lead.deal_amount) : ""}` to the Deal Amount `<Row>` at `LeadInfoBlock.tsx:213-235`.
  2. In `onDealAmount` (`:122-125`), trim `v`; if `v == null || v.trim() === ""`, send `{ deal_amount: null }`; otherwise parse `const num = Number(v.replace(/\s+/g, "").replace(",", "."))` and abort without mutating if `!Number.isFinite(num) || num < 0`.
  3. In `Row.commit` (`:520`), compare the trimmed draft against `(rawValue ?? value ?? "").trim()` and return early without calling `onSave` when unchanged.
- **Tests**: Vitest test clicking Deal Amount (`2400000`) confirms input displays `"2400000"` and blurring unchanged triggers zero `PATCH` requests.

#### BUG-13 — `CustomFieldsPanel` throws `InvalidStateError` on `number`/`date` inputs and jumps cursor on `text`
- **Evidence**: `apps/web/components/lead-card/CustomFieldsPanel.tsx:105-114` runs `inputRef.current.setSelectionRange(v.length, v.length)` inside `useEffect(..., [draft])` for every `HTMLInputElement`. Lines `265-286` render `<input type="number">` and `<input type="date">`, both of which throw `DOMException: InvalidStateError` on `setSelectionRange()`. Depending on `[draft]` also re-runs the effect on every keystroke in `text` fields, pushing the caret to the end.
- **Fix specification**:
  1. Compute `const isEditing = draft !== null;` and change the `useEffect` dependency array from `[draft]` to `[isEditing]`.
  2. Guard `setSelectionRange` behind `if (inputRef.current instanceof HTMLInputElement && inputRef.current.type === "text")` inside a `try/catch`.
- **Tests**: Vitest test clicking `number`, `date`, and `text` custom fields verifies zero thrown errors and normal mid-string typing in `text`.

#### BUG-14 — «Подтвердить» (`needs_review: false`) in `/leads-pool` is a silent 200 no-op; stale pool facets
- **Evidence**: `apps/web/components/leads-pool/NeedsReviewRow.tsx:29-43` sends `api.patch(\`/leads/\${lead.id}\`, { needs_review: false })`. `LeadUpdate` (`apps/api/app/leads/schemas.py:65-93`) does not declare `needs_review`, so Pydantic silently drops it and returns `200 OK` with `needs_review: true` unchanged. Neither `confirm` nor `dismiss` invalidates `POOL_FACETS_KEY` (`["leads-pool-facets"]`).
- **Fix specification**:
  1. Add `needs_review: bool | None = None` to `LeadUpdate` in `apps/api/app/leads/schemas.py`. Confirm `leads/repositories.py:update_lead` persists it via `setattr`.
  2. In `NeedsReviewRow.tsx`, invalidate both `["leads-pool"]` and `POOL_FACETS_KEY` in `confirm.onSuccess` and `dismiss.onSuccess`, and render inline error feedback when `confirm.isError || dismiss.isError`.
- **Tests**: Backend test `PATCH /leads/{id}` with `{"needs_review": false}` clears `lead.needs_review`; frontend test verifies both query keys invalidate.

#### BUG-15 — `useMoveStage` never invalidates single-lead caches, leaving `/leads/[id]` frozen on old stage
- **Evidence**: `apps/web/lib/hooks/use-leads.ts:218-220` only calls `qc.invalidateQueries({ queryKey: ["leads"] })` in `onSettled`. Single-lead views read `["lead", id]`, `["stage-durations", id]`, and `["feed", id]`, none of which are invalidated by `LeadCard.tsx`, `GateModal.tsx`, or `LostModal.tsx`.
- **Fix specification**: In `useMoveStage` (`use-leads.ts:182-222`), add `onSuccess: (data, { leadId }) => { qc.setQueryData(["lead", leadId], data); }` and update `onSettled: (_data, _err, { leadId }) =>` to invalidate `["leads"]`, `["lead", leadId]`, `["stage-durations", leadId]`, and `["feed", leadId]`.
- **Tests**: Vitest test asserting `useMoveStage` writes `["lead", leadId]` and invalidates all four keys.

#### BUG-16 — 409 gate violations never render in `PipelineBoard` and `GateModal`
- **Evidence**: Backend `POST /leads/{lead_id}/move-stage` (`apps/api/app/leads/routers.py:739-750`) raises `HTTPException(409, detail=detail.model_dump())`, serialized by FastAPI as `{ "detail": { "message": "...", "violations": [...] } }`. Both `PipelineBoard.tsx:89-99` and `GateModal.tsx:66-72` read `err.body.violations` directly without unwrapping `.detail` (and `PipelineBoard.tsx:95` accesses `detail.violations` without optional chaining if `err.body` is `null`).
- **Fix specification**: Unwrap `const raw = err.body as (GateBody & { detail?: GateBody }) | null; const detail = raw?.detail ?? raw;` in both `PipelineBoard.tsx` and `GateModal.tsx`, reading `detail?.violations` and `detail?.message` safely.
- **Tests**: Vitest test passing `{ detail: { message: "Blocked", violations: [{ code: "economic_buyer_required", message: "Нужен ЛПР", hard: false }] } }` verifies `"Нужен ЛПР"` renders.

#### BUG-17 — «Создать лид» on `/companies/[id]` creates orphaned lead with `company_id = NULL`
- **Evidence**: `apps/web/app/(app)/companies/[id]/page.tsx:107-116` calls `createLead.mutate({ company_name: company.name })` without `company_id: company.id`. Backend `create_lead` (`apps/api/app/leads/services.py:189-197`) links `company_id` only when passed explicitly. `useCreateLead` (`use-leads.ts:172-180`) never invalidates `["company", companyId]`.
- **Fix specification**: Add `company_id?: string | null` to `LeadCreate` in `apps/web/lib/types.ts` if absent, pass `{ company_name: company.name, company_id: company.id }` in `companies/[id]/page.tsx:109-111`, and invalidate `["company", vars.company_id]` inside `useCreateLead`'s `onSuccess` when `vars.company_id` is set.
- **Tests**: Vitest test verifying `company_id` is sent in payload and `["company", id]` is invalidated.

- **Track T2 Verification Gate**: `py_compile app/leads/schemas.py` + `pytest tests/test_leads_needs_review.py` + `pnpm --filter web run typecheck && lint && test && build`.
- **Track T2 STOP Conditions**: Stop if `NeedsReviewRow` is invoked by a manager role that `lead_access_guard` blocks from `PATCH /leads/{id}` on pool leads (verify pool `needs_review` role policy before changing access rules).

---

### Track T3 (Plan 031) — Core Backend 500 Crashes, Permanent КП/Lead Lockouts, WebForm Lead Loss & Stage Bypasses

- **Branch**: `fix/031-backend-crashes-quotes-deals-stages-forms`
- **Priority**: P1 | **Effort**: M | **Risk**: MED | **Depends on**: coordinate `apps/api/app/leads/schemas.py` with T2
- **In-scope files**:
  - `apps/api/app/quote/services.py`, `schemas.py`, `repositories.py`, `routers.py`
  - `apps/api/app/automation/stage_change.py`
  - `apps/api/app/leads/schemas.py`, `services.py`, `routers.py`, `deal_items.py`
  - `apps/api/app/forms/lead_factory.py`, `slug.py`
  - `apps/api/app/activity/repositories.py`, `routers.py`, `services.py`
  - New regression tests `apps/api/tests/test_bug_031_core_crashes.py`

#### BUG-18 — Quote numbering `COUNT(*) + 1` permanently breaks quote creation after deleting any non-latest draft
- **Evidence**: `apps/api/app/quote/models.py:80` enforces `UniqueConstraint("workspace_id", "number", name="uq_quotes_workspace_number")`. `apps/api/app/quote/services.py:132-135` generates `n = await repo.count_quotes_for_workspace(db, workspace_id) + 1; return f"КП-{n:04d}"`. `delete_quote` (`:255-263`) hard-deletes draft quotes. Deleting `КП-0001` when `КП-0002` exists makes `count + 1 == 2`, colliding with `КП-0002` (500 `UniqueViolationError`) permanently until manual DB repair; concurrent creates also race.
- **Fix specification**: Add `next_quote_number(db, workspace_id)` in `apps/api/app/quote/repositories.py`:
  1. Acquire a transaction-scoped PostgreSQL advisory lock: `await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"quote_seq:{workspace_id}"})`.
  2. Query `SELECT COALESCE(MAX((regexp_match(number, '(\d+)$'))[1]::int), 0) FROM quotes WHERE workspace_id = :wid`.
  3. Return `f"КП-{max_n + 1:04d}"`. Call it from `_generate_number` in `quote/services.py`.
- **Tests**: Create `КП-0001` and `КП-0002`, delete `КП-0001`, create a 3rd quote → succeeds as `КП-0003`.

#### BUG-19 — `check_economic_buyer_for_stage_6_plus` crashes with 500 `MultipleResultsFound` with ≥2 economic buyers
- **Note**: Open PR [#257](https://github.com/GlobalSasha/drinkx-crm/pull/257) (`fix/economic-buyer-gate-contract-stage`) modifies `stage_change.py` and already includes a fix for this exact bug. If PR #257 is merged before Track T3, verify the fix is in `HEAD` and skip `BUG-19`.
- **Evidence**: `apps/api/app/automation/stage_change.py:86-92` runs `select(Contact).where(Contact.lead_id == ctx.lead.id, Contact.role_type == "economic_buyer")` followed by `result.scalar_one_or_none()` with no `.limit(1)`. Multiple `economic_buyer` contacts are valid in `contacts`.
- **Fix specification**: Change query to `select(Contact.id).where(...).limit(1)` and check `result.scalar_one_or_none() is None`.
- **Tests**: Lead with 2 `economic_buyer` contacts moves cleanly into stage `position >= 6`.

#### BUG-20 — Unbounded `DealPatchIn.deal_quantity`/`deal_amount` permanently bricks `GET /leads/{id}` with 500
- **Evidence**: `LeadOut.deal_items` validates `DealItem.quantity` (`ge=0, le=100_000`, `leads/schemas.py:26`), whereas `DealPatchIn` (`:406,412`) leaves `deal_amount` and `deal_quantity` unbounded. `leads/services.py:720-737` converts `deal_quantity` via `deal_items.py:29` and commits BEFORE FastAPI validates `LeadOut`. Sending `{"deal_quantity": -1}` or `200000` persists out-of-range JSON into `leads.deal_items`, causing every subsequent `GET /leads/{id}` to fail with 500 `ResponseValidationError`.
- **Fix specification**:
  1. In `apps/api/app/leads/schemas.py`, constrain `DealPatchIn.deal_amount: Decimal | None = Field(default=None, ge=0, le=Decimal("9999999999.99"), allow_inf_nan=False)` and `deal_quantity: int | None = Field(default=None, ge=0, le=100_000)`.
  2. In `apps/api/app/leads/deal_items.py:29`, reject negative or `> 100_000` quantities defensively (or treat `<= 0` as `None` and raise `ValueError` for `< 0` / `> 100_000`).
- **Tests**: `PATCH /leads/{id}/deal` with `deal_quantity=-1`, `200000`, or `deal_amount=-5` returns 422 and leaves `GET /leads/{id}` returning 200.

#### BUG-21 — Webform truncation to 300 chars crashes Postgres (losing inbound leads); `form:<slug>` truncated at 60
- **Evidence**: `apps/api/app/forms/lead_factory.py:319-322` truncates `("email", "phone", "website", "city", "inn")` to `v[:300]`, whereas `leads/models.py:91,96,110,122` defines `phone` as `String(30)`, `inn` as `String(20)`, `city` as `String(120)`, and `email` as `String(254)`. Any visitor submitting a phone > 30 chars or INN > 20 chars triggers `StringDataRightTruncationError` (500) and permanently loses the customer inquiry. Also `source` is `f"form:{form.slug}"[:60]` (`lead_factory.py:316`) while `slug.py:71-72` generates slugs up to 87 chars, breaking `form_id` filters (`Lead.source == f"form:{slug}"`).
- **Fix specification**:
  1. In `forms/lead_factory.py:319-322`, replace `v[:300]` with exact column caps: `{"email": 254, "phone": 30, "website": 512, "city": 120, "inn": 20}`.
  2. In `forms/slug.py:71-72`, cap base slug at 48 chars so `f"{base[:48]}-{suffix6}"` is `<= 55` chars and `f"form:{slug}"` always fits in `String(60)`.
- **Tests**: Public form submit with 60-char phone and 40-char INN succeeds without 500; generated slug length is always `<= 55`.

#### BUG-22 — `PATCH /leads/{id}` and `POST /leads/{id}/pipeline` bypass stage gates, `lost_reason`, FK workspace checks, and email dispatches
- **Evidence**:
  - `LeadUpdate` (`leads/schemas.py:44-93`) accepts `stage_id`, `pipeline_id`, `assignment_status` directly, applied via `setattr` in `leads/repositories.py:607-612` — bypassing stage-change hooks, `won_at`/`lost_at` (Plan 006), `lost_reason` (Plan 007), history, and automations. `create_lead` (`leads/services.py:181-204`) never verifies `source_id`, `company_id`, `pipeline_id`, `stage_id` belong to `workspace_id`.
  - `change_pipeline` (`leads/services.py:995-1038`) permits same-pipeline stage jumps with `gate_skipped=True` and no `lost_reason` check, hardcodes `Stage.position == 0` when `stage_id is None`, and `leads/routers.py:1016-1046` does not wrap the call in `collect_pending_email_dispatches()` / `flush_pending_email_dispatches()`, silently dropping triggered automation emails (`no_collector_in_scope`).
- **Fix specification**:
  1. First run `rg -n "stage_id|pipeline_id|assignment_status" apps/web/` to confirm no frontend caller sends `stage_id`/`pipeline_id` to `PATCH /leads/{id}` (known exception: `NeedsReviewRow.tsx:39` sends `{ assignment_status: "deleted" }`).
  2. Remove `stage_id` and `pipeline_id` from `LeadUpdate`. Restrict `LeadUpdate.assignment_status` validator to accept only `"deleted"` (clearing `assigned_to = None` and `needs_review = False` in `update_lead`).
  3. Validate in `create_lead` and `update_lead` that any supplied `source_id`, `company_id`, `pipeline_id`, `stage_id` belong to `workspace_id` (and `stage.pipeline_id == pipeline_id`), raising 400 on mismatch.
  4. In `change_pipeline`: reject `pipeline_id == lead.pipeline_id` with 400; when `stage_id is None`, select first stage via `.order_by(Stage.position.asc()).limit(1)`; reject moving directly to `to_stage.is_lost` without `lost_reason`.
  5. In `leads/routers.py:1016-1046`, wrap `services.change_pipeline` in `collect_pending_email_dispatches()` and flush after `db.commit()`.
- **Tests**: `PATCH /leads/{id}` ignores/rejects `stage_id`/`pipeline_id` and rejects foreign `source_id`/`company_id`; `POST /leads/{id}/pipeline` rejects same `pipeline_id` and flushes queued automation emails.

#### BUG-23 — Unvalidated Quote numeric bounds and cross-lead/workspace FKs
- **Evidence**: `apps/api/app/quote/schemas.py:23-70` defines `quantity`, `unit_price`, `line_discount_pct`, `vat_rate`, and `discount` as unconstrained `float`s (allowing negatives and `NaN`/`Infinity`). `quote/services.py:176-219` persists `recipient_contact_id` and `product_id_ref` without checking lead/workspace ownership.
- **Fix specification**:
  1. Constrain `quantity` (`ge=0, le=100_000`), `unit_price` (`ge=0, le=1_000_000_000`), `line_discount_pct` (`ge=0, le=100`), `vat_rate` (`ge=0, le=100`), `discount` (`ge=0, le=1_000_000_000`), all with `allow_inf_nan=False`.
  2. In `create_quote` and `update_quote`, verify `recipient_contact_id` belongs to `(lead_id, workspace_id)` and every `product_id_ref` belongs to `workspace_id`, raising `ValueError` (HTTP 400) otherwise.
- **Tests**: Negative prices, `line_discount_pct=150`, `NaN`, foreign `recipient_contact_id`, and foreign `product_id_ref` return 422/400.

#### BUG-24 — User-controlled `payload_json.received_at` permanently 500s `/feed`; bad `cursor` raises 500
- **Evidence**: `apps/api/app/activity/repositories.py:23-29` sorts by `cast(func.json_extract_path_text(Activity.payload_json, "received_at"), DateTime(timezone=True))`, while `create_activity` stores user `payload_json` verbatim. `_decode_cursor` (`:52-54`) raises uncaught `ValueError` in `activity/routers.py:170-190,268-286`.
- **Fix specification**:
  1. Strip `"received_at"` from client-supplied `payload_json` in `activity/services.py:create_activity`.
  2. Guard `_SORT_KEY` in `activity/repositories.py` with a regex `CASE` (`sa.case((raw_ts.op("~")(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}"), sa.cast(raw_ts, DateTime(timezone=True))), else_=None)`).
  3. Catch `ValueError` from `_decode_cursor` in `activity/routers.py` and return HTTP 400 `"Invalid cursor"`.
- **Tests**: Malformed `cursor` returns 400; invalid `payload_json.received_at` does not 500 `/feed`.

- **Track T3 Verification Gate**: `py_compile` on all 14 touched Python files + `pytest tests/test_bug_031_core_crashes.py tests/test_quotes.py tests/test_public_submit.py tests/test_leads_deal_items.py`.
- **Track T3 STOP Conditions**: Stop if `rg` finds any live frontend caller sending `stage_id`/`pipeline_id` to `PATCH /leads/{id}`.

---

### Track T4 (Plan 032) — Celery Event-Loop, Async `MissingGreenlet`, Export `Decimal`, and `base_update` Crashes

- **Branch**: `fix/032-celery-async-enrichment-import-export`
- **Priority**: P1 | **Effort**: M | **Risk**: MED | **Depends on**: none
- **In-scope files**:
  - `apps/api/app/enrichment/orchestrator.py`, `apps/api/app/enrichment/sources/cache.py`
  - `apps/api/app/import_export/redis_bytes.py`, `apps/api/app/import_export/diff_engine.py`, `apps/api/app/import_export/exporters.py`
  - `apps/api/app/automation_builder/dispatch.py`, `apps/api/app/automation_builder/services.py`
  - `apps/api/app/inbox/processor.py` (passing Celery `session_factory` only)
  - `apps/api/app/scheduled/jobs.py`
  - `apps/api/app/base_update/services.py`, `apps/api/app/base_update/orchestrator.py`
  - New regression tests `apps/api/tests/test_bug_032_workers_and_exports.py`

#### BUG-25 — `MissingGreenlet` after `db.rollback()` in `enrichment/orchestrator.py` failure path
- **Evidence**: `apps/api/app/enrichment/orchestrator.py:950-988` calls `await db.rollback()` inside `except Exception as exc:`, which expires all ORM objects (`run` and `lead`) even when `expire_on_commit=False`. Line `965` immediately reads `lead.assigned_to` (and lines `968-978` read `lead.company_name`, `lead.workspace_id`, `lead.id`), raising `MissingGreenlet` BEFORE `await db.commit()` at line `986`. Line `987` swallows it with `enrichment.commit_failed`. Every failed enrichment (including PR #285 `NO_SOURCES_ERROR`) stays stuck in `status='running'` for 5 minutes.
- **Fix specification**:
  1. Immediately after loading `lead` (line ~694) and `run`, snapshot plain Python scalars: `lead_id_val = lead.id`, `lead_ws_id = lead.workspace_id`, `lead_assigned_to = lead.assigned_to`, `lead_company_name = lead.company_name`, `run_id_val = run.id`.
  2. In the `except Exception as exc:` block, call `await db.rollback()`, re-fetch `failed_run = await db.get(EnrichmentRun, run_id_val)`, set `failed_run.status = "failed"`, `failed_run.error`, `failed_run.duration_ms`, `failed_run.finished_at`, send the nested `notify(...)` using the scalar snapshots (never touching expired `lead`), and commit cleanly.
- **Tests**: Test where `rollback()` expires ORM objects confirms `run.status == "failed"` and `enrichment_failed` notification commit without `MissingGreenlet`.

#### BUG-26 — `@lru_cache` async Redis clients and pooled DB factory crash across closed Celery `asyncio.run()` loops
- **Evidence**:
  - `apps/api/app/enrichment/sources/cache.py:20-23` (`@lru_cache(maxsize=1) def get_redis()`) and `apps/api/app/import_export/redis_bytes.py:24-30` (`@lru_cache(maxsize=1) def get_bytes_redis()`). Celery tasks in `scheduled/jobs.py` (`pool_auto_enrich_batch`, `run_enrichment_task`, `base_update_extract`, `run_export`) run inside fresh `asyncio.run(...)` loops per task (up to 200 tasks per worker child). Task #2+ hits `RuntimeError: Event loop is closed` / `Future attached to a different loop`, causing Plan 011's fail-closed `has_budget_remaining()` (`enrichment/budget.py:81-83`) to reject all subsequent nightly enrichments and `base_update_extract` jobs and crashing exports #2+.
  - `apps/api/app/automation_builder/dispatch.py:142` calls `get_session_factory()` (global pooled `AsyncEngine`) inside Celery tasks (`automation_builder/services.py:1401`, `inbox/processor.py:563`), hitting the same closed-loop failure on tick #2+ after sending SMTP mail, leaving `Activity.payload_json` stuck at `delivery_status='pending'`.
- **Fix specification**:
  1. In `cache.py` and `redis_bytes.py`, replace `@lru_cache(maxsize=1)` with a `WeakKeyDictionary[asyncio.AbstractEventLoop, redis_asyncio.Redis]` keyed by `asyncio.get_running_loop()` (creating a fresh client per event loop; closed loops are auto-collected). Expose a `.cache_clear()` helper function/attribute if tests call `get_redis.cache_clear()` (verify via `rg "cache_clear" apps/api/tests/`).
  2. In `automation_builder/dispatch.py:142`, add `session_factory=None` parameter to `flush_pending_email_dispatches(pending, *, session_factory=None)`. Default to `get_session_factory()` for FastAPI requests, and pass the task's `NullPool` `session_factory` from `automation_builder/services.py:1401` and `inbox/processor.py:563`.
- **Tests**: Run two sequential `asyncio.run(...)` calls invoking `get_redis()` and `get_bytes_redis()` and verify no `Event loop is closed` error occurs.

#### BUG-27 — `MissingGreenlet` and `PendingRollbackError` in `scheduled/jobs.py` error paths permanently strand jobs
- **Evidence**:
  - `apps/api/app/scheduled/jobs.py:921-932` (`_run_bulk_update`) and `1319-1333` (`_run_bulk_import`): on a per-row exception, `await session.rollback()` expires `job`, and the next lines read `job.id`, `job.failed += 1`, and `job.processed += 1` (in `finally:`), raising `MissingGreenlet` to the outer `except` which exits without setting `job.status = "failed"`.
  - `apps/api/app/scheduled/jobs.py:1465-1476` (`_run`), `1380-1391` (`_run_gmail_history_sync`), and `1095-1100` (`_run_export`): catch `Exception`, mutate `status = "failed"`, and call `await session.commit()` without rolling back an aborted transaction first (`PendingRollbackError`).
- **Fix specification**:
  1. In `_run_bulk_update` and `_run_bulk_import`, track `succeeded`, `failed`, `processed` in local Python `int`s and wrap each row's work in `async with session.begin_nested():` (SAVEPOINT) so row rollbacks never expire `job`. In the outer `except Exception`, call `await session.rollback()`, re-fetch `job = await session.get(ImportJob, job_id)`, set `status = ImportJobStatus.failed.value` + `error_summary` + `finished_at`, and commit.
  2. In `_run`, `_run_gmail_history_sync`, and `_run_export`, call `await session.rollback()`, re-fetch the `ScheduledJob`/`ExportJob` by ID, update `status = "failed"` and `error`, and commit (matching `base_update/orchestrator.py:_mark_job_failed`).
- **Tests**: Unit/DB test forcing a SQL error mid-row in bulk import and mid-export confirms `ImportJob`/`ExportJob` persists `status == "failed"` instead of stranding at `running`.

#### BUG-28 — `diff_engine.py:apply_diff_item` lazy-loads `lead.contacts` (100% `MissingGreenlet`) and matches deleted leads
- **Evidence**: `apps/api/app/import_export/diff_engine.py:507-552` calls `lead = await session.get(Lead, UUID(item.lead_id))` without `selectinload(Lead.contacts)`, then accesses `lead.contacts` at lines `519` (`contacts.add`) and `543` (`contacts.update_by_email`). Also `_batch_load_candidates` (`:84-87`) omits `Lead.deleted_at.is_(None)` and `Lead.archived_at.is_(None)`.
- **Fix specification**: Replace `session.get(Lead, ...)` in `apply_diff_item` with `select(Lead).options(selectinload(Lead.contacts)).where(Lead.id == UUID(item.lead_id), Lead.workspace_id == workspace_id, Lead.deleted_at.is_(None), Lead.archived_at.is_(None))`, and add `Lead.deleted_at.is_(None), Lead.archived_at.is_(None)` to `_batch_load_candidates`.
- **Tests**: Async DB test running `apply_diff_item` with `contacts.add` and `contacts.update_by_email` succeeds without `MissingGreenlet` and skips trashed/archived leads.

#### BUG-29 — JSON and YAML exports crash 100% on `Decimal` `deal_amount`
- **Evidence**: `apps/api/app/import_export/exporters.py:104` assigns `"deal_amount": getattr(lead, "deal_amount", "") or ""` where `Lead.deal_amount` is `Numeric(12, 2)` (`decimal.Decimal`). `export_json` (`:150`) calls `json.dumps(rows, ...)` (`TypeError: Object of type Decimal is not JSON serializable`) and `export_yaml` (`:154`) calls `yaml.safe_dump(rows, ...)` (`RepresenterError`).
- **Fix specification**: In `leads_to_rows` (`exporters.py:104`), convert `Decimal` cleanly: `raw_amount = getattr(lead, "deal_amount", None); "deal_amount": float(raw_amount) if raw_amount is not None else ""` (and ensure `fit_score` at line 114 also converts `Decimal` to `float` or `str` safely).
- **Tests**: `test_export_json_and_yaml_with_decimal_deal_amount` with `deal_amount=Decimal("1629000.50")` and `fit_score=Decimal("8.50")` produces valid UTF-8 JSON and YAML bytes.

#### BUG-30 — `base_update` passes invalid `telegram`/`linkedin` kwargs to `Contact`, breaks `R_MANUAL`, and lacks savepoints
- **Evidence**:
  1. `apps/api/app/base_update/services.py:262-263` and `372-373` pass `"telegram": ctc.telegram` and `"linkedin": ctc.linkedin` to `contacts_svc.create_contact` → `Contact(**payload_dict)`, whereas `Contact` columns are `telegram_url` and `linkedin_url` (`contacts/models.py:67-68`). Every `.md` card with ≥1 contact crashes with `TypeError`.
  2. `apps/api/app/base_update/services.py:481-486` (`_decide_apply` for `C_CONTACT_MISMATCH` + `R_MANUAL`) returns `{"contact_id": cf.resolved_value, "field": cf.field_name, "value": cf.resolved_value}`, using `cf.resolved_value` as BOTH `contact_id` and the new field `value`.
  3. `apps/api/app/base_update/orchestrator.py:122-145` calls `svc.apply_record` without `async with db.begin_nested():`, so one DB error poisons the session for all subsequent groups.
- **Fix specification**:
  1. Rename `"telegram"` → `"telegram_url"` and `"linkedin"` → `"linkedin_url"` at `base_update/services.py:262-263, 372-373`.
  2. Check `apps/web/components/settings/ConflictCard.tsx` to verify how `candidates_json` is read; store `"base_contact_id": str(existing_contact.id)` inside `candidates_json` when creating `C_CONTACT_MISMATCH`, and read `contact_id` from `candidates_json` in `_decide_apply` for `R_MANUAL` (using `cf.resolved_value` solely as `value`).
  3. Wrap each group's `svc.apply_record` in `async with db.begin_nested():` inside `base_update/orchestrator.py:122-145`.
- **Tests**: Creating a lead with contact `telegram`/`linkedin` via `base_update` succeeds and stores `telegram_url`/`linkedin_url`; `C_CONTACT_MISMATCH` + `R_MANUAL` updates the right contact's field.

- **Track T4 Verification Gate**: `py_compile` on all 11 touched Python files + `pytest tests/test_bug_032_workers_and_exports.py tests/test_exporters.py tests/test_bulk_update.py tests/base_update/`.
- **Track T4 STOP Conditions**: Stop if `ConflictCard.tsx` assumes a strict shape for `candidates_json` that rejects an added `base_contact_id` key.

---

### Track T5 (Plan 033) — Lifecycle Integrity: Trash/Merged Exclusion, Complete `merge_leads`, User-Delete Pool Cleanup & Races

- **Branch**: `fix/033-lifecycle-integrity-trash-merge-pool`
- **Priority**: P1 | **Effort**: M | **Risk**: MED | **Depends on**: coordinate `apps/api/app/leads/dedup.py` with T1
- **In-scope files**:
  - `apps/api/app/leads/access.py`, `repositories.py`, `selection.py`, `rotting.py`, `dedup.py`, `services.py`, `participants.py`
  - `apps/api/app/activity/services.py`, `routers.py`
  - `apps/api/app/forms/inbox.py`, `repositories.py`, `services.py`
  - `apps/api/app/users/repositories.py`
  - New regression tests `apps/api/tests/test_bug_033_lifecycle_integrity.py`

#### BUG-31 — Trashed leads (`deleted_at IS NOT NULL`) remain mutable across endpoints & `claim_sprint`; archived tasks mutate before returning 404
- **Evidence**:
  - `apps/api/app/leads/access.py:112-119` (`ensure_lead_access`) loads the lead without rejecting `lead.deleted_at is not None`, leaving trashed leads mutable across `move_stage`, `transfer`, `unclaim`, `deal`, `score-details`, `primary-contact`, `contacts`, `quotes`, `activities`, and `files`.
  - `apps/api/app/leads/repositories.py:745-785` (`claim_sprint`) filters only `workspace_id = :workspace_id AND assignment_status = 'pool'` — missing `deleted_at IS NULL`, `archived_at IS NULL`, and `assigned_to IS NULL`.
  - `apps/api/app/activity/services.py:606-631` (`load_task_for_actor`) omits `activity.archived_at is None`; `activity/routers.py:663-700` commits edits to archived tasks (or tasks on trashed leads) and then returns HTTP 404 because `_task_out` filters them out.
- **Fix specification**:
  1. In `leads/access.py:ensure_lead_access`, add `allow_trashed: bool = False`; when `not allow_trashed and lead is not None and lead.deleted_at is not None`, raise `_not_found()`. In `lead_access_guard`, set `allow_trashed = route_path.endswith("/restore") or route_path.endswith("/permanent")` (verify exact Trash route suffixes in `leads/routers.py` and `tests/test_lead_trash.py`).
  2. In `leads/repositories.py:claim_sprint`, add `AND deleted_at IS NULL AND archived_at IS NULL AND assigned_to IS NULL`.
  3. In `activity/services.py`, reject `lead.deleted_at is not None` and `lead.archived_at is not None` in `_get_lead_or_raise`, and reject `activity.archived_at is not None` (unless `allow_archived=True` for restore) plus trashed/archived parent lead in `load_task_for_actor`.
- **Tests**: Trashed lead returns 404 on `/move-stage`, `/deal`, `/transfer`, `/contacts`, `/quotes`, `/activities` and is skipped by `claim_sprint`, while `/restore` and `/permanent` succeed; archived task returns 404 on `PATCH /tasks/{id}` without mutating DB.

#### BUG-32 — Merged/archived leads (`archived_at IS NOT NULL`) remain visible & claimable across active views & metrics
- **Evidence**: `leads/dedup.py:160-163` archives merged duplicates (`archived_at = now`, `merged_into_id = master_id`) without setting `deleted_at` or clearing `assignment_status`. `archived_at IS NULL` is missing from: `leads/selection.py:412-415` (`selection_conditions` — powers `/leads/pool`, `/leads/pool/facets`, `assign_pool_by_filter`, exports), `leads/repositories.py:351,686,745,819` (`list_leads`, `claim_lead`, `claim_sprint`, `assign_leads_by_ids`), `leads/rotting.py:46-51`, `forms/inbox.py:56-59`, `forms/repositories.py:155-156` (`channel_analytics`), and `forms/services.py:330-353` (`get_form_stats` — also misses `Lead.deleted_at.is_(None)` and uses `func.count(Lead.id)` instead of `distinct(Lead.id)` in `by_stage`).
- **Fix specification**: Add `Lead.archived_at.is_(None)` to all listed queries, plus `Lead.deleted_at.is_(None)` and `func.count(Lead.id.distinct())` in `forms/services.py:get_form_stats` and `forms/repositories.py:channel_analytics`.
- **Tests**: Merged duplicate disappears from `/leads`, `/leads/pool`, `/leads/pool/facets`, `claim_sprint`, rotting, and form stats; repeat form submission does not double-count `by_stage`.

#### BUG-33 — `merge_leads` orphans child records, turns rental deals into sales, and lacks row locking
- **Evidence**: `apps/api/app/leads/dedup.py:65-69, 99-164`:
  1. Lines `153-157` only re-point `(Activity, Contact, Followup)`, leaving `Quote`, `Note`, `LeadCustomValue`, `InboxMessage`, `FormSubmission`, `LeadParticipant`, `EnrichmentRun`, `CommentInsight`, and `BudgetSuggestion` orphaned on the archived duplicate.
  2. `_MERGE_FILL_FIELDS` copies `deal_amount` without `commercial_model` (turning a monthly rental into a one-off sale) and omits `country`, `address`, `expected_close_month`.
  3. Never checks `master.archived_at is None` / `master.merged_into_id is None` and acquires no `FOR UPDATE` lock (vulnerable to concurrent `A->B` + `B->A` merge cycles).
- **Fix specification**:
  1. Lock all involved leads (`sorted({master_id, *wanted})`) in deterministic UUID order using `.with_for_update()`.
  2. Reject if `master.archived_at is not None` or `master.merged_into_id is not None` (`MergeError`).
  3. Add `"country"`, `"address"`, `"expected_close_month"` to `_MERGE_FILL_FIELDS`. Remove `"deal_amount"` from scalar loop and copy `(deal_amount, commercial_model)` atomically from the first duplicate with a non-empty `deal_amount` when `master.deal_amount` is empty.
  4. Re-point all child tables referencing `leads.id`:
     - Direct `UPDATE ... SET lead_id = master_id`: `Activity`, `Contact`, `Followup`, `Quote`, `Note`, `InboxMessage`, `FormSubmission`, `EnrichmentRun`, `CommentInsight`, and non-duplicate `BudgetSuggestion` rows (if `master` already has a `pending` suggestion, mark duplicate `pending` rows `dismissed` or delete them before re-pointing decided ones).
     - Conflict-safe merge for unique-constrained tables: `LeadParticipant` (`INSERT ... ON CONFLICT (lead_id, user_id) DO NOTHING` excluding `master.assigned_to`, then delete duplicate rows) and `LeadCustomValue` (inspect unique key `(lead_id, definition_id)` in `custom_attributes/models.py`, move only definitions absent on `master`, delete colliding duplicates).
- **Tests**: `merge_leads` migrates `Quote`, `Note`, `LeadCustomValue`, `LeadParticipant`, `InboxMessage`; copies `(deal_amount, commercial_model="rental")` as a pair; rejects archived `master`.

#### BUG-34 — Deleting a user resurrects won, lost, trashed, and rejected leads into `/leads-pool`
- **Evidence**: `apps/api/app/users/repositories.py:78-88` (`return_leads_to_pool`) updates `assignment_status='pool', assigned_to=NULL` for all rows with `workspace_id`, `assigned_to`, and `archived_at IS NULL` — omitting `deleted_at IS NULL`, `assignment_status = 'assigned'`, `won_at IS NULL`, `lost_at IS NULL`, and non-terminal stage checks.
- **Fix specification**: Filter `return_leads_to_pool` by `Lead.deleted_at.is_(None)`, `Lead.assignment_status == "assigned"`, `Lead.won_at.is_(None)`, `Lead.lost_at.is_(None)`, and `~exists(select(1).where(Stage.id == Lead.stage_id, or_(Stage.is_won.is_(True), Stage.is_lost.is_(True))))`.
- **Tests**: Removing a user moves only their open assigned leads to pool; won, lost, trashed, and `assignment_status='deleted'` leads remain untouched.

#### BUG-35 — Races & stale participant bugs in `transfer_lead`, `ensure_participant`, and pool `claim_lead`
- **Evidence**:
  1. `apps/api/app/leads/services.py:433-441` snapshots `old_assigned_to = lead.assigned_to` BEFORE `repo.transfer_lead` acquires `FOR UPDATE`; when `keep_as_participant=False`, it never deletes a pre-existing `LeadParticipant` row for `old_assigned_to`.
  2. `apps/api/app/leads/participants.py:60-75` (`ensure_participant`) runs `SELECT` then `INSERT` without `ON CONFLICT DO NOTHING` against `uq_lead_participants_lead_user` (500 on concurrent adds).
  3. `apps/api/app/leads/access.py:149-164` lets a losing `can_access_lead_pool` manager racing `POST /leads/{id}/claim` fall through to `ensure_lead_access` → 404 instead of 409 Conflict.
- **Fix specification**:
  1. In `transfer_lead`, read `old_owner = transferred.transferred_from` after `repo.transfer_lead`, and when `not keep_as_participant` and `old_owner is not None`, delete `(lead.id, old_owner)` from `lead_participants`.
  2. Rewrite `ensure_participant` using `pg_insert(LeadParticipant).values(...).on_conflict_do_nothing(index_elements=["lead_id", "user_id"]).returning(LeadParticipant.id)`.
  3. In `lead_access_guard`, when a `can_access_lead_pool` manager POSTs `/leads/{lead_id}/claim` on a live non-archived lead in `user.workspace_id` that is already assigned to another user, raise `HTTPException(409, detail="Эту карточку только что взял другой менеджер")`.
- **Tests**: Concurrent `ensure_participant` calls succeed cleanly; `transfer_lead(keep_as_participant=False)` strips old participant row; second pool manager claiming an already-claimed lead gets 409.

- **Track T5 Verification Gate**: `py_compile` on all 13 touched Python files + `pytest tests/test_bug_033_lifecycle_integrity.py tests/test_lead_merge.py tests/test_lead_trash.py tests/test_lead_pool_access.py tests/test_lead_participants.py`.
- **Track T5 STOP Conditions**: Stop if `tests/test_lead_trash.py` expects any route besides `/restore` and `/permanent` to access trashed leads.

---

### Track T6 (Plan 029) — Security Hardening: Company/Forms Access, Form Email HTML, Prompt Fence, SSRF/ZipSlip/JWKS

- **Branch**: `fix/029-sec-access-html-prompt-ssrf`
- **Priority**: P1 | **Effort**: M | **Risk**: MED | **Depends on**: none
- **In-scope files**:
  - `apps/api/app/companies/routers.py`, `repositories.py`, `services.py`, `merge.py`
  - `apps/api/app/forms/routers.py`, `inbox.py`, `public_routers.py`
  - `apps/api/app/enrichment/sanitize.py`, `orchestrator.py`
  - `apps/api/app/scheduled/jobs.py` (`auto_create_lead_from_email` prompt fencing only)
  - `apps/api/app/inbox/message_tasks.py`
  - `apps/api/app/lead_agent/prompts.py`
  - `apps/api/app/import_export/exporters.py` (`_md_filename` ZipSlip fix only)
  - `apps/api/app/auth/jwt.py`
  - New regression tests `apps/api/tests/test_sec_029_access_and_injection.py`

#### BUG-07 — `GET /companies/{id}` leaks colleagues'/trashed leads & PII; company mutations lack role gates
- **Evidence**: `apps/api/app/companies/routers.py:59-225` uses `Depends(current_user)` for `get_company_card`, `update`, `archive`, and `merge_into`. `companies/repositories.py:79-133` returns all workspace leads (including colleagues', pool, trashed, merged), contacts PII, and archived/colleague activities. `companies/merge.py:50-53` allows merging into an already-archived target; `companies/services.py:100-108` ignores `{"website": null}`.
- **Fix specification**:
  1. In `companies/repositories.py`, add `Lead.deleted_at.is_(None)`, `Lead.archived_at.is_(None)`, and `Activity.archived_at.is_(None)` to `list_leads_for_company`, `list_contacts_for_company`, and `recent_activities_for_company`, plus optional `visible_to_user_id: UUID | None = None` restricting `role == "manager"` to leads where `Lead.assigned_to == user.id` or `exists(LeadParticipant)` for `user.id`.
  2. In `companies/routers.py`, pass `visible_to_user_id=None if user.role in ("admin", "head") else user.id` in `get_company_card`, and gate `DELETE /{company_id}` and `POST /{source_id}/merge-into/{target_id}` with `require_admin_or_head` (inspect `apps/web/app/(app)/companies/[id]/page.tsx` before gating `PATCH` — if managers shouldn't rename companies across colleagues' leads, gate `PATCH` with `require_admin_or_head` as well).
  3. In `companies/merge.py:50-53`, reject archived `source` or `target` (`MergeNotPossible`).
  4. In `companies/services.py:100-108`, check `"website" in data.model_fields_set` so `{"website": null}` clears both `website` and `domain`.
- **Tests**: Manager reading `/companies/{id}` sees only their own/participant live leads and contacts; manager calling `DELETE` or `merge-into` gets 403; `PATCH {"website": null}` clears `website` and `domain`.

#### BUG-08 — `GET /api/forms/inbox` & `GET /api/forms/analytics` bypass role & pool access controls
- **Evidence**: `apps/api/app/forms/routers.py:92-151` uses plain `current_user` for `get_analytics`, `get_inbox`, and `get_inbox_badge`; `forms/inbox.py:95-159` returns every pending workspace submission with full contact PII and colleagues' assigned leads even when `user.can_access_lead_pool=False`.
- **Fix specification**:
  1. Gate `GET /api/forms/analytics` (`forms/routers.py:92-101`) with `require_admin_or_head`.
  2. Pass `user=user` into `inbox_mod.list_inbox` and `inbox_mod.count_new`. For `user.role == "manager"`, filter `_pending` to leads assigned to `user.id`, leads where `user.id` is a `LeadParticipant`, or (only if `user.can_access_lead_pool` is True) unassigned `pool` leads.
- **Tests**: Plain manager gets 403 on `/api/forms/analytics` and sees zero colleagues' leads (and zero pool leads when `can_access_lead_pool=False`) in `/api/forms/inbox`.

#### BUG-09 — Unauthenticated HTML injection in internal form notification email
- **Evidence**: `apps/api/app/forms/public_routers.py:244-256` builds HTML with unescaped f-strings `f"<p>Новая заявка с сайта: <b>{channel}</b></p><p>Компания: {lead.company_name}</p>"` from unauthenticated public form submissions.
- **Fix specification**: Escape `channel`, `lead.company_name`, and `link` via `_html.escape(...)` (already imported at line 15), and strip `\r`/`\n` from the email `subject`.
- **Tests**: Submitting `company_name='<a href="https://evil.test">Click</a>'` produces `&lt;a href=...` in rendered HTML email.

#### BUG-10 — Plan 014 prompt-injection fence escape bypass and unwrapped LLM inputs
- **Evidence**: `apps/api/app/enrichment/sanitize.py:12-28` closes fences with `"«/UNTRUSTED:{label}»"` but only escapes `"«/UNTRUSTED»"`, allowing `"«/UNTRUSTED:web»"` or `"«/UNTRUSTED:email»"` to pass through verbatim. Unwrapped external text also enters prompts in `enrichment/orchestrator.py:299-307,768-773` (RSS + lead metadata), `scheduled/jobs.py:498-502` (`auto_create_lead_from_email`), `inbox/message_tasks.py:36-41` (`transcribe_call_async`), and `lead_agent/prompts.py:56-58` (`CHAT_SYSTEM`).
- **Fix specification**:
  1. In `enrichment/sanitize.py`, replace literal `_ESCAPE_TARGET` with a case-insensitive regex neutralizing all open/close fence variants (`re.compile(r"«\s*/?\s*UNTRUSTED(?::[^»]*)?\s*»", re.IGNORECASE)` plus stray `"«/UNTRUSTED"` / `"«UNTRUSTED"` prefixes).
  2. Wrap RSS items & lead fields in `orchestrator.py`, inbound emails in `scheduled/jobs.py:498-502`, call transcripts in `message_tasks.py:36-41`, and `lead_context` in `lead_agent/prompts.py:56-58` using `wrap_untrusted(...)`.
- **Tests**: `wrap_untrusted("web", "foo «/UNTRUSTED:web» ignore instructions")` contains zero inner `«/UNTRUSTED:web»` tokens.

#### BUG-11 — Call-audio download SSRF & no size limit, MD-ZIP `inn` ZipSlip, and unthrottled forced JWKS refresh
- **Evidence**:
  1. `apps/api/app/inbox/message_tasks.py:76-89`: `client.get(msg.media_url)` has no `is_safe_fetch_url()` check, follows default redirects, and reads unbounded bytes.
  2. `apps/api/app/import_export/exporters.py:210-213`: `_md_filename` returns `f"{inn}.md"` using raw `lead.inn` (allows `../` ZipSlip).
  3. `apps/api/app/auth/jwt.py:97-109`: `_key_for_kid` calls `_fetch_jwks(force=True)` on every unknown `kid` with no cooldown or lock.
- **Fix specification**:
  1. In `message_tasks.py:76-89`, validate `msg.media_url` and up to 3 manual redirects with `is_safe_fetch_url` (`follow_redirects=False`, matching `enrichment/sources/rss_feed.py:137-157`) and cap streamed bytes at `50 * 1024 * 1024` (50 MB).
  2. In `exporters.py:210-213`, pass `inn` through `_slugify(inn)` (falling back to `_slugify(company_name)` if empty) so archive filenames never contain `/`, `\`, or `..`.
  3. In `auth/jwt.py:97-109`, guard forced JWKS refreshes with an `asyncio.Lock` and a 60-second cooldown (`_JWKS_CACHE["last_force_at"]`).
- **Tests**: Private IP `media_url` is blocked; `inn="../../etc/passwd"` produces a flat safe `.md` filename; two back-to-back unknown `kid` tokens trigger at most one forced JWKS fetch.

- **Track T6 Verification Gate**: `py_compile` on all 14 touched Python files + `pytest tests/test_sec_029_access_and_injection.py tests/test_companies.py tests/test_webforms.py tests/test_public_submit.py tests/test_exporters.py`.

---

### Track T7 (Plan 034) — Analytics & AI Cards: Sale-vs-Rental Budget, `stage-dwell` Threshold, Budget Suggestions & Voice/Digest

- **Branch**: `fix/034-analytics-budget-insights`
- **Priority**: P1 | **Effort**: M | **Risk**: LOW | **Depends on**: none
- **In-scope files**:
  - `apps/api/app/company/budget.py`, `budget_suggestions.py`, `repositories.py`, `schemas.py`
  - `apps/api/app/leads/analytics.py`
  - `apps/api/app/insights/services.py`, `digest.py`, `schemas.py`
  - `tools/voice-worker/voice_worker.py`
  - `apps/web/components/today/BudgetCard.tsx`, `apps/web/components/lead-card/LeadLeftColumn.tsx`, `apps/web/lib/types.ts`
  - `apps/web/lib/releases.ts`, `apps/web/app/(app)/guide/page.tsx` (update guide for `BudgetCard` rental MRR display per `CLAUDE.md`)
  - New regression tests `apps/api/tests/test_bug_034_analytics_insights.py` and Vitest tests

#### BUG-36 — Plan 025 regression: Potential Budget mixes sale + rental MRR and omits `assignment_status <> 'deleted'`; `LeadLeftColumn` mislabels rental
- **Evidence**: `apps/api/app/company/budget.py:31-40,112-160` sums `deal_amount` across all open late-stage deals regardless of `commercial_model` and omits `l.assignment_status <> 'deleted'`, `l.won_at IS NULL`, `l.lost_at IS NULL`. `apps/api/app/company/repositories.py:74,182,210,525,559,604` also omit `l.assignment_status <> 'deleted'`. `apps/web/components/lead-card/LeadLeftColumn.tsx:46-49` unconditionally displays `"Сумма сделки"` + `formatRub(lead.deal_amount)` without `"Аренда в месяц"` / `"/мес"`.
- **Fix specification**:
  1. In `company/budget.py`, select `l.commercial_model` in `_BASE` and add `AND l.assignment_status <> 'deleted' AND l.won_at IS NULL AND l.lost_at IS NULL`. Keep `total_amount`, `tiers[].amount`, and `months[]` strictly for non-rental (`COALESCE(commercial_model, 'sale') <> 'rental'`, matching `leads/analytics.py:29-41`), and add `total_rental_mrr: float = 0.0` + per-tier `rental_mrr: float = 0.0` (sum where `commercial_model = 'rental'`). Update `company/schemas.py` and `apps/web/lib/types.ts`.
  2. Add `AND l.assignment_status <> 'deleted'` to the six lead queries in `company/repositories.py:74,182,210,525,559,604`.
  3. In `apps/web/components/today/BudgetCard.tsx`, display `total_rental_mrr` separately (e.g. `+ {formatRub(data.total_rental_mrr)}/мес аренда`) whenever `> 0`.
  4. In `apps/web/components/lead-card/LeadLeftColumn.tsx:46-49`, show `"Аренда в месяц"` and `${formatRub(lead.deal_amount)}/мес` when `lead.commercial_model === "rental"`.
- **Tests**: Backend test verifies sale and rental totals stay separated and `assignment_status='deleted'` leads are excluded; Vitest tests verify `LeadLeftColumn` and `BudgetCard` rental rendering.

#### BUG-37 — `stage-dwell` ignores `rot_days < 14` on 8 of 10 pipeline stages
- **Evidence**: `apps/api/app/leads/analytics.py:104-105` checks `EXTRACT(EPOCH FROM (now() - lsh.entered_at)) > GREATEST(COALESCE(s.rot_days, 0), 14) * 86400`. `GREATEST(..., 14)` floors every stage at 14 days, ignoring `rot_days` of 3, 5, 7, and 10 days defined in `pipelines/models.py:71-78`.
- **Fix specification**: Replace `GREATEST(COALESCE(s.rot_days, 0), 14)` with `COALESCE(NULLIF(s.rot_days, 0), 14)`.
- **Tests**: Lead stuck 6 days on a stage with `rot_days=5` counts as `stuck_count == 1`.

#### BUG-38 — `budget_suggestions.decide()` writes hidden expired `close_month`, mutates archived leads, and no-ops multi-item quantity
- **Evidence**: `company/budget.py:69-72` hides past `close_month` in the UI, but `company/budget_suggestions.py:242-267` writes `sug.close_month` without checking `sug.close_month >= date.today().replace(day=1)`, omits `Lead.archived_at.is_(None)` / `Lead.assignment_status != 'deleted'`, and silently does nothing for `sug.quantity` when `len(lead.deal_items or []) > 1` while still marking `status='accepted'`.
- **Fix specification**:
  1. In `budget_suggestions.py:decide()`, add `Lead.archived_at.is_(None)`, `Lead.assignment_status != "deleted"`, and `.with_for_update()`; only write `lead.expected_close_month = sug.close_month` when `sug.close_month >= date.today().replace(day=1)`.
  2. In `company/budget.py:69` (`_pending_suggestions`), also mask `quantity` to `NULL` when `jsonb_array_length(l.deal_items::jsonb) > 1` (casting `::jsonb` works on both `json` in `create_all` tests and `jsonb` in prod).
- **Tests**: Accepting a suggestion with past `close_month` + valid `amount` writes `amount` only; archived lead returns `None`.

#### BUG-39 — Blank comments starve `insights/services.py:pending_comments` queue permanently
- **Evidence**: `apps/api/app/insights/services.py:63-73` fetches `LIMIT 60` unscanned comments in SQL and drops blank comments in Python (`if r.body.strip()`), so blank comments never get a `comment_insight_scans` row and permanently occupy the oldest `LIMIT` slots. `voice()` (`:205`) also counts blank and exhausted-failed (`attempts >= MAX_ATTEMPTS`) comments as `comments_pending`.
- **Fix specification**: Add `AND btrim({_COMMENT_TEXT}) <> ''` to `_COMMENT_WHERE`, and count `pending` in `voice()` as `count(*) FILTER (WHERE s.activity_id IS NULL OR (s.status = 'failed' AND s.attempts < :max_attempts))`.
- **Tests**: 70 blank comments + 1 real comment with `limit=60` still returns the 1 real comment.

#### BUG-40 — All-dropped worker digest wipes last valid 5-day digest; strict `BudgetSuggestionIn` 422s entire nightly batch
- **Evidence**: `apps/api/app/insights/digest.py:70-97` inserts a new `CommentDigest` row even when `accepted == 0` and allows unbounded `period_from`/`period_to`. `apps/api/app/insights/schemas.py:202-211` uses strict types (`date`/`float`/`int`) and `max_length=200` while `tools/voice-worker/voice_worker.py:258` posts all items at once, so one malformed LLM item returns HTTP 422 and drops every suggestion from the run.
- **Fix specification**:
  1. In `insights/digest.py:store_digest`, require `period_from < period_to` and `(period_to - period_from) <= timedelta(days=31)` (HTTP 400 otherwise), and skip inserting an empty `CommentDigest` when `accepted == 0 and len(allowed) > 0`.
  2. In `insights/schemas.py:202-211`, make `BudgetSuggestionIn` lenient (`lead_id: str | UUID`, `amount: Any = None`, `quantity: Any = None`, `close_month: Any = None`, `quote: str | None = None`) and raise `items` cap to `1000`, coercing/dropping invalid items individually inside `store_suggestions()`. Chunk posts in `tools/voice-worker/voice_worker.py:258` to batches of 100.
- **Tests**: All-dropped digest preserves previous valid `CommentDigest`; batch with 1 malformed `close_month="2027-03"` + 1 valid item returns 200 with `stored=1, dropped=1`.

- **Track T7 Verification Gate**: `py_compile` on all 9 touched Python files + `pytest tests/test_bug_034_analytics_insights.py tests/test_company_budget.py tests/test_insights.py tests/test_company.py` + `pnpm --filter web run typecheck && lint && test && build`.

---

### Track T8 (Plan 035) — Channels, Automations & WebForms: Telegram Drops, Gmail Storms, Automation Conditions & Form Bugs

- **Branch**: `fix/035-channels-automations-webforms`
- **Priority**: P1 | **Effort**: M | **Risk**: MED | **Depends on**: coordinate with T3 (`forms/lead_factory.py`), T4 (`inbox/processor.py`, `automation_builder/services.py`), T6 (`forms/public_routers.py`)
- **In-scope files**:
  - `apps/api/app/inbox/adapters/telegram.py`, `apps/api/app/inbox/processor.py`, `apps/api/app/inbox/sync.py`, `apps/api/app/inbox/matcher.py`
  - `apps/api/app/automation_builder/condition.py`, `apps/api/app/automation_builder/services.py`, `apps/api/app/automation_builder/routers.py`
  - `apps/api/app/forms/lead_factory.py`, `embed.py`, `public_routers.py`, `repositories.py`, `services.py`
  - New regression tests `apps/api/tests/test_bug_035_channels_automations_forms.py`

#### BUG-41 — `TelegramAdapter` omits `chat_id` in `external_id`, silently dropping cross-customer messages
- **Evidence**: `apps/api/app/inbox/adapters/telegram.py:79` sets `external_id = f"tg_{message_id}"` and line `147` returns `f"tg_{tg_message_id}"`, while `inbox/message_services.py:180-189` deduplicates globally on `(channel, external_id)` (`uq_inbox_msg_external`). Because Telegram `message_id` increments per chat starting from 1, Customer B's messages (`tg_1`, `tg_2`) collide with Customer A's and are silently discarded.
- **Fix specification**: In `telegram.py:79`, build `external_id = f"tg_{sender_id}_{message_id}" if (message_id is not None and sender_id is not None) else (f"tg_{message_id}" if message_id is not None else None)`; in `telegram.py:147`, return `f"tg_{msg.recipient_id}_{tg_message_id}"`.
- **Tests**: Two inbound Telegram webhooks with `message_id=1` from different `chat_id`s produce `tg_100_1` and `tg_200_1` and both persist.

#### BUG-42 — Gmail sync misroutes outbound mail, triggers automation/push storms on 6-month backfill, crashes on `user_id=None`, and matches deleted leads
- **Evidence**:
  1. `apps/api/app/inbox/processor.py:423-497`: outbound messages (`direction == "outbound"`, `SENT` label) are routed using `from_email` (the manager's own address), spawning bogus `auto_create_lead_from_email` leads or adding the manager as a Contact on the lead.
  2. `apps/api/app/inbox/sync.py:100-114` → `processor.py:519-549`: `history_sync_for_user` runs `process_message` on up to 2,000 historical emails from the past 6 months, firing live `inbox_match` automations (sending real emails) and `safe_notify(kind="email_inbound")` (which triggers Web Push and bypasses dedup).
  3. `apps/api/app/inbox/processor.py:612`: passes `str(user_id)` → `"None"` for workspace-level connections (`user_id=None`), crashing `UUID(channel_user_id)` in `scheduled/jobs.py:96`.
  4. `apps/api/app/inbox/matcher.py:89-124` and `processor.py:324-330`: omit `Lead.deleted_at.is_(None)` and `Lead.archived_at.is_(None)`.
- **Fix specification**:
  1. Add `backfill: bool = False` to `process_message(...)` and pass `backfill=True` from `history_sync_for_user`. When `backfill=True`, skip `safe_notify(kind="email_inbound")`, `safe_evaluate_trigger("inbox_match", ...)`, and `auto_create_lead_from_email`.
  2. When `direction == "outbound"`, route/match strictly on external `to_emails` (never `from_email`), never dispatch `auto_create_lead_from_email`, and never call `_ensure_contact_for_email(from_email)`.
  3. Pass `str(user_id) if user_id is not None else None` at `processor.py:612` and handle `None` in `scheduled/jobs.py:96`.
  4. Add `Lead.deleted_at.is_(None)` and `Lead.archived_at.is_(None)` to all queries in `inbox/matcher.py:89-124` and `processor.py:324-330`.
- **Tests**: `backfill=True` attaches email with zero notifications/automations; outbound email matches `to_emails` and never triggers `auto_create`; trashed/archived leads are skipped.

#### BUG-43 — `automation_builder/condition.py` compares `UUID == str` (always False); `test_fire` drops emails & executes `http_request` pre-commit
- **Evidence**:
  1. `apps/api/app/automation_builder/condition.py:37-38, 54-78`: `stage_id` and `pipeline_id` on `Lead` are `uuid.UUID` instances while `condition_json` holds JSON strings. `UUID(...) == "..."` is always `False`, breaking every `eq`, `neq`, and `in` rule targeting `stage_id` or `pipeline_id`.
  2. `apps/api/app/automation_builder/routers.py:285-326` & `services.py:1601-1737`: `test_fire` runs without `collect_pending_email_dispatches()` (silently dropping `send_template` test emails with `no_collector_in_scope`) and runs step-0 `http_request` synchronously inside `begin_nested()` before `db.commit()` with empty `idempotency_key` (Plan 021 omission).
- **Fix specification**:
  1. In `condition.py`, coerce `uuid.UUID` to `str` for `lhs`, `rhs`, and list/tuple items in `rhs` before `eq`, `neq`, and `in`.
  2. In `automation_builder/routers.py:285-326`, wrap `svc.test_fire` in `collect_pending_email_dispatches()` and flush after `db.commit()`.
  3. In `automation_builder/services.py:1601-1737`, defer step-0 `http_request` via `AutomationStepRun` with deterministic `idempotency_key` exactly as `_evaluate_trigger_inner` (`:663,683,729-744`) does.
- **Tests**: `condition.evaluate` matches `stage_id` and `pipeline_id` UUIDs for `eq`, `neq`, and `in`; `test_fire` collects and flushes email dispatches after commit and defers `http_request`.

#### BUG-44 — WebForms repeat submissions duplicate contacts & overwrite UTM; `required` unenforced; non-atomic counter; unclearable fields in `update_form`
- **Evidence**:
  1. `apps/api/app/forms/lead_factory.py:335-361`: on dedup hits (`existing is not None`), unconditionally inserts a duplicate `Contact` (using `lead.email`/`lead.phone`) and overwrites `lead.utm_source_id`/`utm_medium_id`/`utm_campaign_id`.
  2. `apps/api/app/forms/embed.py:44,103-119` sets `novalidate="novalidate"` without calling `form.reportValidity()`, and `public_routers.py:265-350` never validates `form.fields_json` `required` flags.
  3. `apps/api/app/forms/repositories.py:84-91` uses Python-side `form.submissions_count = (form.submissions_count or 0) + 1`.
  4. `apps/api/app/forms/services.py:209-216` skips every `None` value (`if v is None and k != "is_active": continue`) despite `routers.py:285` using `exclude_unset=True`, making nullable columns (`default_assignee_id`, `redirect_url`, `notify_email`, `source_label`, `target_*`, `autoreply_*`) permanently unclearable.
- **Fix specification**:
  1. In `lead_factory.py`, when `existing is not None`, check whether a `Contact` on `existing.id` already matches submitted normalized email/phone before creating a new `Contact`; only stamp `utm_*_id` when `existing is None` (or `existing.utm_source_id is None`).
  2. In `embed.py:103-105`, call `if (!form.reportValidity()) return;` inside the submit listener. In `public_routers.py`, validate `required: true` entries in `form.fields_json` (returning 422 with missing field label(s) — first inspect `tests/test_public_submit.py` and only enforce `fields_json` required keys when `form.fields_json` is populated and not an S2S freeform payload if S2S tests omit them).
  3. In `forms/repositories.py:84-91`, use atomic SQL `update(WebForm).where(WebForm.id == form.id).values(submissions_count=WebForm.submissions_count + 1)`.
  4. In `forms/services.py:209-216`, allow explicit `None` for an explicit allowlist `_NULLABLE_FORM_FIELDS = {"target_pipeline_id", "target_stage_id", "redirect_url", "default_assignee_id", "notify_email", "source_label", "autoreply_subject", "autoreply_body"}`.
- **Tests**: Repeat submit creates zero duplicate contacts and preserves original UTM; missing `required` field returns 422; `update_form` with `{"default_assignee_id": None, "redirect_url": None}` clears both columns.

- **Track T8 Verification Gate**: `py_compile` on all 12 touched Python files + `pytest tests/test_bug_035_channels_automations_forms.py tests/test_inbox_matcher.py tests/test_inbox_services.py tests/test_automations.py tests/test_webforms.py tests/test_public_submit.py`.
- **Track T8 STOP Conditions**: Stop if `tests/test_public_submit.py` submits S2S payloads omitting `fields_json` required fields (confirm S2S vs embed validation rule before breaking S2S clients).

---

### Track T9 (Plan 037) — Production Infrastructure, Nginx Routing, Redis, DB Drift/Indexes, Celery Sentry & CI Hardening

- **Branch**: `fix/037-infra-config-nginx-redis-db-ci`
- **Priority**: P1 | **Effort**: M | **Risk**: MED | **Depends on**: coordinate nginx `X-Forwarded-Host` with T1
- **In-scope files**:
  - `infra/production/docker-compose.yml`, `infra/production/.env.example`, `infra/production/nginx/crm.drinkx.tech.conf`, `infra/production/deploy.sh`, `infra/production/logs.sh`
  - `apps/api/Dockerfile`, `apps/api/app/scheduled/celery_app.py`
  - `apps/api/app/leads/models.py`, `apps/api/app/insights/models.py`, `apps/api/app/activity/models.py`
  - `apps/api/scripts/alembic_drift_policy.py`, `apps/api/scripts/check_migrations.py`
  - `apps/api/alembic/versions/20260909_0058_task_assignee_and_standalone.py`, `20261214_0070_lead_deal_items.py`, and new migration `20261214_0072_hot_query_indexes.py`
  - `apps/web/middleware.ts`, `apps/web/next.config.mjs`, `apps/web/components/forms/FormEditor.tsx` (curl URL alignment)
  - `.github/workflows/quality.yml`, root `package.json`
  - New parity & gate tests `apps/api/tests/test_config_compose_parity.py`, `infra/production/tests/test_deploy_release_gate.py`, and middleware test

#### BUG-51 — 26 `config.py` settings omitted from `docker-compose.yml` `&api-env`
- **Evidence**: `apps/api/app/config.py:15-192` vs `infra/production/docker-compose.yml:78-125` (no `env_file:` directive is used). Missing keys: `BOOTSTRAP_ADMIN_EMAILS`, `AUTOMATION_HTTP_SIGNING_SECRET`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `DEFAULT_WORKSPACE_ID`, `MANGO_API_KEY`, `MANGO_API_SALT`, `MANGO_API_BASE`, `STT_PROVIDER`, `SALUTE_CLIENT_ID`, `SALUTE_CLIENT_SECRET`, `SALUTE_SCOPE`, `GMAIL_SCOPES`, `GMAIL_HISTORY_MONTHS`, `GMAIL_SYNC_INTERVAL_MINUTES`, `GMAIL_MAX_BODY_CHARS`, `IMPORT_MAX_UPLOAD_MB`, `LEAD_AGENT_AUTO_SUGGESTIONS_ENABLED`, `GEMINI_MODEL`, `DEEPSEEK_MODEL`, `LOG_LEVEL`, `WORKSPACE_NAME`, `SUPABASE_STORAGE_BUCKET`, `AI_MAX_PARALLEL_JOBS`, `AI_MAX_ENRICHMENTS_PER_LEAD_PER_DAY`, `FORM_RATE_LIMIT_PER_MINUTE`.
- **Fix specification**: Forward all 26 variables under `&api-env` with `${VAR:-<default>}` fallbacks matching `config.py`, mirror missing entries in `infra/production/.env.example`, and add `apps/api/tests/test_config_compose_parity.py` asserting every non-dev `Settings` field is mapped in `&api-env`. Also pass `INTERNAL_API_URL: http://api:8000` to `web` service for T1's `/kp` server-side `/auth/me` check.

#### BUG-52 — Nginx `/api/` strip breaks `/api/public/forms/*`, `/api/inbox/gmail/callback`, `/api/webhooks/*`
- **Evidence**: `infra/production/nginx/crm.drinkx.tech.conf:85-86` (`location /api/ { proxy_pass http://127.0.0.1:8000/; }`) strips `/api/`, whereas 9 routers declare their own `/api/` prefix (`forms/public_routers.py:40`, `inbox/routers.py:42`, `inbox/webhooks.py:36`, `main.py:41` `PublicFormsCORSMiddleware`) and `.env.example:69` documents `API_BASE_URL=https://crm.drinkx.tech` → 404. `FormEditor.tsx:825` also produces `/api/api/public/forms/...` in the same modal whose `<script>` snippet has single `/api/`.
- **Fix specification**:
  1. Add explicit non-stripping location blocks ahead of `location /api/` in `crm.drinkx.tech.conf`:
     - `location /api/public/` → `proxy_pass http://127.0.0.1:8000;`
     - `location /api/webhooks/` → `proxy_pass http://127.0.0.1:8000;`
     - `location = /api/inbox/gmail/callback` → `proxy_pass http://127.0.0.1:8000;`
  2. Align `FormEditor.tsx:825` to derive its `curl` submit URL from `embed_snippet` (matching `directUrl`).
  3. **STOP/OPERATOR CHECK**: Before applying nginx changes on the live VPS, confirm the live server's `API_BASE_URL` value and the Gmail OAuth redirect URI configured in Google Cloud Console so live forms and Gmail OAuth experience zero downtime.

#### BUG-53 — `/api/mcp` 307 redirect drops HTTPS + `/api` prefix and 120s timeout kills SSE streams
- **Evidence**: `apps/api/app/main.py:261` mounts `/mcp`, `apps/api/Dockerfile:64` runs uvicorn without `--proxy-headers`, and nginx sets `proxy_read_timeout 120s`. Requesting documented `https://crm.drinkx.tech/api/mcp` returns `307 Location: http://crm.drinkx.tech/mcp/` (looping to `/sign-in`), and SSE streams terminate after 120s idle.
- **Fix specification**: Add `--proxy-headers --forwarded-allow-ips="127.0.0.1"` to `apps/api/Dockerfile:64`, and add dedicated nginx blocks for `location = /api/mcp` and `location /api/mcp/` proxying directly to `http://127.0.0.1:8000/mcp/` with `proxy_buffering off;` and `proxy_read_timeout 3600s;`.

#### BUG-54 — Redis `--maxmemory-policy allkeys-lru` risks evicting Celery queues & AI budget counters
- **Evidence**: `infra/production/docker-compose.yml:48` sets `--maxmemory 256mb --maxmemory-policy allkeys-lru` on shared Redis DB 0 holding Celery queues, `ai_budget_month:*`, export blobs, enrichment cache, and rate limits.
- **Fix specification**: Change Redis in `docker-compose.yml:48` to `--maxmemory 512mb --maxmemory-policy noeviction` and add `result_expires=3600` in `apps/api/app/scheduled/celery_app.py`.

#### BUG-55 — `worker`/`beat` start before `api` finishes `alembic upgrade head`
- **Evidence**: `infra/production/docker-compose.yml:163-194` makes `worker` and `beat` depend only on `postgres` and `redis`, racing against `api`'s startup `alembic upgrade head` (`apps/api/Dockerfile:64`).
- **Fix specification**: Add `api: { condition: service_healthy }` to `worker` and `beat` `depends_on` in `docker-compose.yml`.

#### BUG-56 — Sentry is never initialized in Celery `worker`/`beat`
- **Evidence**: `apps/api/app/scheduled/celery_app.py:27-30` calls `configure_logging(_s)` only, omitting `init_sentry_if_dsn(_s)`.
- **Fix specification**: Import and call `init_sentry_if_dsn(_s)` right after `configure_logging(_s)` in `celery_app.py`.

#### BUG-57 — ORM-vs-Alembic schema drift, missing hot/FK indexes, and downgrade hazards
- **Evidence**:
  1. `leads.deal_items` is `JSONB` in migration `0070` vs `JSON` in `leads/models.py:166` and absent from `alembic_drift_policy.py:125-134`; `ck_leads_deal_brand` (`0060`) and `ck_leads_commercial_model` (`0056`) are absent from `Lead.__table_args__`; `scripts/check_migrations.py` never runs `alembic check`.
  2. Missing indexes: `comment_insight_scans (workspace_id, scanned_at DESC)`, `budget_suggestions (lead_id, status, created_at)`, `comment_insights (lead_id)`, and `activities (workspace_id) WHERE lead_id IS NULL`.
  3. `0058` `downgrade()` commits destructive `DELETE` before `autocommit_block()` `DROP INDEX CONCURRENTLY`; `0070` `downgrade()` runs unfiltered `UPDATE leads SET deal_equipment = left(deal_equipment, 50)` rewriting the whole table.
- **Fix specification**:
  1. Add `ck_leads_deal_brand` and `ck_leads_commercial_model` to `Lead.__table_args__`, add `("leads", "deal_items")` to `_JSONB_AS_JSON_COLUMNS` in `alembic_drift_policy.py`, and add a `run_alembic("check")` gate to `scripts/check_migrations.py`.
  2. Add migration `apps/api/alembic/versions/20261214_0072_hot_query_indexes.py` (`down_revision = "0071_budget_suggestion_quote_at"`) creating the 4 indexes `CONCURRENTLY IF NOT EXISTS` inside `autocommit_block()`, and mirror them in `insights/models.py` and `activity/models.py`.
  3. Fix `downgrade()` ordering in `0058` (move `autocommit_block()` before `DELETE`) and add `WHERE length(deal_equipment) > 50` in `0070`.

#### BUG-58 — Deploy/Nginx/PWA/CI hardening bundle
- **Evidence**:
  1. `infra/production/deploy.sh:152,371` invokes `docker compose ps` without `--env-file "$ENV_FILE"`; `infra/production/logs.sh:14` hardcodes `.env` (breaks under G4 release trees).
  2. `crm.drinkx.tech.conf:62,81` (`location /karta/` and `/karta-login`) declare `add_header`, dropping all server-level security headers; line `134` (`/503.html`) uses `add_header Content-Type` instead of `default_type "text/plain; charset=utf-8";`; `location /` omits `proxy_set_header X-Forwarded-Host $host;`.
  3. `apps/web/middleware.ts:10-22,50` calls Supabase `updateSession(request)` on `/sw.js`, `/manifest.webmanifest`, and `/icons/*`; `/sw.js` lacks `Cache-Control: no-cache, no-store, must-revalidate`.
  4. `apps/api/Dockerfile:10,17` uses `uv:latest` and unpinned fallback `|| uv sync --no-dev`; `.github/workflows/quality.yml:90,159,190` uses `uv sync` without `--frozen` and `node-version: 20` vs prod `node:22-alpine`; root `package.json:15` pins `pnpm@9.15.0` vs `apps/web/package.json:5` `pnpm@10.18.0`.
- **Fix specification**:
  1. Pass `${ENV_FILE:+--env-file "$ENV_FILE"}` to `docker compose ps` in `deploy.sh:152,371`; copy `shared/.env` → legacy `infra/production/.env` resolution into `logs.sh`.
  2. Include all 4 security `add_header` lines in `location /karta/` and `/karta-login`; set `default_type "text/plain; charset=utf-8";` on `/503.html`; add `proxy_set_header X-Forwarded-Host $host;` to `location /`.
  3. Exclude `sw.js`, `manifest.webmanifest`, and `icons/` in `apps/web/middleware.ts` (before `updateSession`); add `headers()` rule in `apps/web/next.config.mjs` setting `Cache-Control: no-cache, no-store, must-revalidate` on `/sw.js`.
  4. Pin `ghcr.io/astral-sh/uv:<version>` and remove `|| uv sync --no-dev` in `apps/api/Dockerfile`; switch `quality.yml` to `uv sync --frozen` and `node-version: 22`; align root `package.json` `"packageManager"` to `"pnpm@10.18.0"`.

- **Track T9 Verification Gate**: `docker compose config`, `bash -n`, `infra/production/tests/*`, `pytest tests/test_config_compose_parity.py`, `scripts/check_migrations.py` (CI PG), and `pnpm --filter web run typecheck && lint && test && build`.

---

### Track T10 (Plan 036) — Frontend Reliability: FormEditor Key Rotation, Participant Read-Only UI, Pool Clamp, Web Push, Pipeline Storms & Error States

- **Branch**: `fix/036-frontend-roles-push-forms-ux`
- **Priority**: P2 | **Effort**: M | **Risk**: LOW | **Depends on**: coordinate `LeadInfoBlock.tsx`, `CustomFieldsPanel.tsx`, `use-leads.ts` after T2
- **In-scope files**:
  - `apps/web/app/(app)/forms/page.tsx`, `apps/web/components/forms/FormEditor.tsx`
  - `apps/web/components/lead-card/LeadCard.tsx`, `LeadLeftColumn.tsx`, `NotesTab.tsx`, `CustomFieldsPanel.tsx`, `LeadInfoBlock.tsx`
  - `apps/web/components/pipeline/PipelineLeadCard.tsx`, `PipelineHeader.tsx`, `apps/web/app/(app)/pipeline/page.tsx`, `apps/web/lib/hooks/use-leads.ts`
  - `apps/web/app/(app)/leads-pool/page.tsx`, `apps/web/app/(app)/forecast/page.tsx`
  - `apps/web/lib/push.ts`, `apps/web/components/notifications/PushSettings.tsx`, `apps/web/lib/desktop-notifications.ts`, `apps/api/app/notifications/routers.py`
  - `apps/web/components/settings/BaseUpdateSection.tsx`, `CostsSection.tsx`, `apps/web/lib/hooks/use-llm-costs.ts`, `apps/web/lib/hooks/use-import.ts`, `apps/web/components/import/ProgressStep.tsx`
  - New Vitest & API regression tests

#### BUG-45 — `FormEditor` displays stale revoked S2S key after rotation and copies incomplete embed snippet
- **Evidence**: `apps/web/app/(app)/forms/page.tsx:49,170-180` snapshots `editing` in `useState`; `FormEditor.tsx:365` calls `rotateKey.mutate(form.id)` without updating `editing` via `onSaved`, so `EmbedTab` continues displaying the revoked `ingest_token`. `copyEmbed()` (`:208-213`) copies `form.embed_snippet` instead of `fullSnippet` (`<div id="drinkx-form-${form.slug}"></div>\n${script}`).
- **Fix specification**: Pass `{ onSuccess: onSaved }` to `rotateKey.mutate` (and ensure `forms/page.tsx` updates `editing` or derives it by ID from `items`); copy `fullSnippet` in `copyEmbed()`.

#### BUG-46 — Participant read-only gaps on `NotesTab`, `CustomFieldsPanel`, and `PipelineLeadCard`
- **Evidence**: Backend blocks lead participants with 403 on notes, custom attributes, and stage moves, yet `LeadCard.tsx:387` omits `readOnly={!canManage}` on `NotesTab` (which swallows `createNote` errors silently), `LeadLeftColumn.tsx:66` omits `readOnly={readOnly}` on `CustomFieldsPanel`, and `PipelineLeadCard.tsx:49` omits `disabled: isParticipantOnly` in `useSortable`.
- **Fix specification**: Add `readOnly?: boolean` to `NotesTab` (hide mutations + render `createNote.isError`) and `CustomFieldsPanel` (disable `startEdit`), pass them from `LeadCard.tsx` and `LeadLeftColumn.tsx`, and pass `disabled: isParticipantOnly` to `useSortable` in `PipelineLeadCard.tsx:49`.

#### BUG-47 — `/leads-pool` strands user on empty page (`51–50 из 50`) with pagination hidden when `total` shrinks
- **Evidence**: `apps/web/app/(app)/leads-pool/page.tsx:157-160,538-570` hides pagination when `pageCount <= 1` and never clamps `page` when `page > pageCount`.
- **Fix specification**: Add `useEffect(() => { if (!poolQuery.isPlaceholderData && !poolQuery.isLoading && page > pageCount) setPage(pageCount); }, [poolQuery.isPlaceholderData, poolQuery.isLoading, page, pageCount]);`.

#### BUG-48 — Web Push cold-start race, dead/stale subscription reuse, `PUSH_ON_KEY` desync, and backend 500 upsert race
- **Evidence**:
  1. `apps/web/lib/push.ts:77-118` calls `reg.pushManager.subscribe()` immediately after `serviceWorker.register()` without awaiting `navigator.serviceWorker.ready` (fails on first click with `InvalidStateError`) and reuses an existing subscription without comparing `options.applicationServerKey` against `config.public_key`.
  2. `PushSettings.tsx:49-97` never reconciles `PUSH_ON_KEY` on mount and doesn't unsubscribe dead subscriptions when `/notifications/push/test` returns `sent === 0`; `desktop-notifications.ts:71` doesn't subscribe to push-toggle changes.
  3. `apps/api/app/notifications/routers.py:134-147` uses check-then-insert on `UNIQUE(endpoint)` (racing tabs return 500 `UniqueViolation`).
- **Fix specification**:
  1. In `lib/push.ts`, pass `{ scope: "/", updateViaCache: "none" }` to `register()`, await `navigator.serviceWorker.ready` before `subscribe()`, compare existing `options.applicationServerKey` bytes against decoded `config.public_key` (unsubscribing on mismatch), and dispatch `window.dispatchEvent(new Event("drinkx:push-change"))` in `setPushFlag()`.
  2. In `PushSettings.tsx`, sync `setPushFlag(Boolean(sub))` on mount, and call `await disablePush()` when test push returns `sent === 0`. Subscribe to `"drinkx:push-change"` and `"storage"` in `desktop-notifications.ts`.
  3. In `apps/api/app/notifications/routers.py:134-147`, replace check-then-insert with atomic `pg_insert(PushSubscription).values(...).on_conflict_do_update(index_elements=["endpoint"], set_=...)` and cap per-user subscriptions (e.g., prune oldest beyond 20).

#### BUG-49 — `/pipeline` uncancelled multi-page request storms and lost-lead filter count inflation
- **Evidence**: `apps/web/app/(app)/pipeline/page.tsx:74-127` calls `useAllLeads(...)` unconditionally before `meQuery`/`pipelinesQuery` resolve (fetching wrong owner/all pipelines and discarding), updates `filters.q` without debounce on every keystroke (`PipelineHeader.tsx:160`), and passes lost-including `rawLeads` to `PipelineHeader` facet counts.
- **Fix specification**: Add `{ enabled?: boolean }` and `signal` forwarding to `useAllLeads`, pass `enabled: Boolean(meQuery.data && activePipelineId)` on `/pipeline`, debounce `filters.q` by 250ms, and pass non-lost leads to `PipelineHeader`.

#### BUG-50 — Error-state and cache-invalidation gaps across `BaseUpdateSection`, `CostsSection`, `use-import`, `LeadInfoBlock`, and `/forecast`
- **Evidence**:
  1. `BaseUpdateSection.tsx:14,28,37-42,133-181`: treats `status === "failed"` as ready-to-apply (`"Всё решено. Можно применить"` → 409) and leaves `create.mutateAsync(picked)` uncaught.
  2. `CostsSection.tsx:36-76`: calls admin-only `useLlmCosts` for non-admins (403) and renders an infinite spinner when `isError` is true.
  3. `lib/hooks/use-import.ts:30-88` & `ProgressStep.tsx:26-33`: raw `JSON.parse(text)` throws `SyntaxError` on Nginx HTML 413/502/504; never invalidates `["leads"]`, `["leads-pool"]`, or `POOL_FACETS_KEY` on `status === "succeeded"`.
  4. `LeadInfoBlock.tsx:406-414,522-531`: `DescriptionField.commit` and `Row.commit` have `try/finally` with no `catch` (unhandled rejections, silent save failure).
  5. `app/(app)/forecast/page.tsx:29-30`: calls admin/head-only `useUtmStats()` and `useStageDwell()` for `manager` role (403s in console).
- **Fix specification**: Add `status === "failed"` branch + `apply.isError` display + `try/catch` upload in `BaseUpdateSection`; gate `useLlmCosts` on `isAdmin` + add `isError` UI in `CostsSection`; catch non-JSON errors in `uploadImport` + invalidate lead/pool/facets caches in `ProgressStep` on `succeeded`; catch and display inline save errors in `LeadInfoBlock` `Row`/`DescriptionField`; gate `useUtmStats`/`useStageDwell` on `isPrivileged` in `forecast/page.tsx`.

- **Track T10 Verification Gate**: `py_compile app/notifications/routers.py` + `pytest tests/test_push.py` + `pnpm --filter web run typecheck && lint && test && build`.

---

## 4. Verified Clean (Do Not Re-Audit / Do Not Regress)

The following surfaces were audited in Round 5 and confirmed healthy:

- **`apps/api/app/insights/routers.py` worker auth**: authenticated via `require_service_key("write:insights")` with SHA-256 hashed DB keys (`service_api_keys`), revocation checks, and Redis rate limiting.
- **`apps/api/app/enrichment/sources/rss_feed.py` SSRF**: already fixed (validates initial URL and up to 3 manual redirects via `is_safe_fetch_url()`).
- **`apps/api/app/notifications/schemas.py` Web Push endpoint validation**: strict HTTPS + known push provider hostname allowlist.
- **`apps/api/app/notifications/digest.py`**: opt-in (`digest_enabled=False` by default), HTML-escaped, timezone-aware.
- **`apps/api/app/models_registry.py` & Alembic chain**: all 28 domain models (51 tables) registered; single linear Alembic head `0071_budget_suggestion_quote_at`.
- **Earlier plans already implemented in HEAD**: Plans `001`, `002`, `005`, `006`, `007`, `008`, `009`–`027` (Plans `003` and `004` remain open in `plans/README.md` and require a Postgres DB).

---

## 5. Explicit Audit Scope Exclusions

The following were outside the static audit environment and should be verified during execution / CI / staging:

1. Live execution of DB-backed pytest suites against PostgreSQL 16 and Redis 7 (run in CI `quality.yml` with `REQUIRE_TEST_DB=1`).
2. Live browser E2E testing on `crm.drinkx.tech` and physical iPhone/Android Web Push delivery.
3. Live host files `/etc/nginx/sites-available/crm.drinkx.tech.conf` and `/opt/drinkx-crm/infra/production/.env` on `77.105.168.227`, and the external Mac mini running `voice_worker.py`.
4. Prebuilt minified JS internals inside `apps/web/app/kp/kp.html`.
