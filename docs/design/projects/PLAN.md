# Раздел «Проекты» Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** менеджер превращает лид в пилотный проект, ведёт его на отдельной странице и переводит тот же лид в сделку.

**Architecture:** новый домен `apps/api/app/projects` со своими таблицами; проект ссылается на лид и берёт у него доступ, менеджера и контакты. Два инварианта (один незавершённый проект у лида; у закрытого лида их нет) держат уникальный индекс, движок смены этапа и слияние лидов. Фронтенд — раздел `/projects`, страница `/projects/[id]`, метка в воронке и полоса в карточке лида.

**Tech Stack:** FastAPI, SQLAlchemy async, Alembic, Celery beat; Next.js 15, TanStack Query, Tailwind, vitest. Новых библиотек нет, шкала — своя вёрстка.

**Spec:** `docs/design/projects/DESIGN.md` (утверждено 23.12.2026). При расхождении прав DESIGN.md.

**Выкладка:** два PR от `origin/main`. PR 1 — задачи 1–5 (сервер, пользователям не виден). PR 2 — задачи 6–9 (экраны и руководство). Работать в новом worktree `~/dev/drinkx-crm-projects`, в него же скопировать `docs/design/projects/`. Папку на Desktop для сборки и тестов не использовать: она в iCloud. Push в `main` выкатывает на прод, поэтому мёрж — только после «да» владельца.

## Global Constraints

- Дни и «сегодня» — по `Europe/Moscow`; день запуска — первый.
- Новых ролей нет. Доступ — `app/leads/access.py`: нет права на лид → 404, участник при записи → 403. `_PARTICIPANT_WRITES` не расширять.
- Из лида в проект оборудование не подставлять и обратно не писать; `leads.pilot_contract_json` не трогать.
- «Потенциальный бюджет», `/forecast` и показатели менеджеров не меняются.
- Напоминания только о сроках. О тишине не напоминаем.
- `leads.deal_items` пишет только `set_deal_items`; этап меняет только `move_stage`.
- Дизайн: `.interface-design/system.md`, только `components/ui/*` и токены; отступы 4-8-12-16-24-32; работает на 375px.
- Тексты интерфейса — на русском, подписи кнопок дословно из DESIGN.md.
- Репозиторий публичный: в тестах и документах только вымышленные клиенты. `git add -A` не использовать.

## Review Focus

1. Двойной клик или две вкладки создают два проекта → второй запрос получает 409, проект один (задача 2).
2. Дата запуска в будущем или конец этапа раньше начала → 422, ничего не сохранено (задача 2).
3. В воронке нет этапа со словом «договор» → перевод в сделку требует выбрать этап, а не падает (задача 3).
4. Лид закрыла автоматизация без причины → проект закрыт, «Причина не указана» (задача 4).
5. Срок этапа перенесли после напоминания → по новой дате напоминание приходит снова, по старой не повторяется (задача 5).

## Файлы

| Файл | Ответственность |
|---|---|
| `apps/api/app/projects/models.py`, `schemas.py` | таблицы и контракты |
| `apps/api/app/projects/rules.py` | дни, просрочка, порядок списка, SQL «есть живой проект» |
| `apps/api/app/projects/services.py` | чтение и правка проекта, этапов, точек |
| `apps/api/app/projects/lifecycle.py` | запуск, сделка, отказ, возврат, закрытие вместе с лидом |
| `apps/api/app/projects/reminders.py` | ежедневные напоминания |
| `apps/api/app/projects/routers.py` | маршруты |
| `apps/web/lib/projects.ts`, `lib/project-timeline.ts` | подписи и геометрия шкалы, без React |
| `apps/web/lib/hooks/use-projects.ts` | запросы |
| `apps/web/components/projects/*` | экраны и окна |

---

## PR 1 — сервер

### Task 1: Таблицы и правила

**Files:** Create `app/projects/{__init__,models,rules}.py`, `alembic/versions/<дата>_0078_projects.py`. Modify `app/models_registry.py`. Test `tests/test_projects_rules.py`. (Пути в PR 1 — от `apps/api/`; номер миграции — следующий за головой `main`.)

