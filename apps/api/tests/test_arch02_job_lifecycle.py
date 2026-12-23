"""ARCH-02, фаза 2 — QA-разведка жизненного цикла фоновых задач.

Синтетические данные, база `drinkx_ci3`, никакого настоящего Celery /
Redis / AI / SMTP — только записывающие заглушки (тот же приём, что в
`test_sec06_import_happy_path.py` и `test_sec04_base_update_access.py`:
воркер вызывается явно на тестовой сессии, `celery_app.send_task`
подменяется списком).

Каждый тест фиксирует ФАКТИЧЕСКОЕ поведение кода на сегодня. Там, где
`TRANSACTION_AND_JOB_REVIEW.md` называет это дефектом, комментарий над
assert'ом говорит «ожидаемое по контракту: …» — assert при этом всё
равно проверяет то, что код делает сейчас, а не то, что должен.

Источники сценариев: ARCH-02/TRANSACTION_AND_JOB_REVIEW.md (§6, Q-1…Q-27),
ARCH-02/JOB_STATE_TABLES.md. Из приоритетного списка фазы 2 здесь взяты
первые шесть: Q-1, Q-9, Q-10, Q-7, Q-12, Q-3.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

import app.main  # noqa: F401 — настраивает мапперы SQLAlchemy
import app.utm.models  # noqa: F401 — worker импорта пишет в справочники UTM
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


# ===========================================================================
# Общая обвязка (повторяет test_sec06_import_happy_path.py / test_sec04_*)
# ===========================================================================

async def _workspace(db, name: str):
    from app.auth.models import Workspace

    ws = Workspace(name=name, plan="pro", sprint_capacity_per_week=20)
    db.add(ws)
    await db.flush()
    return ws


async def _user(db, workspace_id, name: str, role: str = "manager"):
    from app.auth.models import User

    u = User(
        workspace_id=workspace_id,
        email=f"{name.lower()}-{uuid.uuid4().hex}@example.com",
        name=name,
        role=role,
    )
    db.add(u)
    await db.flush()
    return u


async def _default_pipeline(db, workspace):
    from app.pipelines.models import Pipeline, Stage

    p = Pipeline(workspace_id=workspace.id, name="Основная", type="sales", position=0)
    db.add(p)
    await db.flush()
    s = Stage(pipeline_id=p.id, name="Новые", position=0, color="#aabbcc", rot_days=14)
    db.add(s)
    await db.flush()
    workspace.default_pipeline_id = p.id
    await db.flush()
    return p, s


async def _lead(db, workspace_id, name, owner_id=None, company_id=None, email=None):
    from app.leads import repositories as repo

    data: dict = dict(company_name=name)
    if company_id is not None:
        data["company_id"] = company_id
    if email is not None:
        data["email"] = email
    return await repo.create_lead(
        db, workspace_id, data,
        assigned_to=owner_id,
        assignment_status="assigned" if owner_id else "pool",
    )


async def _company(db, workspace_id, name: str, **fields):
    from app.companies.models import Company

    co = Company(workspace_id=workspace_id, name=name, normalized_name=name.lower(), **fields)
    db.add(co)
    await db.flush()
    return co


async def call(db, actor, method, path, body=None, files=None, raise_errors=True):
    from app.auth.dependencies import current_user
    from app.db import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: actor
    try:
        transport = ASGITransport(app=app, raise_app_exceptions=raise_errors)
        async with AsyncClient(transport=transport, base_url="http://test") as cl:
            kwargs: dict = {}
            if files is not None:
                kwargs["files"] = files
            elif method in ("POST", "PATCH", "PUT"):
                kwargs["json"] = body if body is not None else {}
            return await cl.request(method, path, **kwargs)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def no_queue(monkeypatch):
    """Очередь — записывающая заглушка: ни одного реального вызова Celery."""
    from app.scheduled.celery_app import celery_app

    sent: list[tuple] = []
    monkeypatch.setattr(
        celery_app, "send_task", lambda name, *a, **kw: sent.append((name, a, kw))
    )
    return sent


async def run_import_worker(db, job_id):
    """Настоящий `_run_bulk_import` на тестовой сессии (как в SEC-06)."""
    from app.scheduled import jobs as jobs_mod

    class _Holder:
        async def __aenter__(self_inner):
            return db

        async def __aexit__(self_inner, *exc):
            return False

    class _Engine:
        async def dispose(self_inner):
            return None

    orig = jobs_mod._build_task_engine_and_factory
    jobs_mod._build_task_engine_and_factory = lambda: (_Engine(), lambda: _Holder())
    try:
        return await jobs_mod._run_bulk_import(job_id)
    finally:
        jobs_mod._build_task_engine_and_factory = orig


async def _fresh_session():
    """Отдельная сессия, независимая от той, где сидит worker/тест —
    нужна, чтобы по-настоящему сымитировать два параллельных ядра на
    одной БД, а не два вызова в одной и той же сессии/транзакции."""
    from tests.conftest import _test_session_factory

    return _test_session_factory()


# ===========================================================================
# Q-1 (P1, ARCH-JOB-01). Повторный запуск bulk_import_run на задании в
# running. БЫЛО: строки применялись заново, карточки задваивались (F-7).
# СТАЛО: worker продолжает с `processed`.
# ===========================================================================

def _import_job(ws, owner, names, **over):
    from app.import_export.models import ImportJob

    fields = dict(
        workspace_id=ws.id, user_id=owner.id, status="running", format="csv",
        source_filename="q.csv", total_rows=len(names),
        processed=0, succeeded=0, failed=0,
        diff_json={"mapped_rows": [{"company_name": n} for n in names]},
    )
    return ImportJob(**(fields | over))


async def _lead_names(db, ws_id):
    from sqlalchemy import select

    from app.leads.models import Lead

    return sorted(
        (
            await db.execute(select(Lead.company_name).where(Lead.workspace_id == ws_id))
        ).scalars().all()
    )


async def _import_setup(db, name):
    ws = await _workspace(db, name)
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner")
    await db.commit()
    return ws, owner


@skip_no_pg
@pytest.mark.asyncio
async def test_q1_repeat_continues_from_processed_without_duplicates(db):
    ws, owner = await _import_setup(db, "Q1")
    await _lead(db, ws.id, "Ромашка", owner.id)
    job = _import_job(ws, owner, ["Ромашка", "Василёк"], processed=1, succeeded=1)
    db.add(job)
    await db.commit()

    await run_import_worker(db, job.id)

    assert await _lead_names(db, ws.id) == ["Василёк", "Ромашка"]
    await db.refresh(job)
    assert (job.status, job.succeeded, job.processed) == ("succeeded", 2, 2)


@skip_no_pg
@pytest.mark.asyncio
async def test_q1_fully_processed_job_creates_nothing(db):
    ws, owner = await _import_setup(db, "Q1-full")
    job = _import_job(ws, owner, ["Ромашка"], processed=1, succeeded=1)
    db.add(job)
    await db.commit()

    await run_import_worker(db, job.id)

    assert await _lead_names(db, ws.id) == []
    await db.refresh(job)
    assert (job.status, job.succeeded, job.processed) == ("succeeded", 1, 1)


@skip_no_pg
@pytest.mark.asyncio
async def test_q1_two_workers_at_once_do_not_duplicate(db):
    """Настоящая гонка: два worker'а на разных соединениях."""
    from app.import_export.models import ImportJob

    ws, owner = await _import_setup(db, "Q1-race")
    names = [f"Компания {i}" for i in range(8)]
    job = _import_job(ws, owner, names)
    db.add(job)
    await db.commit()
    job_id, ws_id = job.id, ws.id

    from app.scheduled import jobs as jobs_mod
    from tests.conftest import _test_session_factory

    class _Engine:
        async def dispose(self):
            return None

    orig = jobs_mod._build_task_engine_and_factory
    jobs_mod._build_task_engine_and_factory = lambda: (_Engine(), _test_session_factory)
    try:
        results = await asyncio.gather(
            jobs_mod._run_bulk_import(job_id), jobs_mod._run_bulk_import(job_id)
        )
    finally:
        jobs_mod._build_task_engine_and_factory = orig
    assert not [r for r in results if "error" in r], results

    other = await _fresh_session()
    try:
        assert await _lead_names(other, ws_id) == names
        stored = await other.get(ImportJob, job_id)
        assert (stored.status, stored.processed, stored.succeeded) == ("succeeded", 8, 8)
    finally:
        await other.close()


