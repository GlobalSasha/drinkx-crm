"""Правила раздела «Проекты»: день пилота, чего не хватает, порядок списка,
«один незавершённый проект на лид». Правила на строках Postgres."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.notifications.models import Notification
from app.projects.models import Project, ProjectPoint, ProjectStep
from app.projects.rules import (
    HAS_OPEN_PROJECT_SQL,
    has_open_project,
    list_key,
    missing_items,
    msk_today,
    project_day,
)
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")

TODAY = date(2027, 3, 20)


def proj(**kw) -> Project:
    kw.setdefault("name", "Пилот · Ромашка")
    kw.setdefault("status", "preparation")
    kw.setdefault("created_at", datetime(2027, 1, 1, tzinfo=timezone.utc))
    return Project(**kw)


def default_steps(**kw) -> list[ProjectStep]:
    return [
        ProjectStep(name=name, position=i, **kw)
        for i, name in enumerate(("Документы", "Локации"))
    ]


async def _lead(db, workspace):
    from app.leads.models import Lead

    lead = Lead(workspace_id=workspace.id, company_name="Ромашка")
    db.add(lead)
    await db.flush()
    return lead


async def _project(db, workspace, lead=None, **kw) -> Project:
    lead = lead or await _lead(db, workspace)
    p = proj(workspace_id=workspace.id, lead_id=lead.id, **kw)
    db.add(p)
    await db.flush()
    return p


def test_msk_today_turns_over_at_moscow_midnight():
    assert msk_today(datetime(2027, 3, 9, 20, 59, tzinfo=timezone.utc)) == date(2027, 3, 9)
    assert msk_today(datetime(2027, 3, 9, 21, 0, tzinfo=timezone.utc)) == date(2027, 3, 10)


def test_launch_day_is_first():
    assert project_day(proj(started_on=date(2027, 3, 8)), date(2027, 3, 8)) == 1
    assert project_day(proj(started_on=date(2027, 3, 8)), date(2027, 4, 23)) == 47


def test_no_day_before_launch():
    assert project_day(proj(planned_start=date(2027, 3, 8)), TODAY) is None
    assert project_day(proj(status="lost", finished_at=datetime.now(timezone.utc)), TODAY) is None


def test_day_stops_when_finished():
    p = proj(status="won", started_on=date(2027, 3, 8),
             finished_at=datetime(2027, 3, 9, 22, 30, tzinfo=timezone.utc))  # 10 марта по Москве
    assert project_day(p, date(2027, 6, 1)) == 3


def test_missing_items_of_empty_project():
    assert missing_items(proj(), default_steps(), []) == ["documents", "locations", "equipment", "start"]


@pytest.mark.parametrize("closed_by", ["step", "link"])
def test_nothing_missing(closed_by):
    p = proj(planned_start=date(2027, 4, 1), equipment=[{"equipment": "S400", "quantity": 1}])
    steps = default_steps()
    if closed_by == "step":
        steps[0].done_at = datetime.now(timezone.utc)
    else:
        p.documents = [{"title": "Договор", "url": "https://example.com/d"}]
    assert missing_items(p, steps, [ProjectPoint(name="ТЦ Север")]) == []


def test_locations_need_every_point_named_and_fact_start_counts():
    p = proj(started_on=date(2027, 3, 1))
    points = [ProjectPoint(name="ТЦ Север"), ProjectPoint(name="  ")]
    assert missing_items(p, default_steps(), points) == ["documents", "locations", "equipment"]


def test_done_locations_step_does_not_close_documents():
    steps = default_steps()
    steps[1].done_at = datetime.now(timezone.utc)
    assert "documents" in missing_items(proj(), steps, [])


def test_order_overdue_and_problem_first():
    # просроченный этап и точка "problem" → раньше обычных; обычные — по дате запуска, без даты в конце
    def step(ends_on, done=False):
        return ProjectStep(name="Меню", ends_on=ends_on,
                           done_at=datetime.now(timezone.utc) if done else None)

    yesterday = TODAY - timedelta(days=1)
    items = {
        "без даты": (proj(), [], []),
        # срок сегодня и закрытый вчерашний — не просрочка
        "апрель": (proj(planned_start=date(2027, 4, 1)),
                   [step(TODAY), step(yesterday, done=True)], []),
        # фактическая дата важнее плановой
        "март": (proj(status="running", planned_start=date(2027, 5, 1),
                      started_on=date(2027, 3, 1)), [], []),
        "проблема": (proj(planned_start=date(2027, 6, 1)), [],
                     [ProjectPoint(name="ТЦ", status="problem")]),
        "просрочен": (proj(planned_start=date(2027, 5, 1)), [step(yesterday)], []),
    }
    ordered = sorted(items, key=lambda n: list_key(*items[n], TODAY))
    assert ordered == ["просрочен", "проблема", "март", "апрель", "без даты"]


@pytest.mark.parametrize("status", ["won", "lost"])
def test_finished_project_needs_no_attention(status):
    p = proj(status=status, started_on=date(2027, 3, 1))
    steps = [ProjectStep(name="Меню", ends_on=TODAY - timedelta(days=1))]
    points = [ProjectPoint(name="ТЦ", status="problem")]
    assert list_key(p, steps, points, TODAY) == list_key(p, [], [], TODAY)


def test_order_tie_is_broken_by_creation_time():
    older = proj(created_at=datetime(2027, 1, 1, tzinfo=timezone.utc))
    newer = proj(created_at=datetime(2027, 1, 2, tzinfo=timezone.utc))
    assert list_key(older, [], [], TODAY) < list_key(newer, [], [], TODAY)


@skip_no_pg
@pytest.mark.asyncio
async def test_new_rows_get_safe_defaults(db, workspace):
    lead = await _lead(db, workspace)
    # мимо ORM — работают именно серверные значения по умолчанию
    row = (await db.execute(text(
        "INSERT INTO projects (id, workspace_id, lead_id, name) "
        "VALUES (gen_random_uuid(), :w, :l, 'Пилот') "
        "RETURNING status, equipment, criteria, people, documents"
    ), {"w": workspace.id, "l": lead.id})).one()
    assert tuple(row) == ("preparation", [], [], [], [])


@skip_no_pg
@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["preparation", "running", "won", "lost"])
async def test_has_open_project_and_raw_sql(db, workspace, status):
    lead = await _lead(db, workspace)
    other = await _lead(db, workspace)
    await _project(db, workspace, lead, status=status)
    expected = status in ("preparation", "running")

    assert await has_open_project(db, lead.id) is expected
    assert await has_open_project(db, other.id) is False
    ids = (await db.execute(
        text(f"SELECT l.id FROM leads l WHERE {HAS_OPEN_PROJECT_SQL}")
    )).scalars().all()
    assert (lead.id in ids) is expected
    assert other.id not in ids


@skip_no_pg
@pytest.mark.asyncio
async def test_lead_has_one_open_project_but_many_finished(db, workspace):
    lead = await _lead(db, workspace)
    for status in ("won", "lost", "lost", "preparation"):
        await _project(db, workspace, lead, status=status)
    with pytest.raises(IntegrityError, match="uq_projects_open_lead"):
        await _project(db, workspace, lead, status="running")


@skip_no_pg
@pytest.mark.asyncio
async def test_deleting_project_removes_children_and_keeps_notification(db, workspace, user):
    p = await _project(db, workspace)
    db.add_all([ProjectStep(project_id=p.id, name="Документы", position=0),
                ProjectPoint(project_id=p.id, name="ТЦ Север", position=0)])
    note = Notification(workspace_id=workspace.id, user_id=user.id, kind="system",
                        title="Срок этапа", project_id=p.id)
    db.add(note)
    await db.flush()

    project_id = p.id
    await db.delete(p)
    await db.flush()
    await db.refresh(note)

    assert note.project_id is None
    assert (await db.execute(select(ProjectStep).where(ProjectStep.project_id == project_id))).scalars().all() == []
    assert (await db.execute(select(ProjectPoint).where(ProjectPoint.project_id == project_id))).scalars().all() == []


def test_notification_model_alone_knows_the_projects_table():
    """`notifications.project_id` ссылается на `projects`. Если процесс не
    импортировал модели проектов, запись любого уведомления падает на FK."""
    proc = subprocess.run(
        [sys.executable, "-c",
         "import app.auth.models, app.leads.models, app.notifications.models\n"
         "from app.common.models import Base\n"
         "[fk.column for fk in Base.metadata.tables['notifications'].foreign_keys]"],
        cwd=Path(__file__).resolve().parents[1], env=dict(os.environ, PYTHONPATH="."),
        capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