**Interfaces — Produces:**

```python
class Project:       # projects
    id; workspace_id  # FK CASCADE
    lead_id           # FK leads CASCADE, index
    name: str         # 200
    status: str       # preparation | running | won | lost
    planned_start: date | None
    started_on: date | None
    finished_at: datetime | None
    lost_reason: str | None      # 500
    equipment: list   # [{"equipment": str, "quantity": int}]
    criteria: list    # [{"name", "target", "fact", "source"}]
    people: list      # [{"name", "role", "phone"}]
    documents: list   # [{"title", "url"}]
    created_by        # FK users SET NULL
    start_reminded_for: date | None
class ProjectStep:   # project_steps
    id; project_id    # FK CASCADE
    name: str; starts_on: date | None; ends_on: date | None
    responsible: str | None; done_at: datetime | None; position: int
    soon_reminded_for: date | None; due_reminded_for: date | None
class ProjectPoint:  # project_points
    id; project_id; name: str
    status: str       # preparing | problem | ready | working | stopped
    problem: str | None; started_on: date | None; note: str | None; position: int

OPEN_STATUSES = ("preparation", "running")
HAS_OPEN_PROJECT_SQL: str   # EXISTS (...) для алиаса лида l
def msk_today(now: datetime | None = None) -> date
def project_day(p, today: date) -> int | None     # None до запуска; у завершённого — по finished_at
def missing_items(p, steps, points) -> list[str]  # "documents" | "locations" | "equipment" | "start"
def list_key(p, steps, points, today) -> tuple     # порядок списка
async def has_open_project(db, lead_id) -> bool
```

Уникальный частичный индекс `uq_projects_open_lead` на `lead_id` при `status IN ('preparation','running')`. `notifications.project_id` — nullable FK `projects.id` SET NULL (та же миграция).

- [x] **Step 1: Тесты**

```python
def test_launch_day_is_first():
    assert project_day(proj(started_on=date(2027, 3, 8)), date(2027, 3, 8)) == 1
    assert project_day(proj(started_on=date(2027, 3, 8)), date(2027, 4, 23)) == 47

def test_day_stops_when_finished():
    p = proj(status="won", started_on=date(2027, 3, 8),
             finished_at=datetime(2027, 3, 9, 22, 30, tzinfo=timezone.utc))  # 10 марта по Москве
    assert project_day(p, date(2027, 6, 1)) == 3

def test_missing_items_of_empty_project():
    assert missing_items(proj(), default_steps(), []) == ["documents", "locations", "equipment", "start"]

def test_order_overdue_and_problem_first():
    # просроченный этап и точка "problem" → раньше обычных; обычные — по дате запуска, без даты в конце
    assert ordered(names) == ["просрочен", "проблема", "март", "апрель", "без даты"]
```

`documents` закрыт, если этап «Документы» готов или есть ссылка; `locations` — есть точка и у всех непустое имя; `equipment` — есть позиция; `start` — есть `planned_start` или `started_on`.

- [x] **Step 2:** `uv run pytest tests/test_projects_rules.py -q` → FAIL (нет модуля).
- [x] **Step 3:** Реализовать модели, правила, миграцию с `downgrade`.
- [x] **Step 4:** тест → PASS; `uv run python scripts/check_migrations.py` → одна голова; `uv run pytest tests/test_models_registry_completeness.py -q` → PASS.
- [x] **Step 5:** Commit `feat(projects): таблицы и правила проекта`.

### Task 2: Создание, чтение, правка

**Files:** Create `app/projects/{schemas,services,routers}.py`. Modify `app/main.py`. Test `tests/test_projects_api.py`.

**Interfaces — Consumes:** Task 1. **Produces:**