@skip_no_pg
@pytest.mark.asyncio
async def test_q1_control_repeat_on_terminal_status_is_skipped(db):
    """Контроль к Q-1: охранник действительно останавливает повтор,
    когда статус уже терминальный (`succeeded`) — это не F-7, это
    работающая часть охранника."""
    from sqlalchemy import select

    from app.import_export.models import ImportJob
    from app.leads.models import Lead

    ws = await _workspace(db, "Q1-control")
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner")
    await db.commit()

    job = ImportJob(
        workspace_id=ws.id,
        user_id=owner.id,
        status="succeeded",
        format="csv",
        source_filename="q1c.csv",
        total_rows=1,
        processed=1,
        succeeded=1,
        failed=0,
        diff_json={"mapped_rows": [{"company_name": "Одуванчик"}]},
    )
    db.add(job)
    await db.commit()

    result = await run_import_worker(db, job.id)
    assert result == {"job": "bulk_import_run", "skipped": "succeeded"}

    leads = (
        await db.execute(
            select(Lead.company_name).where(Lead.company_name == "Одуванчик")
        )
    ).scalars().all()
    assert leads == [], "терминальный статус должен останавливать повтор — и останавливает"


# ===========================================================================
# Q-9 (P1, ARCH-JOB-01/04). Наложение двух тиков `execute_due_step_runs`
# на очередь из нескольких шагов.
# БЫЛО: выборка без блокировки → оба тика брали строку, письмо уходило
# дважды. S-3 добавил `FOR UPDATE SKIP LOCKED` в выборку — но цикл коммитит
# построчно, и первый же commit снимал блокировку с ОСТАЛЬНЫХ строк тика:
# наложившийся тик видел строки 2..N свободными и слал по ним второе письмо.
# СТАЛО (ARCH-05b): каждая строка перезахватывается в своей транзакции —
# на каждую строку ровно одно письмо, кто бы из двух тиков её ни взял.
# ===========================================================================

