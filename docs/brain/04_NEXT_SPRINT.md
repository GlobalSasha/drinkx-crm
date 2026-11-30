# Next Sprint — CEO Overview (role-based /today) + extensible lead sources

**Status:** 🟢 ACTIVE — start at **Sprint CEO** below (the Odoo-reuse sprint G1–G5 is DONE,
kept below as record). **Alembic head `0056`. Next free index `0057`.**
**Prev:** Odoo-reuse arc — 8 PRs (#102–#109) shipped. Full record in `00_CURRENT_STATE.md`
(section «Odoo-reuse arc + test CI (2026-06-04)»). Sprint 3.5 (Production Polish v2)
and Website Leads Intake are done; their record is in git history + `00_CURRENT_STATE.md`.

> **Актуализация 2026-09-22 (аудит).** Alembic head в репозитории —
> `0058_task_assignee_and_standalone` (в проде накатан `0057`; `0058` лежит в
> цепочке `0056 → 0058 → 0057`, поэтому по именам файлов она читается не по
> порядку). Спринт «Руководитель отдела продаж» ниже фактически закрыт и в
> проде — чекбоксы остались непротиснутыми, и по протоколу «взять первый
> `- [ ]`» можно переделать уже сделанное. Артефакты аудита (ARCH-01..05,
> TASK-01..03, DEV-01/02, SEC-D0..D4) лежат вне репозитория, в scratchpad
> программы; сюда перенесены только правки кода и документации.

---

## Sprint — мобильная версия для менеджеров (план 22.11.2026)

План, тесты и проверенные факты — `docs/MOBILE_MANAGER_PLAN.md`.

**Ф1.1 — новые виды уведомлений (бэкенд)**
- [x] `lead_inbound` вместо `system` для заявок с форм; админ = владелец → одно уведомление.
- [x] `email_inbound` владельцу лида на новое входящее письмо (`processor.py`, ветка inbound).
- [x] Оба вида — в `DEDUP_EXEMPT_KINDS`; тесты из плана.

**Ф1.2 — колокольчик**
- [x] Обновление при возврате на вкладку / фокусе / восстановлении сети.
- [x] Счётчик в заголовке вкладки; подписи новых видов.

**Ф1.3 — карточка лида на телефоне**
- [x] Липкая нижняя строка: Позвонить · Комментарий · Задача · Стадия.
- [x] Композер над клавиатурой, Enter = новая строка на сенсорном экране, черновик не теряется.

**Ф1.5 — (если останется время) системные уведомления на компьютере**
- [x] Кнопка разрешения, окошко для новых заявок и писем, без дублей.


**Фаза 2 — телефон как основной инструмент**
- [x] Нижнее меню на телефоне: Сегодня · Лиды · Задачи · Ещё (в карточке лида скрыто).
- [x] «Мои лиды»: вид «Срочные» (просроченные → сегодня → дальше → без срока → нет задачи), строка задачи, кнопка звонка; `GET /leads` отдаёт `next_task_due_at`, `has_open_task`, `primary_contact_phone`.
- [x] «Как прошёл звонок?» после возврата со звонка: ответ заполняет композер, сохраняет менеджер.
- [x] «Написать» в карточке: почта и Telegram основного контакта.
- [x] Шапка воронки на телефоне без импорта, экспорта и фильтров сегмента/города.

**Фаза 3 — уведомления при закрытой CRM (Web Push)**
- [x] `push_subscriptions` (миграция `0062`), `/notifications/push/{config,subscription,unsubscribe,test}`; адрес подписки — только настоящие push-сервисы.
- [x] Отправка Celery-задачей `send_push` только после COMMIT; виды: заявка, письмо, упоминание, задача, выдача лидов; мёртвые подписки удаляются.
- [x] Установка на экран «Домой»: манифест, иконки, `sw.js` без офлайн-кеша.
- [x] Блок «Уведомления на этом устройстве» в колокольчике; на iPhone в Safari — инструкция.
- [ ] Проверить доставку на iPhone и Android после выкладки.
  > Ключи выданы 22.11 в `/opt/drinkx-crm/infra/production/.env` (папки `shared/` на сервере нет, `deploy.sh` читает этот файл). Ждём слияния #239.
---

## Ad hoc — источник лида по метке с сайта (G1, 30.11.2026)

- [x] `lead_sources.utm_key` (миграция 0067): заявка с формы с совпавшим
      `utm_source` получает этот источник; поле в «Настройки → Источники лидов».
- [ ] Завести в настройках прода: Инстаграм, Телеграм-канал, Ютуб обзор,
      Статья в СМИ, Лид-магнит; метки — для трёх последних (решает маркетинг).
---

## Ad hoc — G1: штатное AI-обогащение (19.10.2026)

- [x] Перейти на доступные MiMo 2.6 Flash/Pro и явно отключать thinking
      для ограниченного бюджета JSON-ответа; отклонять пустые и обрезанные ответы.
- [x] Сохранять существующие данные при некорректном/пустом JSON, проверить
      провайдер, оркестратор и штатный запуск из карточки.
- Публикация разрешена пользователем. Production compose использует обновлённые
  имена моделей по умолчанию (явных переопределений в env нет); после релиза
  проверить кнопку и итоговый статус на сайте.

## Ad hoc — сворачиваемые фильтры базы лидов (G2, 12.10.2026)

- [x] На узком экране скрыть фильтры при открытии страницы; оставить поиск
      и кнопку «Фильтры» со счётчиком активных условий без текстового поиска.
- [x] Раскрытие и сворачивание сохраняют выбранные условия; на широком
      экране фильтры всегда раскрыты. Кнопка поддерживает `aria-expanded`.
- [x] Проверка: 27 тестов базы лидов, TypeScript, ESLint, Next.js build;
      браузер на 320/390/430/812/1440 px, вид менеджера, первый лид на экране,
      счётчик, сохранение условий, поиск и сброс, отсутствие переполнения.
- [x] Публикация разрешена владельцем 12.10.2026; выпуск через PR и проверки.

## Ad hoc — мобильная кнопка базы лидов (G2, 12.10.2026)

- [x] На экранах до 1024 px разместить «Взять в работу» под названием
      компании: без горизонтальной прокрутки, с переносом длинных названий
      и источников; Tier рядом с названием, галочки в одной колонке.
- [x] Проверить браузером 320/390/430/812 px и 1440 px: границы всех кнопок,
      ширина таблицы, центры галочек; отдельно вид менеджера на телефоне.
- [x] Локально: TypeScript, ESLint, 25 тестов базы лидов и Next.js build.
- [x] Публикация разрешена владельцем 12.10.2026; выпуск через PR и проверки.

## Ad hoc — UI базы лидов (G2, 12.10.2026)

- [x] Выровнять шапку `/leads-pool`: действия и два ряда фильтров,
      одинаковая высота контролов; контактные условия переносятся вместе.
- [x] Выровнять галочки заголовка и строк; выделить заголовки таблицы жирным.
- [x] Заменить надпись логотипа на `DrinkX` в меню и мобильной шапке.
- [x] Локальная проверка: TypeScript, ESLint, 25 тестов базы, Next.js build;
      браузер — широкий экран и 390 CSS px, выбор строки, центры галочек,
      высота контролов и жирность заголовков. Данные для просмотра — тестовые.
- [x] Публикация разрешена владельцем 12.10.2026; выпуск через PR и проверки.

## Ad hoc — G1: доступ менеджеров к свободной базе лидов

- [x] Переключатель «Доступ к базе лидов» в «Настройки → Команда» для
      админа и руководителя. Разрешённый менеджер видит свободную базу,
      открывает карточки в режиме просмотра и берёт лиды только себе.
      Отзыв закрывает базу, сохраняя уже назначенные лиды. Серверная
      проверка прав, журнал изменений и локальные проверки обязательны.
      Поведение согласовано владельцем 12.10.2026;
      подробности — `docs/LEAD_POOL_ACCESS_PROPOSAL.md`.
      Проверено локально: 88 API-тестов (69 с PostgreSQL, без пропусков),
      60 интерфейсных тестов, typecheck, lint без ошибок, Next.js build,
      py_compile и реальная миграция `0057 → 0059` с откатом.
      Зависимости проверочного окружения установлены по неизменённым lockfile
      в `/tmp`, поскольку чтение библиотек в Desktop зависало;
      исходники сверены с рабочей копией. Публикация не выполнена.

---

## Sprint — Руководитель отдела продаж (раздача базы + задачи команде)

Роль `head` («Руководитель») уже была в коде: панель команды, формы,
автоматизации, передача чужих лидов. Не хватало двух вещей — раздать базу
конкретному менеджеру и поставить ему задачу. Спринт достраивает обе.

**G1 — выдача лидов из базы (бэкенд)**
- [ ] `POST /leads/assign` (admin/head): режим списка id и режим «N по фильтру
      из пула». Перехват чужой карточки сохраняет прежнего владельца в
      `transferred_from`; фильтр-режим пул не покидает.
- [ ] Одно уведомление `leads_assigned` на пачку (снято часовое окно
      дедупликации), запись `lead.assign_batch` в журнал, `lead_assigned` в ленту лида.

**G2 — выдача лидов (интерфейс)**
- [ ] `/leads-pool`: выделение строк галочками + панель «Выдать менеджеру».
- [ ] Модалка выдачи: выбор менеджера, режим «выделенные» / «N по фильтру».
- [ ] «Назначить» в карточке лида для руководителя.

**G3 — задачи с исполнителем (бэкенд)**
- [ ] Миграция `0058`: `activities.assignee_user_id`, `activities.workspace_id`
      (backfill из `leads`), `activities.lead_id` → nullable (задача без лида).
- [ ] `/me/tasks` отдаёт и назначенное лично, не только задачи по своим лидам.
- [ ] `GET /tasks` для руководителя: фильтр по исполнителю и статусу.

**G4 — задачи (интерфейс)**
- [ ] `/tasks`: вкладки «Мои» / «Поставлено мной» / «Команда» (для head).
- [ ] «Новая задача» с выбором исполнителя и необязательным лидом.

---

## Ad hoc — модель сделки «Продажа / Аренда»

- [x] Добавить `leads.commercial_model` (`sale` / `rental`, nullable для старых лидов)
      миграцией `0056`; сохранить прежний `deal_type` как отдельную классификацию.
- [x] В карточке лида добавить «Модель сделки» и менять смысл подписи `deal_amount`:
      полная сумма продажи либо аренда в месяц.
- [x] Добавить API-валидацию и тест сохранения модели вместе с суммой.

---

## Ad hoc — алерт «не работает с лидами» на панели менеджеров

- [x] Починить дату «был активен»: брать самый свежий сигнал (вход / действие
      по лиду), а не первый непустой. Старый `or` выбрасывал дату входа, если
      у менеджера было хоть одно действие, — 21.07.2026 панель писала
      «Кирилл не заходил 12 дней», хотя он был в CRM 20 минут назад.
- [ ] Вернуть потерянный полезный сигнал отдельным типом алерта: «N дней не
      трогает лидов» (считается по `max(activities.created_at)`, порог — те же
      48 часов). Сейчас после фикса эта информация из плашек ушла и видна
      только как «Действий всего: 0» на карточке.
      Место: `alerts` в `app/company/services.py::managers`, отрисовка —
      `alertText` в `components/today/TeamOverview.tsx`.

---

## Ad hoc — доступ в CRM только по приглашению

- [x] Сохранить вход всем существующим пользователям, но запретить создание нового
      пользователя без ожидающего приглашения на ту же почту.
- [x] Применять выбранную в приглашении роль; повторное приглашение снова открывает
      доступ ранее удалённому сотруднику.
- [x] До загрузки CRM проверять доступ через `/auth/me`; при отказе завершать сессию
      и показывать понятное сообщение на странице входа.
- [x] Запретить публичной форме magic link автоматически создавать аккаунты.

---

## Sprint CEO — обзорный /today для руководителя + расширяемые источники лидов

**Why:** руководителю (`role` = `head`/`admin`) нужен НЕ операционный «мой день», а сводка
по **входящему потоку заявок**: сколько лидов, откуда, конверсия с рекламы, по дням, у кого
в работе, что висит без движения. Сделки идут редко и долго — выручку/forecast наверх НЕ тащим.
Концепт утверждён на моках (см. сессию 2026-06-29). Решения: **плоский список источников**,
порог «без движения» = **7 дней** без касания, «конверсия с рекламы» = заявка → **квалификация**
(лид вышел из первой/intake-стадии), считаем по источникам с `is_paid=true`.

**Build foundation first (источники), then the dashboard** — дашборд группирует по `source_id`.

### CEO-G1 — Справочник источников `LeadSource` (backend) ⭐ фундамент
Сейчас `lead.source` — свободный текст (`String(60)`, [leads/models.py:98]) и в форме не
заполняется. Делаем настраиваемый справочник по образцу Pipeline/Stage + каталога.
- [x] Новый пакет-домен `app/lead_sources/` (models/schemas/repositories/services/routers),
      по образцу `app/utm/`. Модель `LeadSource`: `id`, `workspace_id` (FK + unique
      `(workspace_id, name)`), `name`, `is_active`, `is_paid`, `is_system`, `sort_order`,
      timestamps. `DEFAULT_LEAD_SOURCES` в models.py.
- [x] Миграция `0051_lead_sources`: создать `lead_sources` + `leads.source_id` (nullable FK →
      SET NULL, index) + сид дефолтов для всех существующих воркспейсов (INSERT…SELECT,
      ON CONFLICT DO NOTHING). Старый текстовый `leads.source` не трогаем.
- [x] Seed-дефолты при bootstrap воркспейса (`app/auth/services.py`, рядом с `DEFAULT_STAGES`):
      Яндекс Директ (paid+system), Сайт (system), Выставка, Холодный обзвон, Реферал.
- [x] CRUD `/api/lead-sources`: GET list (`?active_only` для формы, любой авторизованный),
      POST/PATCH/DELETE под `require_admin_or_head`; DELETE → 409 при `is_system`.
- [x] DB-backed тест `tests/test_lead_sources.py`: seed-идемпотентность, create+unique-конфликт,
      list active_only, delete system→409 / custom→ok. Локально нет PG → скип; пойдут в CI.

### CEO-G2 — Источник в форме лида (full-stack)
- [x] `LeadCreate`/`LeadUpdate` принимают `source_id` (Optional); persist в `leads.source_id`
      (через `model_dump` — доп. кода в сервисе не нужно). `LeadOut.source_id` тоже отдаётся.
- [x] `CreateLeadModal` — поле «Откуда появился лид»: дропдаун из `GET /lead-sources?active_only=true`
      (хук `use-lead-sources.ts`), проброс `source_id` в create. Необязательное.
- [x] Pre-PR (frontend): `npm run typecheck` ✓ + `npm run lint` (0 errors) ✓ + `pnpm build` ✓.

### CEO-G3 — Settings → «Источники лидов» (frontend)
- [x] Раздел `LeadSourcesSection` в `/settings` (icon Megaphone) по образцу `CatalogSection`:
      список (вкл. неактивные), add/rename/toggle active/paid, delete. Gated `role in (admin, head)`.
      `is_system` → бейдж «системный» без кнопки удаления.

### CEO-G4 — Агрегаты для дашборда (backend)
- [x] Новый домен `app/company/` (schemas/repositories/services/routers).
      `GET /api/company/summary?period=week|month` → пульс (сегодня/вчера/7д/средн.в день),
      `stuck_count` (open assigned, non-terminal, `COALESCE(last_activity_at,created_at)` >7д),
      конверсия с рекламы (paid: stage.position>0 ÷ всего за период), `sources[]` (count+conversion),
      `daily[]` за 14 дн. по `source_id`. «Квалификация» = вышел из intake (position 0).
- [x] `GET /api/company/attention` → `stuck[]` (top-30: компания, источник, менеджер, days_idle) +
      `managers[]` (в работе / новых за неделю / зависших), всё raw-SQL по образцу `team/*`.
- [x] Оба под `require_admin_or_head`. DB-тест `tests/test_company.py` (2 теста; скип без PG, в CI).

### CEO-G5 — Обзорный /today по роли (frontend) ⭐ цель
- [x] `/today` → `TodayRouter` по `useMe().role`: head/admin видят `<CeoOverview />`, менеджеры —
      прежний `<TodayPageInner />`. Один роут, разветвление по роли.
- [x] `CeoOverview` ([components/today/CeoOverview.tsx]) по утверждённому макету: тумблер неделя/месяц ·
      пульс (4 числа) · заявки по дням (стек по источникам, recharts) · откуда пришли + конверсия ·
      по менеджерам (клик → /team/[id]) · без движения (клик → /leads/[id]). Хук `use-company.ts`.
- [x] Pre-PR (frontend): `npm run typecheck` ✓ + `npm run lint` (0 errors) ✓ + `pnpm build` ✓.

> Отложено (НЕ в этом спринте): AI-дайджест дня, воронка лид→КП→сделка, прогресс к плану/квоте
> (модель `Quota` есть, но без эндпоинтов), разбивка внутри источника, workspace-wide лента
> событий. Плейсхолдеры под AI-дайджест/план можно оставить в макете.

---

## Record — Odoo-reuse sprint (G1–G5, DONE)

---

## Context — read before touching code

- **Backend already shipped (in prod):** phone E.164 normalization; lead duplicate
  **detection** (`GET /leads/{id}/duplicates`) + **merge** (`POST /leads/{id}/merge`,
  soft/reversible via `leads.merged_into_id`); UTM dictionaries auto-resolved on form
  submit (`leads.utm_source_id/medium_id/campaign_id`). New code lives in
  `app/common/phone.py`, `app/common/email.py`, `app/leads/dedup.py`, `app/utm/`.
- **Alembic head `0045`. Next free index `0046`.**
- **Test CI now exists** — `.github/workflows/test.yml` (postgres:16). Every PR touching
  `apps/api/**` runs pytest. Write DB-backed integration tests with the `db` / `workspace`
  fixtures + `@skip_no_pg` (see `tests/test_utm.py`, `tests/test_lead_merge.py` for the
  pattern). Push → watch the «Tests (api)» check green before merging.
- **Merge to `main` auto-deploys to prod.** Always: branch → PR → CI green → merge.

---

## Scope (gated — pick top-down)

### G1 — Dedup merge UI  ⭐ highest value
The merge backend is live but unreachable from the app. Build the human-in-the-loop UI.
- [x] On LeadCard, a «Найти дубли» action → `GET /leads/{id}/duplicates` → list candidates
      (company, email domain, phone, city). Empty → nothing shown.
- [x] «Объединить» → confirmation modal: the current lead is the master; user picks which
      duplicates → `POST /leads/{id}/merge {duplicate_ids}` → toast + refresh.
      **Never auto-merge** (anti-pattern #4 — human confirms).
- [x] On a lead that absorbed dups, show a «← объединён из N» note (read it from the
      `system` audit Activity the merge writes).
- Frontend only (backend done). Pre-PR: `npm run typecheck` + `npm run lint` + `pnpm build`.

### G2 — UTM channel analytics
UTM dims now land on leads. Surface «какой канал приносит сделки».
- [x] `GET /api/leads/utm-stats` (or under `/forms`) — GROUP BY source → `{leads, won, sum}`.
      DB-backed test.
- [x] A «Каналы привлечения» table card on `/forecast` (or `/forms`).

### G3 — Backfill normalized columns
Existing rows have NULL `phone_e164` / `email_normalized` / `email_domain_criterion`
(they fill only on next save). UTM ids likewise only on new form leads.
- [x] One-off Celery task (or `scripts/…`) iterating leads + contacts, re-deriving the keys
      via `app.common.phone.to_e164` + `app.common.email.normalize_email/email_domain_criterion`.
      Idempotent; batch-commit. DB-backed test on a few rows.
      Done: `app/common/backfill.py` core + `app.scheduled.jobs.backfill_normalized_keys`
      manual-trigger task + 4 DB-backed tests. UTM-id backfill left out of scope (needs the
      form_submissions.utm_json join — separate follow-up if wanted).

### G4 — UI consistency fixes 3–5 (from the UI plan)
- [x] One shared empty-state component used everywhere (replace ad-hoc divs e.g. `/team`).
      Done: `/team` access-denied + no-members states now use the shared `Empty`.
- [x] Lint rule banning arbitrary Tailwind sizes (`text-[28px]`, `border-[1.5px]`) — use the scale.
      Done: local `drinkx/no-arbitrary-px` at **warn** level (flags new ones, doesn't break the
      build). The ~235 pre-existing usages are deliberately left untouched — see BACKLOG #3.
- [~] Break the 617-line `LeadCard` header + the `leads/[id]` / `companies/[id]` detail pages
      into reusable sections and wrap them in `PageContainer` — **deferred to BACKLOG #3**.
      These are bespoke full-bleed layouts (own sticky header); wrapping/splitting risks visual
      regressions on the most-used screen with no E2E. Do it as its own PR with preview checks.

### G5 — Finish the 2 quarantined tests  (needs a local Postgres)
In `apps/api/tests/conftest.py` → `_KNOWN_PRE_EXISTING_FAILURES`:
- [x] `test_inbox_matcher::test_processor_creates_activity_on_high_confidence_match` — the
      attach_to_lead path fans out to Automation Builder + Celery (imported in-function in
      `app/inbox/processor.py`); the broad `try/except` swallows the failure. Mock the
      collaborators (`safe_evaluate_trigger`, `collect_pending_email_dispatches`,
      `lead_agent_refresh_suggestion`) so the path returns True, then remove the quarantine entry.
- [x] `base_update/test_e2e::test_e2e_extract_match_apply` — root cause was NOT a moved flow:
      the shared `pipeline` fixture is stale (Sprint 2.4 made the default pipeline a
      workspace FK + first stage `position == 0`). Without that, `get_default_first_stage`
      returns None and `apply_record` bails to ACTION_CONFLICT before creating the lead. Fixed
      in-test (set `workspace.default_pipeline_id` + `stage.position = 0`); un-quarantined.
- Run locally: `cd apps/api && TEST_DATABASE_URL=postgresql+asyncpg://drinkx:dev@localhost:5432/drinkx_test uv run pytest`
  (needs a local Postgres — Docker `infra/docker/docker-compose.yml` or a `drinkx_test` DB).

---

## Pre-PR gates (per CLAUDE.md)

- **Frontend:** `npm run typecheck` + `npm run lint` + `pnpm build` (Next.js 15 build-time
  checks only fire during `next build`).
- **Backend:** `python -m py_compile` touched modules + `uv run alembic heads` (must be a
  single head) + push → watch the «Tests (api)» CI check go green.

## Stop-rules / anti-patterns
- Never auto-merge duplicates — human confirms (anti-pattern #4).
- Don't add entries to the xfail quarantine — fix the test instead.
- One PR per logical change; remember merge-to-`main` = prod deploy.