| Маршрут | Тело → ответ |
|---|---|
| `POST /leads/{lead_id}/projects` | `{name, planned_start?, move_to_pilot: bool}` → `ProjectOut` 201 |
| `GET /leads/{lead_id}/projects` | → `ProjectBrief[]`, новые сверху |
| `GET /projects?tab=active\|finished&manager_id=` | → `{items: ProjectBrief[]}` |
| `GET /projects/marks` | → `{lead_id: {project_id, status, day}}` только незавершённые |
| `GET /projects/people` | → ранее введённые `{name, role, phone}` пространства, без повторов |
| `GET\|PATCH\|DELETE /projects/{id}` | PATCH: `name, planned_start, started_on, equipment, criteria, people, documents` |
| `POST /projects/{id}/steps`, `PATCH\|DELETE …/steps/{step_id}` | `{name, starts_on, ends_on, responsible, done}` → `ProjectOut` |
| `POST /projects/{id}/points`, `PATCH\|DELETE …/points/{point_id}` | `{name, status, problem, started_on, note}` → `ProjectOut` |

`ProjectBrief`: `id, lead_id, company_name, manager_id, manager_name, name, status, day, planned_start, started_on, finished_at, created_at, overdue_steps: int, next_step: {name, ends_on} | None, problems: {point: str, problem: str}[], no_dates: bool, steps: StepOut[]`. `ProjectOut` = `ProjectBrief` + `equipment, criteria, people, documents, points, missing, lost_reason, can_edit, lead_closed`.
`async def ensure_project_access(db, *, project_id, user, write=False) -> tuple[Project, Lead]` — через `ensure_lead_access`; нет проекта и нет права дают одинаковый 404 «Проект не найден».

Решения: маршруты `/leads/...` закрыты `lead_access_guard`. `/projects/marks` и `/projects/people` объявить раньше `/projects/{id}`. Лимиты: название 200, до 20 позиций, критериев, людей и ссылок, до 100 точек и этапов; ссылка только `http(s)://`. `move_to_pilot` ведёт на первый незакрытый этап со словом «пилот» через `move_lead_stage`, только если лид стоит раньше; нет такого этапа — пропустить. Завершённый проект не правится (409). DELETE: в подготовке — ответственный, иначе только head/admin (403). Проекты лидов из корзины и архива в список не попадают. Создание пишет в ленту `Activity(type="system", payload_json={"source": "project", "event": "created", "project_id": …})`.

- [x] **Step 1: Тесты** (фикстуры `db`, `workspace`, `user`, `pipeline`; HTTP — по образцу `tests/test_arch_delta004_stale_updated_at_http.py`)

```python
async def test_create_has_two_default_steps():      # ["Документы", "Локации"], даты None, equipment == []
async def test_second_open_project_conflicts():      # 409, в базе один
async def test_unique_index_catches_race():          # прямая вставка второго → IntegrityError; сервис отдаёт 409
async def test_create_on_closed_lead_refused():      # 409
async def test_foreign_manager_gets_404():           # GET и PATCH
async def test_participant_reads_but_cannot_write(): # GET 200 can_edit False; PATCH, POST steps → 403
async def test_manager_list_shows_own_and_participated_head_sees_all():
async def test_step_end_before_start_422():
async def test_started_on_in_future_422():
async def test_problem_status_requires_text_422():
async def test_javascript_link_422():
async def test_delete_running_project_by_manager_403():
async def test_trashed_lead_hides_project():
async def test_equipment_patch_leaves_lead_deal_items():
```

- [x] **Step 2:** запустить → FAIL. **Step 3:** реализовать. **Step 4:** → PASS.
- [x] **Step 5:** Commit `feat(projects): создание, список и правка`.

### Task 3: Запуск, сделка, отказ, возврат

**Files:** Create `app/projects/lifecycle.py`. Modify `app/projects/{routers,schemas}.py`. Test `tests/test_projects_lifecycle.py`.

**Interfaces — Consumes:** Task 1–2, `move_lead_stage`, `set_deal_items`, `CONTRACT_STAGE_MARKER`. **Produces:**