async def _automation_with_email_steps(db, ws, leads):
    """Одна автоматизация + по одному отложенному шагу `send_template`
    на каждый лид. Возвращает список step-run'ов в порядке исполнения."""
    from app.automation_builder.models import Automation, AutomationRun, AutomationStepRun
    from app.template.models import MessageTemplate

    template = MessageTemplate(
        workspace_id=ws.id, name="Follow-up", channel="email", text="Здравствуйте, {{company_name}}",
    )
    db.add(template)
    await db.flush()

    automation = Automation(
        workspace_id=ws.id, name="Q9", trigger="stage_change",
        action_type="send_template", action_config_json={"template_id": str(template.id)},
    )
    db.add(automation)
    await db.flush()

    step_runs = []
    for position, lead in enumerate(leads):
        run = AutomationRun(automation_id=automation.id, lead_id=lead.id, status="success")
        db.add(run)
        await db.flush()

        step_run = AutomationStepRun(
            automation_run_id=run.id,
            lead_id=lead.id,
            step_index=1,
            step_json={"type": "send_template", "config": {"template_id": str(template.id)}},
            # Разные `scheduled_at` — порядок обхода строк детерминирован.
            scheduled_at=datetime.now(tz=timezone.utc) - timedelta(minutes=10 - position),
            executed_at=None,
            status="pending",
            attempt_count=0,
        )
        db.add(step_run)
        await db.flush()
        step_runs.append(step_run)
    return step_runs


@skip_no_pg
@pytest.mark.asyncio
async def test_q9_overlapping_scheduler_ticks_send_second_email(db, monkeypatch):
    from sqlalchemy import select

    from app.activity.models import Activity
    from app.automation_builder import services as automation_svc
    from app.automation_builder.models import AutomationStepRun

    ws = await _workspace(db, "Q9")
    await _default_pipeline(db, ws)
    emails = [f"lead-q9-{i}@example.com" for i in range(3)]
    leads = [
        await _lead(db, ws.id, f"Компания Q9-{i}", email=emails[i])
        for i in range(3)
    ]
    step_runs = await _automation_with_email_steps(db, ws, leads)
    await db.commit()

    sent_emails: list[str] = []
    # Первый тик успел закоммитить свою первую строку — ровно в этот момент
    # старая блокировка со строк 2..3 снята. Отсюда и стартует второй тик:
    # без такой синхронизации оба SELECT'а уходят одновременно, второй тик
    # по SKIP LOCKED видит пустую выборку и гонку не воспроизводит.
    first_row_committed = asyncio.Event()

    async def _fake_send_email(*, to, subject, body):
        sent_emails.append(to)
        if not first_row_committed.is_set():
            # `flush_pending_email_dispatches` вызывается уже ПОСЛЕ commit'а
            # строки, так что здесь окно открыто.
            first_row_committed.set()
            await asyncio.sleep(0.5)
        return True

    monkeypatch.setattr(
        "app.automation_builder.dispatch.send_email", _fake_send_email
    )

    async def _second_tick(session):
        await asyncio.wait_for(first_row_committed.wait(), timeout=10)
        return await automation_svc.execute_due_step_runs(session)

    other = await _fresh_session()
    try:
        result_a, result_b = await asyncio.gather(
            automation_svc.execute_due_step_runs(db),
            _second_tick(other),
        )
    finally:
        await other.close()

    # Три строки, два тика. Как именно строки поделятся между тиками —
    # дело планировщика asyncio, поэтому проверяем сумму, а не раскладку.
    assert result_a["fired"] + result_b["fired"] == 3, (
        "каждая строка исполняется ровно один раз суммарно по двум тикам"
    )

    # было: 4+ письма (строки 2..3 уходили дважды).
    assert sorted(sent_emails) == sorted(emails), (
        "по одному письму на строку, без дублей"
    )

    statuses = (
        await db.execute(
            select(AutomationStepRun.status).where(
                AutomationStepRun.id.in_([sr.id for sr in step_runs])
            )
        )
    ).scalars().all()
    assert sorted(statuses) == ["success", "success", "success"]

    # Два Activity(type='comment') на одном лиде — видимый пользователю дубль.
    for lead in leads:
        activities = (
            await db.execute(
                select(Activity).where(
                    Activity.lead_id == lead.id, Activity.type == "comment"
                )
            )
        ).scalars().all()
        assert len(activities) == 1, "одно письмо — одна Activity"


