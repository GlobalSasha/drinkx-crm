"""Напоминания о сроках проектов (ежедневная задача beat). Needs PostgreSQL."""
from __future__ import annotations

import asyncio
import re
import uuid
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import delete, select

from app.auth.models import User, Workspace
from app.daily_plan.models import ScheduledJob
from app.notifications.models import Notification
from app.notifications.push import PUSH_KINDS, build_payload
from app.projects import reminders
from app.projects.models import Project, ProjectStep
from app.projects.reminders import run_project_reminders
from app.scheduled import jobs
from tests.conftest import POSTGRES_AVAILABLE
from tests.test_projects_api import _lead, _user, call

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")

# Далёкое прошлое: другие тесты сохраняют проекты со сроками от настоящего «сегодня».
TODAY = date(2001, 3, 10)
NOW = datetime(2001, 3, 10, 6, 0, tzinfo=timezone.utc)  # 09:00 МСК


def _day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


@pytest.fixture(autouse=True)
def _no_broker():
    with patch("app.scheduled.jobs.send_push", MagicMock()) as fake:
        yield fake


@pytest.fixture
async def db():
    """Задача сама делает commit и rollback: здесь они закрывают только
    savepoint, а всё записанное откатывается после теста."""
    from sqlalchemy.ext.asyncio import AsyncSession

    from tests.conftest import _test_engine

    async with _test_engine.connect() as conn:
        outer = await conn.begin()
        async with AsyncSession(
            bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as session:
            yield session
        await outer.rollback()


async def _project(db, workspace, owner, *, company="Ромашка", steps=(), **kw):
    lead = await _lead(db, workspace, owner, name=company)
    project = Project(workspace_id=workspace.id, lead_id=lead.id, name="Пилот", **kw)
    db.add(project)
    await db.flush()
    rows = [ProjectStep(project_id=project.id, position=i, **s) for i, s in enumerate(steps)]
    db.add_all(rows)
    await db.commit()
    return lead, project, rows


async def _sent(db, lead):
    rows = await db.scalars(
        select(Notification)
        .where(Notification.lead_id == lead.id)
        .execution_options(populate_existing=True))
    return list(rows)


async def _titles(db, lead):
    return sorted(n.title for n in await _sent(db, lead))


@skip_no_pg
async def test_soon_and_due_once_each(db, workspace, user):
    lead, project, [step] = await _project(
        db, workspace, user,
        steps=[{"name": "Монтаж", "ends_on": _day(3), "responsible": "Антон"}])

    await run_project_reminders(db, NOW)
    assert await run_project_reminders(db, NOW) == 0
    assert await run_project_reminders(db, NOW + timedelta(days=1)) == 0
    [soon] = await _sent(db, lead)
    assert (soon.kind, soon.title, soon.body) == (
        "project_due", "Через 3 дня срок: Монтаж", "Ромашка · отвечает Антон")
    assert (soon.user_id, soon.project_id, soon.workspace_id) == (
        user.id, project.id, workspace.id)

    await run_project_reminders(db, NOW + timedelta(days=3))
    assert await run_project_reminders(db, NOW + timedelta(days=4)) == 0
    assert await _titles(db, lead) == ["Сегодня срок: Монтаж", "Через 3 дня срок: Монтаж"]


@skip_no_pg
@pytest.mark.parametrize("offset, title", [
    (4, None),
    (3, "Через 3 дня срок: Монтаж"),
    (2, "Через 2 дня срок: Монтаж"),
    (1, "Через 1 день срок: Монтаж"),
    (0, "Сегодня срок: Монтаж"),
    (-1, "Срок прошёл: Монтаж"),
    (-2, "Срок прошёл: Монтаж"),
    (-3, None),
])
async def test_deadline_window(db, workspace, user, offset, title):
    lead, *_ = await _project(
        db, workspace, user, status="running",
        steps=[{"name": "Монтаж", "ends_on": _day(offset)}])
    await run_project_reminders(db, NOW)
    assert await _titles(db, lead) == ([title] if title else [])
    assert all(n.body == "Ромашка" for n in await _sent(db, lead))


@skip_no_pg
async def test_today_is_moscow_day(db, workspace, user):
    lead, *_ = await _project(
        db, workspace, user, steps=[{"name": "Монтаж", "ends_on": TODAY}])
    await run_project_reminders(db, datetime(2001, 3, 9, 22, 0, tzinfo=timezone.utc))
    assert await _titles(db, lead) == ["Сегодня срок: Монтаж"]


@skip_no_pg
async def test_two_steps_same_day_both_notified(db, workspace, user):
    lead, *_ = await _project(db, workspace, user, steps=[
        {"name": "Документы", "ends_on": TODAY}, {"name": "Локации", "ends_on": TODAY}])
    assert await run_project_reminders(db, NOW) == 2
    assert await _titles(db, lead) == ["Сегодня срок: Документы", "Сегодня срок: Локации"]


@skip_no_pg
async def test_long_step_name_is_cut_to_title_column(db, workspace, user):
    lead, *_ = await _project(
        db, workspace, user, steps=[{"name": "я" * 200, "ends_on": TODAY}])
    await run_project_reminders(db, NOW)
    [title] = await _titles(db, lead)
    assert len(title) == 200 and title.startswith("Сегодня срок: яяя")


@skip_no_pg
async def test_moved_deadline_reminds_again(db, workspace, user):
    lead, _, [step] = await _project(
        db, workspace, user, steps=[{"name": "Монтаж", "ends_on": _day(1)}])
    await run_project_reminders(db, NOW)
    step.ends_on = _day(2)
    await db.commit()
    await run_project_reminders(db, NOW)
    assert await _titles(db, lead) == [
        "Через 1 день срок: Монтаж", "Через 2 дня срок: Монтаж"]


@skip_no_pg
async def test_done_step_and_finished_project_silent(db, workspace, user):
    done, *_ = await _project(db, workspace, user, steps=[
        {"name": "Монтаж", "ends_on": TODAY, "done_at": NOW}])
    silent = [done]
    for status in ("won", "lost"):
        lead, *_ = await _project(
            db, workspace, user, status=status, planned_start=TODAY,
            steps=[{"name": "Монтаж", "ends_on": TODAY}])
        silent.append(lead)
    await run_project_reminders(db, NOW)
    for lead in silent:
        assert await _sent(db, lead) == []


@skip_no_pg
@pytest.mark.parametrize("status, offset, expected", [
    ("preparation", 1, False),
    ("preparation", 0, True),
    ("preparation", -2, True),
    ("preparation", -3, False),
    ("running", 0, False),
])
async def test_planned_start_reminder_only_before_launch(
    db, workspace, user, status, offset, expected
):
    lead, project, _ = await _project(
        db, workspace, user, status=status, planned_start=_day(offset))
    await run_project_reminders(db, NOW)
    assert await run_project_reminders(db, NOW) == 0
    title = f"Плановый запуск: {_day(offset):%d.%m.%Y}"
    assert [(n.title, n.body, n.project_id) for n in await _sent(db, lead)] == (
        [(title, "Ромашка", project.id)] if expected else [])


@skip_no_pg
async def test_pool_lead_has_no_recipient(db, workspace, user):
    due = {"planned_start": TODAY, "steps": [{"name": "Монтаж", "ends_on": TODAY}]}
    pool, *_ = await _project(db, workspace, None, **due)
    trashed, *_ = await _project(db, workspace, user, **due)
    archived, *_ = await _project(db, workspace, user, **due)
    trashed.deleted_at = archived.archived_at = NOW
    gone = await _user(db, workspace)
    gone.deactivated_at = NOW
    left, project, [step] = await _project(db, workspace, gone, **due)

    await run_project_reminders(db, NOW)
    for lead in (pool, trashed, archived, left):
        assert await _sent(db, lead) == []
    # отметки нет: новый ответственный напоминание получит
    await db.refresh(project)
    await db.refresh(step)
    assert (project.start_reminded_for, step.due_reminded_for) == (None, None)
    left.assigned_to = user.id
    await db.commit()
    await run_project_reminders(db, NOW)
    assert len(await _sent(db, left)) == 2


@skip_no_pg
async def test_no_silence_reminder(db, workspace, user):
    """Пилот идёт 60 дней без единого события и без сроков впереди."""
    lead, *_ = await _project(
        db, workspace, user, status="running", planned_start=_day(-60),
        started_on=_day(-60), steps=[{"name": "Наблюдение"}])
    await run_project_reminders(db, NOW)
    assert await _sent(db, lead) == []


@skip_no_pg
async def test_one_failing_project_does_not_stop_the_rest(
    db, workspace, user, monkeypatch, _no_broker
):
    due = {"steps": [{"name": "Монтаж", "ends_on": TODAY}]}
    broken, _, [broken_step] = await _project(db, workspace, user, **due)
    fine, *_ = await _project(db, workspace, user, **due)
    broken_id = broken.id
    real = reminders.notify

    async def failing(*args, **kwargs):
        row = await real(*args, **kwargs)  # уведомление уже записано
        if kwargs["lead_id"] == broken_id:
            raise RuntimeError("boom")
        return row

    monkeypatch.setattr(reminders, "notify", failing)
    # через настоящую обёртку задачи: в журнале она должна стать failed
    engine = MagicMock(dispose=AsyncMock())
    monkeypatch.setattr(
        jobs, "_build_task_engine_and_factory",
        lambda: (engine, lambda: nullcontext(db)))
    with patch.object(reminders, "log") as log:
        result = await jobs._run(
            "project_reminders", lambda s: run_project_reminders(s, NOW))

    # всего проектов может быть больше двух: другие тесты оставляют свои
    assert re.fullmatch(r"RuntimeError: Не обработано проектов: 1 из \d+", result["error"])
    audit = await db.scalar(
        select(ScheduledJob)
        .where(ScheduledJob.job_name == "project_reminders")
        .execution_options(populate_existing=True))
    assert (audit.status, audit.error) == ("failed", result["error"])
    _no_broker.delay.assert_called_once()

    for row in (fine, broken):
        await db.refresh(row)  # rollback сбросил загруженное
    assert await _titles(db, fine) == ["Сегодня срок: Монтаж"]
    assert await _sent(db, broken) == []
    await db.refresh(broken_step)
    assert broken_step.due_reminded_for is None
    log.exception.assert_called_once()


@skip_no_pg
async def test_parallel_runs_notify_once():
    from tests.conftest import _test_session_factory as factory

    async with factory() as s:
        ws = Workspace(name="Parallel", plan="pro", sprint_capacity_per_week=20)
        s.add(ws)
        await s.flush()
        owner = await _user(s, ws)
        lead, *_ = await _project(
            s, ws, owner, planned_start=TODAY,
            steps=[{"name": "Монтаж", "ends_on": TODAY}])

    async def run():
        async with factory() as s:
            await run_project_reminders(s, NOW)

    try:
        await asyncio.gather(run(), run(), run())
        async with factory() as s:
            assert await _titles(s, lead) == [
                "Плановый запуск: 10.03.2001", "Сегодня срок: Монтаж"]
    finally:
        async with factory() as s:
            await s.execute(delete(User).where(User.workspace_id == ws.id))
            await s.execute(delete(Workspace).where(Workspace.id == ws.id))
            await s.commit()


@skip_no_pg
async def test_notification_api_returns_project_id(db, workspace, user):
    _, project, _ = await _project(
        db, workspace, user, steps=[{"name": "Монтаж", "ends_on": TODAY}])
    await run_project_reminders(db, NOW)
    status, out = await call(db, user, "GET", "/notifications")
    assert status == 200
    assert [n["project_id"] for n in out["items"]] == [str(project.id)]


def test_push_url_opens_project():
    project_id, lead_id = uuid.uuid4(), uuid.uuid4()
    n = Notification(id=uuid.uuid4(), kind="project_due", title="Сегодня срок: Монтаж",
                     body="Ромашка", lead_id=lead_id, project_id=project_id)
    assert build_payload(n)["url"] == f"/projects/{project_id}"
    assert "project_due" in PUSH_KINDS