```python
async def launch(db, project, *, started_on: date, working_point_ids: list[UUID], actor) -> Project
async def convert(db, project, lead, *, deal_items, commercial_model: str, stage_id: UUID | None,
                  gate_skipped: bool, skip_reason: str | None, actor) -> Project
async def decline(db, project, lead, *, reason: str, close_lead: bool, actor) -> Project
async def resume(db, project, lead, *, actor) -> Project
def log_event(db, project, *, event: str, actor_id: UUID | None) -> None  # created|launched|won|lost|resumed
```

Маршруты `POST /projects/{id}/{launch,convert,decline,resume}` → `ProjectOut`. `convert` и `decline` обернуть в `collect_pending_email_dispatches` / `flush_pending_email_dispatches`, как `POST /leads/{id}/move-stage`; ответ 409 с `violations` — той же формы.

Порядок в `convert`: 1) этап: лид на этапе договора или дальше → не двигать; иначе `stage_id`, а без него первый незакрытый этап с «договор»; не найден → 422 «Выберите этап»; 2) `set_deal_items` + `commercial_model`; 3) `move_lead_stage`; 4) `status="won"`, `finished_at=now`; один commit в конце. `patch_deal_fields` не вызывать: она коммитит сама.
`resume`: статус `running`, если есть `started_on`, иначе `preparation`; `finished_at` и `lost_reason` очистить.

- [x] **Step 1: Тесты**

```python
async def test_launch_past_date_and_marks_points():     # running, день 47, выбранные точки "working" с той же датой
async def test_convert_moves_same_lead_and_sets_sum():  # stage == «Договор_счет_оплата», deal_amount == сумма позиций, won
async def test_convert_blocked_by_gate_changes_nothing():  # 409 economic_buyer_required; после rollback позиции, этап, статус прежние
async def test_convert_with_skip_reason_passes():
async def test_convert_when_lead_already_past_contract():  # этап прежний, проект won
async def test_convert_without_contract_stage_needs_choice():  # 422
async def test_convert_from_preparation():              # won, day is None
async def test_convert_rental_kept():                   # commercial_model == "rental"
async def test_decline_keeps_or_closes_lead():          # close_lead False → этап прежний; True → is_lost, та же причина
async def test_decline_empty_reason_422():
async def test_resume_continues_day_count():            # дни от прежней даты, включая перерыв
async def test_resume_refused_when_other_open_or_lead_closed():  # 409 оба
```

- [x] **Step 2:** → FAIL. **Step 3:** реализовать. **Step 4:** → PASS.
- [x] **Step 5:** Commit `feat(projects): запуск, перевод в сделку, отказ, возврат`.

### Task 4: Влияние на лид

**Files:** Modify `app/automation/stage_change.py` (POST_ACTIONS), `app/leads/{handover,dedup,rotting}.py`, `app/company/repositories.py`. Test `tests/test_projects_lead_rules.py`.

**Interfaces — Consumes:** `HAS_OPEN_PROJECT_SQL`, `has_open_project`, `log_event`. **Produces:** `async def close_with_lead(db, lead, to_stage, *, actor_id) -> None` в `lifecycle.py`.

Решения:
- `close_project_with_lead` в POST_ACTIONS сразу после `log_stage_change_activity`; ошибку не глотать, иначе ломается инвариант. Won → `won`; lost → `lost`, причина `lead.lost_reason` или «Причина не указана».
- `fresh_start`: при `has_open_project` пропустить только сброс этапа; задачи и «Освежить контакт» работают как прежде.
- `merge_leads`: до любых изменений `MergeError`, если незавершённых проектов среди основного и дублей больше одного («Сначала завершите один из двух проектов») или основной закрыт, а у дубля проект идёт («Сделайте основным открытый лид»); `Project` добавить в список переезжающих моделей.
- `NOT HAS_OPEN_PROJECT_SQL` — в `_idle_count`, `stuck_leads`, `manager_load.stuck`, `portfolio_per_user` (`stuck`, `oldest_stuck_days`, `no_next_step`; `in_work` не трогать). В `_LAST_TOUCH` добавить `max(projects.finished_at)`.
- `rotting.py`: `rotting_stage` ложно при живом проекте; дни считать от `GREATEST(вход на этап, max(finished_at))`. `rotting_next_step` не менять.