# ===========================================================================
# QA-доп. к ARCH-05b: `repo.claim_step_run` перезахватывает строку по
# `id` + `executed_at IS NULL` — БЕЗ проверки `scheduled_at <= now`.
# Ретрай (транзиентная ошибка) двигает `scheduled_at` на +5 минут вперёд,
# но НЕ трогает `executed_at`. Если строка уже попала в `row_ids`
# наложившегося тика ДО того, как первый тик закоммитил ретрай, второй
# тик всё равно успешно её перезахватит и обработает — раньше, чем
# истечёт бэкофф. Это не тот баг, что чинил ARCH-05b (тот был про
# дублирование ОДНОГО исхода), а соседний: перезахват не проверяет,
# actually-due ли строка сейчас. Тест фиксирует факт как есть — не баг
# ARCH-05b, но повод для отдельного WORK ORDER (координатор оформляет).
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_claim_step_run_does_not_check_scheduled_at_after_retry(db):
    """`claim_step_run` игнорирует retry-бэкофф — задокументированный пробел,
    не задача ARCH-05b (та закрывала дублирование уже отправленного письма)."""
    from app.automation_builder import repositories as automation_repo
    from app.automation_builder.models import Automation, AutomationRun, AutomationStepRun
    from app.template.models import MessageTemplate

    ws = await _workspace(db, "ClaimRetry")
    await _default_pipeline(db, ws)
    lead = await _lead(db, ws.id, "Компания ClaimRetry", email="claim-retry@example.com")

    template = MessageTemplate(
        workspace_id=ws.id, name="Follow-up", channel="email", text="Здравствуйте",
    )
    db.add(template)
    await db.flush()
    automation = Automation(
        workspace_id=ws.id, name="ClaimRetry", trigger="stage_change",
        action_type="send_template", action_config_json={"template_id": str(template.id)},
    )
    db.add(automation)
    await db.flush()
    run = AutomationRun(automation_id=automation.id, lead_id=lead.id, status="success")
    db.add(run)
    await db.flush()
    step_run = AutomationStepRun(
        automation_run_id=run.id,
        lead_id=lead.id,
        step_index=1,
        step_json={"type": "send_template", "config": {"template_id": str(template.id)}},
        scheduled_at=datetime.now(tz=timezone.utc) - timedelta(minutes=1),
        executed_at=None,
        status="pending",
        attempt_count=0,
    )
    db.add(step_run)
    await db.commit()

    # Первый «тик» захватывает строку — как в начале execute_due_step_runs.
    claimed = await automation_repo.claim_step_run(db, step_run_id=step_run.id)
    assert claimed is not None, "строка была due и свободна — первый захват должен пройти"

    # Симулируем исход «транзиентная ошибка, ретрай»: scheduled_at уходит на
    # +5 минут в будущее, executed_at остаётся NULL (см. services.py
    # execute_due_step_runs, ветка _is_transient_step_error).
    claimed.status = "pending"
    claimed.attempt_count = 1
    claimed.scheduled_at = datetime.now(tz=timezone.utc) + timedelta(minutes=5)
    await db.commit()

    # Второй, наложившийся тик уже держал этот id в своём row_ids (снятом
    # ДО ретрая) — и пробует перезахватить его по тому же контракту, что
    # использует execute_due_step_runs.
    reclaimed = await automation_repo.claim_step_run(db, step_run_id=step_run.id)

    # Текущее поведение: reclaimed НЕ None — claim_step_run смотрит только на
    # executed_at, не на scheduled_at. Строка, которую только что отодвинули
    # на 5 минут бэкоффом, всё равно доступна к немедленному повторному
    # захвату. ARCH-05b это не чинил (не входило в его acceptance) — тест
    # фиксирует факт для WORK ORDER, а не как одобрение поведения.
    assert reclaimed is not None, (
        "claim_step_run не проверяет scheduled_at — ретрай-бэкофф не защищён "
        "от немедленного повторного захвата наложившимся тиком (не баг ARCH-05b, "
        "отдельный WORK ORDER)"
    )
    assert reclaimed.id == step_run.id


# ===========================================================================
# Q-10 (P1, ARCH-JOB-01). Наложение двух тиков followup-напоминалок.
# БЫЛО: выборка без блокировки → второй тик заводил вторую напоминалку.
# СТАЛО (S-3): `FOR UPDATE SKIP LOCKED` — followup обрабатывает один тик.
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_q10_overlapping_followup_dispatch_is_serialized(db):
    from sqlalchemy import select

    from app.activity.models import Activity, ActivityType
    from app.followups.dispatcher import run_followup_dispatch
    from app.followups.models import Followup
    from app.notifications.models import Notification

    ws = await _workspace(db, "Q10")
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner")
    lead = await _lead(db, ws.id, "Компания Q10", owner_id=owner.id)
    await db.commit()

    followup = Followup(
        lead_id=lead.id,
        name="Перезвонить",
        due_at=datetime.now(tz=timezone.utc) + timedelta(hours=1),
        status="pending",
        dispatched_at=None,
    )
    db.add(followup)
    await db.commit()

    other = await _fresh_session()
    try:
        # `run_followup_dispatch` — одна транзакция на весь тик, теперь
        # с `FOR UPDATE SKIP LOCKED` (S-3). Как и в Q-9, нужен настоящий
        # параллелизм: `asyncio.gather` сталкивает обе сессии на одной и
        # той же строке.
        created_a, created_b = await asyncio.gather(
            run_followup_dispatch(db), run_followup_dispatch(other)
        )
    finally:
        await other.close()

    # было: (1, 1) — вторая напоминалка на тот же followup.
    assert sorted([created_a, created_b]) == [0, 1], (
        "followup обрабатывает ровно один тик из двух"
    )

    reminders = (
        await db.execute(
            select(Activity).where(
                Activity.lead_id == lead.id, Activity.type == ActivityType.reminder.value
            )
        )
    ).scalars().all()
    # было: 2.
    assert len(reminders) == 1, "один followup — одно напоминание"

    notifications = (
        await db.execute(
            select(Notification).where(
                Notification.user_id == owner.id, Notification.lead_id == lead.id
            )
        )
    ).scalars().all()
    # Раньше уведомление не задваивалось случайно — общим часовым
    # dedup-фильтром `notifications/services.py::_has_recent_same_kind`.
    # Теперь второго вызова просто не происходит, и одно уведомление —
    # следствие блокировки, а не совпадения.
    assert len(notifications) == 1, "один followup — одно уведомление"


