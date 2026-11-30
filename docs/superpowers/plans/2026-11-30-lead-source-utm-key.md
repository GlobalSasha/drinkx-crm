# Источник лида по метке с сайта — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** У источника лида есть необязательная «метка с сайта»; новая заявка с формы с совпавшим `utm_source` получает этот источник.

**Architecture:** Колонка `lead_sources.utm_key` + частичный уникальный индекс. Сопоставление — функция в домене `lead_sources`, вызывается из `app/forms/lead_factory.py` только для нового лида без `source_id`. Настройки получают поле ввода.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, pytest (PG-тесты через `tests.conftest.POSTGRES_AVAILABLE`), Next.js 15 + TanStack Query.

**Spec:** `docs/superpowers/specs/2026-11-30-lead-source-utm-key-design.md`

## Global Constraints

- `utm_key`: до 120 символов, хранится `strip().lower()`, пустая строка → `NULL`.
- Уникальность — среди непустых в пределах workspace.
- Совпадение ищем только среди `is_active = true`.
- Миграция `0067_lead_source_utm_key`, `down_revision = "0066_lead_participants"`.
- Тексты интерфейса — по-русски, правят только admin/head.

## Review Focus

- `utm_source=" YouTube "` (регистр, пробелы) → находит источник `youtube`.
- Повтор метки при создании и при правке → 409, а не 500 от индекса.
- Склейка с существующим лидом (`existing is not None`) → источник не трогаем.
- Пустая строка в PATCH снимает метку (`NULL`), а не сохраняет `""`.
- Источник выключен → заявка остаётся «Сайт».

---

### Task 1: Модель, миграция, API справочника

**Files:**
- Modify: `apps/api/app/lead_sources/models.py`, `schemas.py`, `repositories.py`, `services.py`, `routers.py`
- Create: `apps/api/alembic/versions/20261130_0067_lead_source_utm_key.py`
- Test: `apps/api/tests/test_lead_sources.py`

**Interfaces:**
- Produces: `LeadSource.utm_key: str | None`; `LeadSourceOut.utm_key`, `LeadSourceCreateIn.utm_key: str | None = None`, `LeadSourceUpdateIn.utm_key: str | None = None`; `svc.LeadSourceUtmKeyConflict(Exception)`; `repo.get_by_utm_key(db, *, workspace_id, utm_key, active_only: bool) -> LeadSource | None`; `svc.match_utm_source(db, *, workspace_id, utm_source: str | None) -> uuid.UUID | None`.

- [ ] Тесты (PG): `test_utm_key_normalized_on_create` (`" YouTube "` → `"youtube"`), `test_utm_key_blank_clears` (PATCH `""` → `None`), `test_utm_key_conflict_on_create_and_update` (оба → `LeadSourceUtmKeyConflict`), `test_match_utm_source` (`"YouTube"` → id; `"other"`/`None`/`""` → `None`; выключенный источник → `None`).
- [ ] Запустить — падают.
- [ ] Колонка `String(120)`, nullable; в `__table_args__` `Index("uq_lead_sources_ws_utm_key", "workspace_id", "utm_key", unique=True, postgresql_where=text("utm_key IS NOT NULL"))`. Миграция: `add_column` + тот же индекс; downgrade — обратное.
- [ ] Нормализация `_norm_utm_key(v) -> str | None` в services; проверка конфликта перед записью (как для `name`). В PATCH различаем «поле не передано» и `""` через `payload.model_fields_set`.
- [ ] Роутер: `LeadSourceUtmKeyConflict` → 409 `"эта метка уже у другого источника"` в POST и PATCH.
- [ ] `pytest tests/test_lead_sources.py -q` — зелёные. Коммит.

### Task 2: Приём заявки с формы

**Files:**
- Modify: `apps/api/app/forms/lead_factory.py` (блок UTM ~стр. 351)
- Test: `apps/api/tests/test_webforms.py`

**Interfaces:**
- Consumes: `svc.match_utm_source` из Task 1.

- [ ] Тесты (моки, в стиле `test_form_submission_activity_created`): `test_new_lead_gets_source_by_utm` (патч `app.lead_sources.services.match_utm_source` → фикс. uuid, `lead.source_id` равен ему), `test_existing_lead_source_untouched` (`_find_existing_lead` возвращает лид → функция сопоставления не вызывается).
- [ ] Запустить — падают.
- [ ] После блока `resolve_utm`: `if existing is None and lead.source_id is None and utm:` → `lead.source_id = await match_utm_source(session, workspace_id=form.workspace_id, utm_source=utm.get("utm_source"))`.
- [ ] `pytest tests/test_webforms.py tests/test_lead_sources.py -q` — зелёные. Коммит.

### Task 3: Настройки → Источники лидов

**Files:**
- Modify: `apps/web/lib/types.ts` (`LeadSource.utm_key: string | null`), `apps/web/lib/hooks/use-lead-sources.ts` (create/update принимают `utm_key`), `apps/web/components/settings/LeadSourcesSection.tsx`

- [ ] В строке источника — поле «метка с сайта» (сохраняется на blur, как имя), placeholder `например, youtube`; в форме добавления — то же поле. Только при `canEdit`, иначе показываем метку текстом, если есть. Ошибку 409 показываем под строкой.
- [ ] Подпись раздела дополнить: «Метка с сайта — значение `utm_source` в ссылке: заявка с такой меткой получит этот источник сам».
- [ ] На 375px строка переносится без горизонтального скролла.
- [ ] `npm run typecheck`, `npm run lint`, `pnpm build` в `apps/web` — без ошибок; проверить экран в браузере. Коммит.

### Task 4: Документация и PR

- [ ] Пункт в «Что нового» (`/guide`) для руководителей: как завести метку и какую ссылку давать.
- [ ] Отметка в `docs/brain/04_NEXT_SPRINT.md`. PR в `main`.