- [x] **Step 1: Тесты**

```python
async def test_won_lead_closes_project_as_won():
async def test_lost_lead_copies_reason():
async def test_engine_lost_without_reason():       # lost_reason == "Причина не указана"
async def test_transfer_keeps_stage_with_open_project():     # этап прежний, задача «Освежить контакт» есть
async def test_pool_reissue_keeps_stage_with_open_project():
async def test_transfer_without_project_still_resets():
async def test_merge_moves_project_to_master():
async def test_merge_two_open_projects_refused():  # ничего не изменилось
async def test_merge_open_project_into_closed_master_refused():
async def test_open_project_not_stuck_not_rotting_not_without_step():
async def test_finished_project_restarts_idle_clock():  # завершён вчера → не stuck; 8 дней назад → stuck
```

- [x] **Step 2:** → FAIL. **Step 3:** реализовать.
- [x] **Step 4:** новые тесты PASS; `uv run pytest -q tests -k "handover or merge or dedup or rotting or company or stage_change or budget"` → PASS.
- [x] **Step 5:** Commit `feat(projects): проект учитывается в правилах лида`.

### Task 5: Напоминания о сроках

**Files:** Create `app/projects/reminders.py`. Modify `app/scheduled/{jobs,celery_app}.py`, `app/notifications/{models,schemas,services,push}.py`. Test `tests/test_projects_reminders.py`.

**Interfaces — Produces:** `async def run_project_reminders(db, now: datetime | None = None) -> int`; `notify(..., project_id: UUID | None = None)`; вид уведомления `project_due` (добавить в `DEDUP_EXEMPT_KINDS`: сроков в день бывает несколько). Beat `project-reminders`, `crontab(hour=6, minute=0)` = 09:00 МСК.

Решения: получатель — `lead.assigned_to`; без него, у корзины, архива и завершённых проектов — ничего. «Скоро»: до конца этапа 1–3 дня. «Срок»: конец сегодня или до 2 дней назад (на случай простоя сервера). Запуск: статус `preparation`, `planned_start` сегодня или до 2 дней назад. Отметка `*_reminded_for` хранит дату, о которой уже напомнили. Пуш и клик открывают `/projects/{id}`, если `project_id` задан.
Тексты: «Через N дн. срок: {этап}», «Сегодня срок: {этап}», «Срок прошёл: {этап}», «Плановый запуск: {дата}»; тело — «{компания} · отвечает {имя}» (без имени — только компания).

- [x] **Step 1: Тесты**

```python
async def test_soon_and_due_once_each():          # два запуска в один день → одно уведомление
async def test_two_steps_same_day_both_notified():
async def test_moved_deadline_reminds_again():
async def test_done_step_and_finished_project_silent():
async def test_planned_start_reminder_only_before_launch():
async def test_pool_lead_has_no_recipient():
async def test_no_silence_reminder():             # идёт 60 дней, сроков нет → 0
def test_push_url_opens_project():
```

- [x] **Step 2:** → FAIL. **Step 3:** реализовать. **Step 4:** → PASS, затем весь набор `uv run pytest -q` → PASS.
- [x] **Step 5:** Commit `feat(projects): напоминания о сроках`.
- [ ] **Step 6:** открыть PR 1.

---

## PR 2 — экраны

Пути — от `apps/web/`. Перед началом — навык `ui-resource-routing` по `CLAUDE.md` владельца.

### Task 6: Данные и шкала

**Files:** Create `lib/projects.ts`, `lib/project-timeline.ts`, `lib/hooks/use-projects.ts`, `components/projects/ProjectTimeline.tsx`. Modify `lib/types.ts`. Test `lib/projects.test.ts`, `lib/project-timeline.test.ts`.

**Interfaces — Produces:**