# ===========================================================================
# Q-7 (P1, ARCH-JOB-02). Зомби-строки enrichment_runs в running занимают
# потолок конкурентности пространства — новый запуск получает 429.
# БЫЛО: освободить место мог только ленивый сторож в `get_latest_run`, то
# есть лишь когда кто-то откроет карточку именно зомби-лида; беат-прохода
# не было вовсе. СТАЛО (S-2): `expire_stuck_runs` гасит все просроченные
# строки разом, потолок освобождается без участия человека.
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_q7_zombie_enrichment_runs_exhaust_workspace_concurrency(db):
    from app.config import get_settings
    from app.enrichment.models import EnrichmentRun
    from app.enrichment.services import (
        EnrichmentConcurrencyLimit,
        expire_stuck_runs,
        trigger_enrichment,
    )

    ws = await _workspace(db, "Q7")
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner")
    limit = get_settings().ai_max_parallel_jobs

    old_started = datetime.now(tz=timezone.utc) - timedelta(days=3)
    for i in range(limit):
        lead = await _lead(db, ws.id, f"Зомби-лид {i}")
        run = EnrichmentRun(
            lead_id=lead.id, user_id=owner.id, status="running", started_at=old_started,
        )
        db.add(run)
    await db.commit()

    # Новый лид, к которому никто не обращался через get_latest_run —
    # ленивый сторож (F-2) ни разу не сработал ни на одну зомби-строку.
    fresh_lead = await _lead(db, ws.id, "Новый лид")
    await db.commit()

    with pytest.raises(EnrichmentConcurrencyLimit):
        # Ожидаемое по контракту: сторож должен освобождать место сам
        # (beat-задача из S-2), а не только когда кто-то откроет карточку
        # именно зомби-лида. Сейчас — 429 на всё пространство.
        await trigger_enrichment(
            db, workspace_id=ws.id, user_id=owner.id, lead_id=fresh_lead.id,
        )

    from sqlalchemy import func, select

    count_running = select(func.count(EnrichmentRun.id)).where(
        EnrichmentRun.status == "running"
    )
    assert (await db.execute(count_running)).scalar_one() == limit, (
        "до прохода сторожа зомби-строки остаются running"
    )

    # Беат-сторож S-2: тот же код, что зовёт задача
    # `expire_stuck_enrichment_runs`, только на тестовой сессии.
    expired = await expire_stuck_runs(db)
    await db.commit()
    assert expired == limit, "сторож гасит все просроченные строки за один проход"
    assert (await db.execute(count_running)).scalar_one() == 0

    # Потолок освобождён. Проверяем именно его: пройти `trigger_enrichment`
    # целиком здесь нельзя — следующий за конкурентностью охранник смотрит
    # дневной бюджет в Redis, а Redis в тестовой среде не поднят и fail-closed
    # даёт EnrichmentBudgetExceeded независимо от нашей правки.
    from app.enrichment.concurrency import (
        count_running_for_workspace,
        is_at_concurrency_limit,
    )

    assert await count_running_for_workspace(db, ws.id) == 0
    assert await is_at_concurrency_limit(db, ws.id) is False


# ===========================================================================
# Q-12 (P1, ARCH-JOB-01). Повторный base_update_apply на одном и том же
# решении без терминального состояния заводит вторую сущность.
#
# ОТКЛОНЕНИЕ ОТ ДОКУМЕНТА: Q-12 в TRANSACTION_AND_JOB_REVIEW.md описан на
# `R_ADD_SEPARATE`/`add_contact` (дубль контакта). При разведке этот путь
# оказался сломан ИНАЧЕ и раньше, чем предполагал документ — см. отдельный
# тест `test_q12_bonus_add_contact_op_is_broken_by_field_name_mismatch`
# ниже: `_execute_op` вообще не может создать контакт (падает на разборе
# аргументов, а не на дубле), так что F-8 в этой ветке не воспроизводится
# в заявленном виде. F-8 (решение без терминального состояния) полностью
# воспроизводима на соседней ветке того же `_decide_apply` — `C_LEAD_TARGET`
# + `R_KEEP` → `create_new_lead` (`services.py:588-619`), которая тем же
# способом не меняет `cf.status` при успехе. Это тот же дефект A-3, что и
# в документе, показанный на работающем пути.
# ===========================================================================

async def _base_update_job(db, ws, user, status):
    from app.base_update.models import IngestJob

    job = IngestJob(
        workspace_id=ws.id, user_id=user.id, status=status,
        file_count=1, source_filenames=["карточка.md"], stats_json={},
    )
    db.add(job)
    await db.flush()
    return job


@skip_no_pg
@pytest.mark.asyncio
async def test_q12_repeat_base_update_apply_duplicates_new_lead(db):
    from sqlalchemy import func, select

    from app.base_update import constants as c
    from app.base_update.models import IngestConflict, IngestRecord
    from app.base_update.orchestrator import run_apply_resolutions
    from app.leads.models import Lead

    ws = await _workspace(db, "Q12")
    await _default_pipeline(db, ws)
    admin = await _user(db, ws.id, "Admin", "admin")
    co = await _company(db, ws.id, "Компания Q12")
    await db.commit()

    job = await _base_update_job(db, ws, admin, c.JOB_READY)
    record = IngestRecord(
        ingest_job_id=job.id, company_name="Компания Q12", normalized_name="компания q12",
        extracted_json={"company": {"name": "Компания Q12"}},
        match_company_id=co.id, match_lead_id=None, confidence=0.9,
    )
    db.add(record)
    await db.flush()

    # C_LEAD_TARGET + R_KEEP → op "create_new_lead" (`_decide_apply`,
    # services.py:494-498): «карточки под этой компанией нет, завести
    # новую», то же семейство риска, что и `add_separate` для контакта.
    conflict = IngestConflict(
        ingest_job_id=job.id, ingest_record_id=record.id,
        type=c.C_LEAD_TARGET, target_kind=c.TK_LEAD, field_name=None,
        base_value=None, incoming_value=None, candidates_json=None,
        status=c.CONFLICT_RESOLVED, resolution=c.R_KEEP, resolved_value=None,
    )
    db.add(conflict)
    await db.commit()

    count_stmt = select(func.count(Lead.id)).where(
        Lead.workspace_id == ws.id, Lead.company_name == "Компания Q12", Lead.source == "base_update",
    )

    # Первый прогон worker'а — создаёт лид.
    await run_apply_resolutions(db=db, job_id=job.id)
    assert (await db.execute(count_stmt)).scalar_one() == 1

    await db.refresh(conflict)
    # F-8: успешно применённое решение остаётся `resolved` — терминального
    # состояния «применено» у конфликта нет ни у одной ветки `_decide_apply`.
    assert conflict.status == c.CONFLICT_RESOLVED

    # Второй прогон (человек нажал «применить» ещё раз, или это повторная
    # доставка той же задачи) — worker снова видит тот же CONFLICT_RESOLVED.
    await run_apply_resolutions(db=db, job_id=job.id)

    # Ожидаемое по контракту: повтор не должен заводить вторую карточку —
    # у решения должно быть терминальное состояние (A-3). Сейчас заводит.
    assert (await db.execute(count_stmt)).scalar_one() == 2, (
        "повтор применения решения не должен заводить дубликат — но заводит"
    )


@skip_no_pg
@pytest.mark.asyncio
async def test_q12_bonus_add_contact_op_maps_contact_field_names(db):
    """Побочная находка разведки Q-12 (ARCH-DELTA-001), не из документа фазы 1.

    БЫЛО: `_execute_op`'s `add_contact` собирал аргументы `create_contact`
    как `{"telegram": …, "linkedin": …}`, а модель `Contact` называет эти
    поля `telegram_url`/`linkedin_url` (`app/contacts/models.py:63-64`).
    ЛЮБОЙ `R_ADD_SEPARATE` по контакту падал с `TypeError: 'telegram' is
    an invalid keyword argument for Contact`, конфликт возвращался в
    `open`, контактов создавалось 0.

    СТАЛО: `CONTACT_FIELD_ALIASES` переводит имена извлечённой карточки в
    имена колонок — контакт создаётся, запись без ошибки, статус конфликта
    остаётся `resolved` (терминального состояния у применённого решения
    по-прежнему нет — это F-8/A-3, отдельный вопрос).
    """
    from sqlalchemy import func, select

    from app.base_update import constants as c
    from app.base_update.models import IngestConflict, IngestRecord
    from app.base_update.orchestrator import run_apply_resolutions
    from app.contacts.models import Contact

    ws = await _workspace(db, "Q12-bonus")
    await _default_pipeline(db, ws)
    admin = await _user(db, ws.id, "Admin", "admin")
    co = await _company(db, ws.id, "Компания Q12b")
    lead = await _lead(db, ws.id, "Лид Q12b", company_id=co.id)
    await db.commit()

    job = await _base_update_job(db, ws, admin, c.JOB_READY)
    record = IngestRecord(
        ingest_job_id=job.id, company_name="Компания Q12b", normalized_name="компания q12b",
        extracted_json={"company": {"name": "Компания Q12b"}},
        match_company_id=co.id, match_lead_id=lead.id, confidence=0.9,
    )
    db.add(record)
    await db.flush()

    contact_payload = {
        "name": "Новый ЛПР", "title": "CEO", "role_type": "economic_buyer",
        "email": "new-lpr@example.com", "phone": None,
        "telegram": "@new_lpr", "linkedin": "https://linkedin.com/in/new-lpr",
    }
    conflict = IngestConflict(
        ingest_job_id=job.id, ingest_record_id=record.id,
        type=c.C_CONTACT_MISMATCH, target_kind=c.TK_CONTACT, field_name="name",
        base_value=None, incoming_value=None, candidates_json=[contact_payload],
        status=c.CONFLICT_RESOLVED, resolution=c.R_ADD_SEPARATE, resolved_value=None,
    )
    db.add(conflict)
    await db.commit()

    await run_apply_resolutions(db=db, job_id=job.id)

    # было: 0 (падало на TypeError) → стало: 1 созданный контакт.
    count_stmt = select(func.count(Contact.id)).where(Contact.lead_id == lead.id)
    assert (await db.execute(count_stmt)).scalar_one() == 1, "add_contact создаёт отдельный контакт"

    created = (
        await db.execute(select(Contact).where(Contact.lead_id == lead.id))
    ).scalars().one()
    assert created.name == "Новый ЛПР"
    assert created.email == "new-lpr@example.com"
    # Поля-псевдонимы доезжают до колонок модели: не только «конструктор не
    # падает», но и значения из решения реально записаны в telegram_url/
    # linkedin_url — а не потеряны и не осели под сырыми именами
    # `telegram`/`linkedin`, которых у модели Contact нет.
    assert created.telegram_url == "@new_lpr"
    assert created.linkedin_url == "https://linkedin.com/in/new-lpr"
    assert created.source == "base_update"

    await db.refresh(record)
    # было: "add_contact failed: 'telegram' is an invalid keyword argument…"
    assert record.error is None

    await db.refresh(conflict)
    # было: CONFLICT_OPEN (откат после неудачи) → стало: успех статус не трогает.
    assert conflict.status == c.CONFLICT_RESOLVED