```ts
type ProjectStatus = "preparation" | "running" | "won" | "lost";
// ProjectBrief, ProjectOut, ProjectStep, ProjectPoint, ProjectMark — поля из Task 2
function statusLabel(p: Pick<ProjectBrief, "status" | "day">): string;
// "Подготовка" | "Идёт · 47-й день" | "Успешно · 60 дней" | "Успешно · без запуска" | "Отказ"
function markLabel(m: ProjectMark): string;     // "Проект · подготовка" | "Проект · 47-й день"
interface Bar { id: string; left: number; width: number; kind: "prep" | "pilot" | "step"; state: "done" | "active" | "future" | "overdue" }
interface TimelineRow { id: string; label: string; bars: Bar[]; note?: string }
function timelineRange(projects: ProjectBrief[], today: string): { from: string; to: string };  // целые месяцы, минимум 3
function overviewRow(p: ProjectBrief, range, today: string): TimelineRow;
function projectRows(p: ProjectBrief, range, today: string): TimelineRow[];
<ProjectTimeline rows range today onRowClick? />
```

Проценты 0–100. Полоса пилота кончается сегодня (у завершённого — `finished_at`). Подготовка: от `created_at` до запуска, иначе до большей из дат «план» и «сегодня»; без плановой даты `note = "Дата запуска не указана"`. Если запуск раньше создания, полосы подготовки нет. Этап с одной датой рисуется точкой в один день, без дат — `note = "Укажите срок"`.

- [ ] **Step 1: Тесты:** `pilot bar ends today`, `past launch has no prep bar`, `no planned date shows note`, `undated step has no bar`, `range covers whole months, at least three`, `overdue step state`, все варианты `statusLabel` и `markLabel`, склонение «1 день / 2 дня / 5 дней».
- [ ] **Step 2:** `pnpm --filter web test` → FAIL. **Step 3:** реализовать; у шкалы текстовое описание для скринридера. **Step 4:** → PASS.
- [ ] **Step 5:** Commit `feat(web): данные и шкала проектов`.

### Task 7: Раздел и меню

**Files:** Create `app/(app)/projects/page.tsx`, `components/projects/ProjectList.tsx`. Modify `components/layout/SidebarNavContainer.tsx`. Test `app/(app)/projects/page.test.tsx`.

Решения: пункт `{ id: "projects", label: "Проекты", href: "/projects" }` сразу после «Воронка», для всех ролей; на телефоне попадает в «Ещё» сам. Вкладки «В работе» / «Завершённые», переключатель «Шкала / Список» только на `md+`, на телефоне всегда список. Фильтр по менеджеру — для head/admin. Порядок строк — серверный. Строка показывает компанию, статус, просрочку, текст проблемы точки, «Нет сроков». Пустой раздел: «Проектов пока нет. Проект создаётся из карточки лида».

- [ ] **Step 1: Тесты:** пустое состояние; менеджер не видит фильтр, руководитель видит; просрочка, проблема и «Нет сроков» видны; клик ведёт на `/projects/{id}`; ошибка загрузки показана.
- [ ] **Step 2–4:** FAIL → реализация → PASS. **Step 5:** Commit `feat(web): раздел «Проекты»`.

### Task 8: Страница проекта

**Files:** Create `app/(app)/projects/[id]/page.tsx`, `components/projects/{ProjectHeader,StepsCard,EquipmentCard,PointsCard,PeopleCard,CriteriaCard,DocumentsLinksCard,LaunchModal,ConvertModal,DeclineModal}.tsx`, `components/lead-card/DealItemsEditor.tsx`. Modify `components/lead-card/DealItemsRow.tsx` (редактор позиций вынести в `DealItemsEditor`, поведение не менять). Test `components/projects/{ProjectPage,ConvertModal}.test.tsx`.

**Interfaces — Produces:** `<DealItemsEditor items suggestions onChange(items: DealItem[]) />`.