# ===========================================================================
# Q-3 (P2, ARCH-JOB-02). Обрыв импорта посередине. БЫЛО: задание навсегда
# оставалось в `running`, `/apply` отвечал 409, а строка обрыва терялась.
# СТАЛО: сторож закрывает задание, `/apply` продолжает с той же строки.
# ===========================================================================

async def _age_progress(db, job, minutes):
    job.progress_at = datetime.now(tz=timezone.utc) - timedelta(minutes=minutes)
    await db.commit()


async def _run_dying_on_second_row(db, job_id, exc):
    from app.import_export import validators as validators_mod

    real = validators_mod.validate_row
    calls = {"n": 0}

    def dying(row):
        calls["n"] += 1
        if calls["n"] == 2:
            raise exc
        return real(row)

    validators_mod.validate_row = dying
    try:
        return await run_import_worker(db, job_id)
    finally:
        validators_mod.validate_row = real


@skip_no_pg
@pytest.mark.asyncio
async def test_q3_interrupted_import_is_closed_and_continues(db, no_queue):
    from app.import_export import services as import_svc

    ws, owner = await _import_setup(db, "Q3")
    names = ["А первая", "Б вторая", "В третья", "Г четвёртая"]
    job = _import_job(ws, owner, names, status="previewed")
    db.add(job)
    await db.commit()
    path = f"/api/import/jobs/{job.id}/apply"

    assert (await call(db, owner, "POST", path)).status_code == 202
    with pytest.raises(KeyboardInterrupt):
        await _run_dying_on_second_row(db, job.id, KeyboardInterrupt())

    await db.refresh(job)
    assert (job.status, job.processed) == ("running", 1), "строка обрыва не засчитана"
    # Пока сторож не признал импорт мёртвым, второй запуск невозможен.
    assert (await call(db, owner, "POST", path)).status_code == 409

    await _age_progress(db, job, 1)
    assert await import_svc.expire_stuck_imports(db) == 0, "свежий импорт не трогаем"
    await _age_progress(db, job, 6)
    assert await import_svc.expire_stuck_imports(db) == 1
    await db.commit()
    await db.refresh(job)
    assert job.status == "failed" and "1 из 4" in job.error_summary

    r = await call(db, owner, "POST", path)
    assert r.status_code == 202 and r.json()["error_summary"] is None
    assert len(no_queue) == 2
    await run_import_worker(db, job.id)

    await db.refresh(job)
    assert (job.status, job.processed, job.succeeded) == ("succeeded", 4, 4)
    assert await _lead_names(db, ws.id) == names


@skip_no_pg
@pytest.mark.asyncio
async def test_q3_time_limit_closes_job_at_once_and_keeps_the_row(db):
    from celery.exceptions import SoftTimeLimitExceeded

    ws, owner = await _import_setup(db, "Q3-limit")
    job = _import_job(ws, owner, ["Первая", "Вторая", "Третья"])
    db.add(job)
    await db.commit()

    await _run_dying_on_second_row(db, job.id, SoftTimeLimitExceeded())

    await db.refresh(job)
    assert (job.status, job.processed, job.failed) == ("failed", 1, 0)
    assert job.resumable


@skip_no_pg
@pytest.mark.asyncio
async def test_q3_finished_with_errors_is_not_resumable(db, no_queue):
    ws, owner = await _import_setup(db, "Q3-done")
    job = _import_job(
        ws, owner, ["Первая", "Вторая"], status="failed", processed=2, succeeded=1, failed=1
    )
    db.add(job)
    await db.commit()

    r = await call(db, owner, "POST", f"/api/import/jobs/{job.id}/apply")
    assert r.status_code == 409
    assert no_queue == []


@skip_no_pg
@pytest.mark.asyncio
async def test_f1_queue_failure_is_reported_and_apply_can_be_retried(db, monkeypatch):
    """БЫЛО: очередь недоступна — ответ 202 и вечное «выполняется» (F-1)."""
    from app.scheduled.celery_app import celery_app

    ws, owner = await _import_setup(db, "F1")
    job = _import_job(ws, owner, ["Первая"], status="previewed")
    db.add(job)
    await db.commit()
    path = f"/api/import/jobs/{job.id}/apply"

    def broken(*a, **kw):
        raise ConnectionError("redis down")

    monkeypatch.setattr(celery_app, "send_task", broken)
    r = await call(db, owner, "POST", path)
    assert r.status_code == 503 and "Не удалось запустить импорт" in r.json()["detail"]
    await db.refresh(job)
    assert job.status == "previewed"

    monkeypatch.setattr(celery_app, "send_task", lambda *a, **kw: None)
    assert (await call(db, owner, "POST", path)).status_code == 202