Решения:
- Порядок блоков как в эскизе DESIGN.md. Кнопки: в подготовке «Пилот запущен», «Перевести в сделку», «Отказ»; в работе — последние две; у завершённого — «Вернуть в работу», если лид открыт. При `can_edit=false` кнопок и полей ввода нет.
- LaunchModal: дата (по умолчанию сегодня, позже нельзя), галочки точек, список незаполненного из `missing` без запрета.
- ConvertModal: позиции, «Продажа / Аренда», этап. Ответ 409 с `violations` показывает те же тексты, что `GateModal`, и поле причины для продолжения в этом же окне.
- DeclineModal: причина и выбор «Оставить лид на этапе» / «Закрыть лид».
- Документы: вставить ссылку или выбрать файл из папки лида (`GET /leads/{id}/drive/items`, берём `name` и `url`). Контакты клиента — чтение из лида.
- После любой мутации обновлять кеши проекта, списка, меток и лида.

- [ ] **Step 1: Тесты:** кнопки по статусам; чтение без кнопок; запуск шлёт прошлую дату; `missing` не блокирует запуск; 409 показывает причину и повторяет запрос с `gate_skipped: true`; «Есть проблема» без текста не сохраняется; существующие `DealItemsRow.test.tsx` проходят без правок.
- [ ] **Step 2–4:** FAIL → реализация → PASS. **Step 5:** Commit `feat(web): страница проекта`.

### Task 9: Входы из лида, руководство, проверка

**Files:** Create `components/projects/{ProjectStrip,CreateProjectModal,ProjectMarks}.tsx`. Modify `components/lead-card/{LeadCard,LeadCardHeader}.tsx`, `components/lead-card/feed/FeedItemSystem.tsx`, `components/pipeline/{PipelineLeadCard,PipelineList,PipelineBoard}.tsx`, `components/notifications/NotificationsDrawer.tsx`, `lib/releases.ts`, `app/(app)/guide/page.tsx`, `CLAUDE.md` (маршрут `/projects`). Test `components/projects/ProjectStrip.test.tsx`, `components/pipeline/PipelineLeadCard.test.tsx`.

Решения:
- Метка в воронке — контекст по образцу `DuplicateMarks`, один запрос `/projects/marks`. Высота карточки `h-24` не меняется: метка стоит в нижней строке, сегмент при нехватке места сжимается.
- Полоса под шапкой карточки: статус, день, ближайший срок, «Открыть проект». Нет живого проекта и лид открыт → «Создать проект» в шапке; есть завершённый → ещё и «Вернуть в работу».
- После ручного перехода на этап со словом «пилот» (карточка и доска) без живого проекта — предложение «Создать проект»; закрытие больше не спрашивает до следующего перехода.
- `useLeaveGuard` выключен, пока проект не завершён или его данные ещё грузятся.
- Лента: `payload_json.source === "project"` → «Проект создан / Пилот запущен / Проект завершён успешно / Проект завершён отказом / Проект возвращён в работу» со ссылкой. Уведомление с `project_id` ведёт в проект.
- Руководство: раздел «Проекты» и пункт `TOC` в обеих версиях, запись в «Что нового», новое правило передачи лида.

- [ ] **Step 1: Тесты:** метка с днём видна и карточка сохраняет `h-24`; полоса и кнопка по статусам; участник видит полосу без «Создать проект»; окно «следующий шаг» не появляется при живом проекте; уведомление открывает проект.
- [ ] **Step 2–4:** FAIL → реализация → PASS.
- [ ] **Step 5:** параллельно `pnpm --filter web typecheck`, `lint`, `test`; затем `pnpm --filter web build` → всё без ошибок.
- [ ] **Step 6:** Живая проверка на локальной базе с вымышленным клиентом, 1440 и 375px: создать из лида → точки и этапы → запуск прошлой датой → метка в воронке → перевод в сделку с остановкой на проверке и с причиной → лид на этапе договора. Отдельно отказ и возврат. Снимки приложить к PR.
- [ ] **Step 7:** Commit `feat(web): проект в карточке лида и воронке`; открыть PR 2.

---

## После выкладки

- Перед мёржем PR 1 прочитать названия этапов боевой воронки (только чтение): нужны этапы со словами «пилот» и «договор».
- Проверить на проде `/health` и одну страницу проекта. Боевых лидов для пробы не создавать без «да» владельца.
- Уже идущие пилоты менеджеры заводят сами прошлой датой запуска; автоматически проекты не создаём.