@skip_no_pg
@pytest.mark.asyncio
async def test_q3_bulk_update_continues_from_processed(db, monkeypatch):
    from app.import_export import diff_engine
    from app.import_export.diff_engine import DiffItem, diff_to_jsonable

    ws, owner = await _import_setup(db, "Q3-bulk")
    items = [
        DiffItem(action="create", company_name=n, lead_id=None, changes=[], error=None)
        for n in ("Первая", "Вторая", "Третья")
    ]
    job = _import_job(
        ws, owner, ["Первая", "Вторая", "Третья"], processed=2, succeeded=2,
        format="bulk_update_yaml",
        diff_json={"type": "bulk_update", "items": diff_to_jsonable(items)},
    )
    db.add(job)
    await db.commit()

    applied = []

    async def record(session, *, item, **kw):
        applied.append(item.company_name)
        return True

    monkeypatch.setattr(diff_engine, "apply_diff_item", record)
    from app.scheduled import jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "_run_bulk_import", jobs_mod._run_bulk_update)
    await run_import_worker(db, job.id)

    assert applied == ["Третья"]
    await db.refresh(job)
    assert (job.status, job.processed, job.succeeded) == ("succeeded", 3, 3)


# ===========================================================================
# S-6 (P1, ARCH-JOB-03). `receive()` откладывает постановку задач до после
# коммита — вызывающий (вебхук) гоняет `after_commit` строго после
# `db.commit()`. БЫЛО: задача уходила в очередь до коммита; откат оставлял
# её в очереди навсегда, а worker мог прийти за сообщением, которого в базе
# ещё (или уже) нет.
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_s6_enqueue_happens_after_commit_not_before(db, monkeypatch, no_queue):
    from app.inbox import message_services as msg_svc
    from app.inbox.schemas import WebhookPayload

    ws = await _workspace(db, "S6-happy")
    await db.commit()

    payload = WebhookPayload(
        channel="phone",
        direction="inbound",
        external_id="s6-call-1",
        sender_id="79161112233",
        body="Входящий звонок",
        media_url="https://mango.example/rec-s6.mp3",
        call_duration=90,
        call_status="answered",
    )

    msg, created, after_commit = await msg_svc.receive(
        db, workspace_id=ws.id, payload=payload
    )
    assert created is True
    assert len(after_commit) == 1, "звонок с записью откладывает ровно одну постановку"

    order: list[str] = []
    real_commit = db.commit

    async def _commit_and_record():
        await real_commit()
        order.append("commit")

    monkeypatch.setattr(db, "commit", _commit_and_record)

    # Тот же порядок, что в `phone_webhook`: сначала commit, потом очередь.
    await db.commit()
    for enqueue in after_commit:
        enqueue()
        order.append("send_task")

    assert order == ["commit", "send_task"], "задача ставится строго после коммита"
    assert len(no_queue) == 1
    assert no_queue[0][0] == "app.scheduled.jobs.transcribe_call"


@skip_no_pg
@pytest.mark.asyncio
async def test_s6_failed_commit_leaves_queue_empty(db, monkeypatch, no_queue):
    from app.inbox import message_services as msg_svc
    from app.inbox.schemas import WebhookPayload

    ws = await _workspace(db, "S6-fail")
    await db.commit()

    payload = WebhookPayload(
        channel="phone",
        direction="inbound",
        external_id="s6-call-2",
        sender_id="79161112244",
        body="Входящий звонок",
        media_url="https://mango.example/rec-s6-2.mp3",
        call_duration=90,
        call_status="answered",
    )

    msg, created, after_commit = await msg_svc.receive(
        db, workspace_id=ws.id, payload=payload
    )
    assert len(after_commit) == 1

    async def _boom():
        raise RuntimeError("симуляция сбоя commit")

    monkeypatch.setattr(db, "commit", _boom)

    # Ровно то, что делает вебхук: `await db.commit()` без try/except —
    # исключение уходит наружу ДО цикла постановки задач.
    with pytest.raises(RuntimeError):
        await db.commit()
        for enqueue in after_commit:
            enqueue()

    assert no_queue == [], "commit упал — задача в очередь не попала"


# ===========================================================================
# S-4 (P1, ARCH-JOB-05). Повтор `run_enrichment` на терминальном run (Q-8)
# не должен идти в LLM второй раз — докстрока обещала идемпотентность, но
# статус на входе не проверялся: второй счёт за токены, второе списание в
# бюджет дня, вторая карточка `enrichment_done`.
# ===========================================================================

@skip_no_pg
@pytest.mark.asyncio
async def test_s4_terminal_enrichment_run_skips_llm(db, monkeypatch):
    from app.enrichment import orchestrator as orch
    from app.enrichment.models import EnrichmentRun

    ws = await _workspace(db, "S4")
    await _default_pipeline(db, ws)
    owner = await _user(db, ws.id, "Owner")
    lead = await _lead(db, ws.id, "Компания S4", owner_id=owner.id)
    await db.commit()

    run = EnrichmentRun(
        lead_id=lead.id, user_id=owner.id, status="succeeded",
        finished_at=datetime.now(tz=timezone.utc),
    )
    db.add(run)
    await db.commit()

    def _boom(*a, **kw):
        raise AssertionError(
            "run_enrichment не должен строить запросы для терминального run"
        )

    # `_build_queries` — первый вызов внутри пайплайна ПОСЛЕ guard'а по
    # статусу (orchestrator.py:695). Если бы охранник S-4 пропустил
    # терминальный run дальше, тест упал бы здесь, а не прошёл молча.
    monkeypatch.setattr(orch, "_build_queries", _boom)

    await orch.run_enrichment(db=db, run_id=run.id)

    await db.refresh(run)
    # было бы (без охранника): второй прогон — LLM/бюджет/уведомление ещё
    # раз, run перезаписан. Стало: терминальный run не тронут.
    assert run.status == "succeeded"
    assert run.result_json is None

