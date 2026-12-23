"""Что незавершённый проект меняет в правилах лида: закрытие, передача,
объединение, «застряло» и «устаревает».

Два правила держатся всегда: у лида не больше одного незавершённого проекта,
у закрытого лида — ни одного. Needs PostgreSQL.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text, update

from app.activity.models import Activity
from app.automation.stage_change import move_stage
from app.company import repositories as company
from app.company.budget import company_budget
from app.leads import services as lead_services
from app.leads.analytics import forecast_summary
from app.leads.handover import FRESH_TASK_SOURCE
from app.leads.models import Lead, LeadStageHistory
from app.leads.rotting import recompute_workspace_rotting
from app.pipelines.models import Stage
from app.projects.models import Project
from tests.conftest import POSTGRES_AVAILABLE, _test_session_factory
from tests.test_projects_api import _create, _lead, _set, _stage, _user, call

pytestmark = [
    pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL"),
    pytest.mark.asyncio,
]

NOW = datetime.now(timezone.utc)
NO_REASON = "Причина не указана"
TWO_OPEN = "Сначала завершите один из двух проектов"
CLOSED_MASTER = "Сделайте основным открытый лид"


@pytest.fixture
def stages(pipeline):
    return {"new": pipeline[1]}


@pytest.fixture
async def funnel(db, pipeline, stages):
    pipe, _ = pipeline
    stages["pilot"] = await _stage(db, pipe, "Пилот", 3, rot_days=14)
    stages["won"] = await _stage(db, pipe, "Выиграно", 8, is_won=True)
    stages["lost"] = await _stage(db, pipe, "Отказ", 9, is_lost=True)
    return stages


async def _on(db, workspace, owner, stage, **kw):
    return await _lead(db, workspace, owner, pipeline_id=stage.pipeline_id, stage_id=stage.id, **kw)


async def _project(db, project_id):
    return (await db.execute(
        select(Project.status, Project.lost_reason, Project.finished_at, Project.lead_id)
        .where(Project.id == uuid.UUID(project_id))
    )).one()


async def _events(db, lead_id):
    """(событие, автор) проекта в ленте лида."""
    rows = await db.scalars(
        select(Activity).where(Activity.lead_id == lead_id, Activity.type == "system")
        .order_by(Activity.created_at))
    return [(a.payload_json["event"], a.user_id) for a in rows
            if a.payload_json.get("source") == "project"]


async def _move(db, actor, lead, stage, **body):
    status, out = await call(db, actor, "POST", f"/leads/{lead.id}/move-stage",
                             {"stage_id": str(stage.id), **body})
    assert status == 200, out


# --- закрытие ---------------------------------------------------------------


async def test_won_lead_closes_project_as_won(db, workspace, user, funnel):
    lead = await _on(db, workspace, user, funnel["pilot"])
    out = await _create(db, user, lead)
    await _move(db, user, lead, funnel["won"])

    project = await _project(db, out["id"])
    assert (project.status, project.lost_reason) == ("won", None)
    assert project.finished_at is not None
    assert await _events(db, lead.id) == [("created", user.id), ("won", user.id)]


async def test_lost_lead_copies_reason(db, workspace, user, funnel):
    lead = await _on(db, workspace, user, funnel["pilot"])
    out = await _create(db, user, lead)
    await _move(db, user, lead, funnel["lost"], lost_reason="Нет бюджета")

    project = await _project(db, out["id"])
    assert (project.status, project.lost_reason) == ("lost", "Нет бюджета")
    assert await _events(db, lead.id) == [("created", user.id), ("lost", user.id)]


@pytest.mark.parametrize("stale", [None, "Старая причина"])
async def test_engine_lost_without_reason(db, workspace, user, funnel, stale):
    """Автоматизация и импорт закрывают лид без причины. Оставшаяся от
    прошлого отказа не подходит."""
    lead = await _on(db, workspace, user, funnel["pilot"], lost_reason=stale)
    out = await _create(db, user, lead)
    await move_stage(db, lead, funnel["lost"], None)

    project = await _project(db, out["id"])
    assert (project.status, project.lost_reason) == ("lost", NO_REASON)
    assert lead.lost_reason is None
    assert await _events(db, lead.id) == [("created", user.id), ("lost", None)]


async def test_move_between_lost_stages_keeps_leads_reason(db, workspace, user, pipeline, funnel):
    second = await _stage(db, pipeline[0], "Архив отказов", 10, is_lost=True)
    lead = await _on(db, workspace, user, funnel["pilot"])
    await _move(db, user, lead, funnel["lost"], lost_reason="Нет бюджета")
    await move_stage(db, lead, second, None)
    assert lead.lost_reason == "Нет бюджета"


async def test_move_between_open_stages_keeps_project(db, workspace, user, funnel):
    lead = await _on(db, workspace, user, funnel["new"])
    out = await _create(db, user, lead)
    await _move(db, user, lead, funnel["pilot"])
    assert (await _project(db, out["id"])).status == "preparation"
    assert await _events(db, lead.id) == [("created", user.id)]


async def test_project_resumed_meanwhile_is_closed_too(db, workspace, user, funnel):
    """В сессии проект ещё завершён, а сосед уже вернул его в работу."""
    lead = await _on(db, workspace, user, funnel["pilot"])
    out = await _create(db, user, lead)
    await _set(db, out["id"], status="lost", finished_at=NOW, lost_reason="Ошиблись")
    stale = await db.get(Project, uuid.UUID(out["id"]))
    await db.refresh(stale)
    await db.commit()
    async with _test_session_factory() as rival:
        await rival.execute(update(Project).where(Project.id == stale.id).values(
            status="preparation", finished_at=None, lost_reason=None))
        await rival.commit()
    assert stale.status == "lost"

    await move_stage(db, lead, funnel["won"], user.id)
    await db.flush()
    assert (await _project(db, out["id"])).status == "won"


@pytest.mark.parametrize("flag, status, reason", [
    ("is_won", "won", None), ("is_lost", "lost", NO_REASON),
])
async def test_stage_turned_into_closed_closes_projects(
    db, workspace, user, pipeline, funnel, flag, status, reason
):
    """Этап с лидами сделали закрывающим в настройках воронки."""
    head = await _user(db, workspace, role="head", name="Кирилл")
    pipe = pipeline[0]
    lead = await _on(db, workspace, user, funnel["pilot"], lost_reason="Старая причина")
    other = await _on(db, workspace, user, funnel["new"])
    out, untouched = await _create(db, user, lead), await _create(db, user, other)
    db.expire(pipe, ["stages"])
    rows = [{"id": s.id, "name": s.name, "position": s.position} for s in await db.scalars(
        select(Stage).where(Stage.pipeline_id == pipe.id))]
    for row in rows:
        if row["id"] == funnel["pilot"].id:
            row[flag] = True

    for row in rows:
        row["id"] = str(row["id"])
    code, body = await call(db, head, "PATCH", f"/pipelines/{pipe.id}", {"stages": rows})
    assert code == 200, body

    project = await _project(db, out["id"])
    assert (project.status, project.lost_reason) == (status, reason)
    assert await _events(db, lead.id) == [("created", user.id), (status, head.id)]
    assert (await _project(db, untouched["id"])).status == "preparation"


# --- передача ---------------------------------------------------------------


async def _fresh_tasks(db, lead, assignee):
    rows = await db.scalars(select(Activity).where(
        Activity.lead_id == lead.id, Activity.type == "task",
        Activity.assignee_user_id == assignee.id))
    return [t for t in rows if t.payload_json.get("source") == FRESH_TASK_SOURCE]


async def _transfer(db, workspace, user, lead):
    other = await _user(db, workspace, name="Кирилл")
    moved = await lead_services.transfer_lead(
        db, workspace.id, user.id, "manager", lead.id, other.id, None)
    return moved, other


async def test_transfer_keeps_stage_with_open_project(db, workspace, user, funnel):
    lead = await _on(db, workspace, user, funnel["pilot"])
    out = await _create(db, user, lead)
    overdue = Activity(lead_id=lead.id, type="task", body="Позвонить", payload_json={},
                       assignee_user_id=user.id, task_due_at=NOW - timedelta(days=3))
    db.add(overdue)
    await db.flush()

    moved, other = await _transfer(db, workspace, user, lead)

    assert moved.stage_id == funnel["pilot"].id
    assert len(await _fresh_tasks(db, lead, other)) == 1
    await db.refresh(overdue)
    assert overdue.archived_at is not None
    assert (await _project(db, out["id"])).status == "preparation"


async def test_pool_reissue_keeps_stage_with_open_project(db, workspace, user, funnel):
    lead = await _on(db, workspace, user, funnel["pilot"])
    await _create(db, user, lead)
    db.add(Activity(lead_id=lead.id, user_id=user.id, type="phone", payload_json={}))
    lead.assigned_to, lead.assignment_status = None, "pool"
    await db.flush()

    other = await _user(db, workspace, name="Кирилл")
    claimed = await lead_services.claim_lead(db, workspace.id, other.id, lead.id)

    assert claimed.stage_id == funnel["pilot"].id
    assert len(await _fresh_tasks(db, lead, other)) == 1


@pytest.mark.parametrize("finished", [False, True])
async def test_transfer_without_project_still_resets(db, workspace, user, funnel, finished):
    lead = await _on(db, workspace, user, funnel["pilot"])
    if finished:
        out = await _create(db, user, lead)
        await _set(db, out["id"], status="lost", finished_at=NOW)
    moved, _ = await _transfer(db, workspace, user, lead)
    assert moved.stage_id == funnel["new"].id


# --- объединение ------------------------------------------------------------


async def _merge(db, actor, master, *dups):
    return await call(db, actor, "POST", f"/leads/{master.id}/merge",
                      {"duplicate_ids": [str(d.id) for d in dups]})


async def _lead_of(db, out):
    return (await _project(db, out["id"])).lead_id


async def test_merge_moves_project_to_master(db, workspace, user, funnel):
    """Завершённые проекты не мешают и переезжают вместе с живым, а проект
    постороннего лида в счёт не идёт."""
    master = await _on(db, workspace, user, funnel["new"])
    dup = await _on(db, workspace, user, funnel["pilot"])
    outsider = await _on(db, workspace, user, funnel["pilot"])
    own = await _create(db, user, master)
    await _set(db, own["id"], status="won", finished_at=NOW)
    old = await _create(db, user, dup)
    await _set(db, old["id"], status="lost", finished_at=NOW)
    live = await _create(db, user, dup)
    foreign = await _create(db, user, outsider)

    status, body = await _merge(db, user, master, dup)
    assert status == 200, body
    assert {await _lead_of(db, p) for p in (own, old, live)} == {master.id}
    assert await _lead_of(db, foreign) == outsider.id
    assert (await _project(db, live["id"])).status == "preparation"


@pytest.mark.parametrize("holders", ["master_and_dup", "two_dups"])
async def test_merge_two_open_projects_refused(db, workspace, user, funnel, holders):
    master = await _on(db, workspace, user, funnel["new"])
    first = await _on(db, workspace, user, funnel["pilot"], city="Казань", tags_json=["сеть"])
    second = await _on(db, workspace, user, funnel["pilot"])
    a = await _create(db, user, master if holders == "master_and_dup" else second)
    b = await _create(db, user, first)
    before = await _lead_of(db, a), await _lead_of(db, b)

    assert await _merge(db, user, master, first, second) == (400, {"detail": TWO_OPEN})

    await db.flush()
    rows = (await db.execute(
        select(Lead.id, Lead.city, Lead.tags_json, Lead.archived_at, Lead.merged_into_id)
        .where(Lead.id.in_([master.id, first.id, second.id])))).all()
    assert {r.id: (r.city, r.tags_json) for r in rows} == {
        master.id: (None, []), first.id: ("Казань", ["сеть"]), second.id: (None, [])}
    assert all(r.archived_at is None and r.merged_into_id is None for r in rows)
    assert (await _lead_of(db, a), await _lead_of(db, b)) == before


@pytest.mark.parametrize("end", ["won", "lost"])
async def test_merge_open_project_into_closed_master_refused(db, workspace, user, funnel, end):
    master = await _on(db, workspace, user, funnel[end])
    dup = await _on(db, workspace, user, funnel["pilot"], city="Казань")
    out = await _create(db, user, dup)

    assert await _merge(db, user, master, dup) == (400, {"detail": CLOSED_MASTER})
    await db.flush()
    row = (await db.execute(select(Lead.city).where(Lead.id == master.id))).one()
    assert row.city is None
    assert await db.scalar(select(Lead.archived_at).where(Lead.id == dup.id)) is None
    assert await _lead_of(db, out) == dup.id

    # завершённый проект закрытому лиду не противоречит
    await _set(db, out["id"], status="lost", finished_at=NOW)
    assert (await _merge(db, user, master, dup))[0] == 200
    assert await _lead_of(db, out) == master.id


# --- «застряло», «устаревает», «нет следующего шага» ------------------------


async def _signals(db, workspace, user, lead):
    """Все сигналы простоя по единственному лиду менеджера."""
    wid = workspace.id
    await recompute_workspace_rotting(db, wid)
    [load] = [m for m in await company.manager_load(db, workspace_id=wid)
              if m["user_id"] == user.id]
    port = (await company.portfolio_per_user(db, workspace_id=wid, user_ids=[user.id]))[user.id]
    listed = [s["lead_id"] for s in await company.stuck_leads(db, workspace_id=wid)]
    return {
        "count": await company.stuck_count(db, workspace_id=wid),
        "listed": listed == [lead.id],
        "load": load["stuck"],
        "portfolio": port["stuck"],
        "oldest": port["oldest_stuck_days"],
        "no_step": port["no_next_step"],
        "rotting": await db.scalar(select(Lead.is_rotting_stage).where(Lead.id == lead.id)),
    }


async def _totals(db, workspace, user):
    wid = workspace.id
    [load] = await company.manager_load(db, workspace_id=wid)
    port = (await company.portfolio_per_user(db, workspace_id=wid, user_ids=[user.id]))[user.id]
    return {
        "in_work": (load["in_work"], port["in_work"]),
        "budget": await company_budget(db, workspace_id=wid),
        "forecast": await forecast_summary(db, wid),
    }


async def _old_lead(db, workspace, user, stage, days=30):
    """Лид, к которому `days` дней никто не притрагивался."""
    since = NOW - timedelta(days=days)
    lead = await _on(db, workspace, user, stage, created_at=since, deal_amount=500000,
                     commercial_model="sale", expected_close_month=date(2027, 3, 1))
    db.add(LeadStageHistory(lead_id=lead.id, stage_id=stage.id, entered_at=since))
    await db.flush()
    return lead


IDLE = {"count": 1, "listed": True, "load": 1, "portfolio": 1, "oldest": 30, "no_step": 1,
        "rotting": True}
QUIET = {"count": 0, "listed": False, "load": 0, "portfolio": 0, "oldest": 0, "no_step": 0,
         "rotting": False}


async def test_open_project_not_stuck_not_rotting_not_without_step(db, workspace, user, funnel):
    lead = await _old_lead(db, workspace, user, funnel["pilot"])
    assert await _signals(db, workspace, user, lead) == IDLE
    before = await _totals(db, workspace, user)
    assert before["in_work"] == (1, 1)
    assert before["budget"]["total_amount"] == 500000
    assert before["forecast"]["pipeline_total"] == 500000

    out = await _create(db, user, lead)
    for status in ("preparation", "running"):
        await _set(db, out["id"], status=status)
        assert await _signals(db, workspace, user, lead) == QUIET
    # суммы и число сделок в работе от проекта не зависят
    assert await _totals(db, workspace, user) == before


async def test_first_stage_idle_skips_open_project(db, workspace, user, funnel):
    lead = await _old_lead(db, workspace, user, funnel["new"])
    assert await company.first_stage_idle_count(db, workspace_id=workspace.id) == 1
    await _create(db, user, lead)
    assert await company.first_stage_idle_count(db, workspace_id=workspace.id) == 0


async def test_finished_project_restarts_idle_clock(db, workspace, user, funnel):
    lead = await _old_lead(db, workspace, user, funnel["pilot"])
    out = await _create(db, user, lead)

    async def after(days):
        await _set(db, out["id"], status="lost", finished_at=NOW - timedelta(days=days))
        return await _signals(db, workspace, user, lead)

    # следующий шаг снова нужен сразу
    assert await after(1) == {**QUIET, "no_step": 1}
    # 7 дней тишины прошло, срок этапа (14) — ещё нет
    assert await after(8) == {**IDLE, "oldest": 8, "rotting": False}
    assert await after(15) == {**IDLE, "oldest": 15}
    # проект закончился раньше последнего события — считаем от события
    assert await after(40) == IDLE


async def test_latest_finished_project_counts(db, workspace, user, funnel):
    lead = await _old_lead(db, workspace, user, funnel["pilot"])
    for days in (1, 20):
        out = await _create(db, user, lead)
        await _set(db, out["id"], status="lost", finished_at=NOW - timedelta(days=days))
    assert await _signals(db, workspace, user, lead) == {**QUIET, "no_step": 1}


async def _rotting(db, lead):
    return await db.scalar(select(Lead.is_rotting_stage).where(Lead.id == lead.id))


async def test_create_and_resume_clear_rotting_flag_at_once(db, workspace, user, funnel):
    """Не ждём часового пересчёта."""
    lead = await _old_lead(db, workspace, user, funnel["pilot"])
    await recompute_workspace_rotting(db, workspace.id)
    await db.refresh(lead)
    assert lead.is_rotting_stage is True

    out = await _create(db, user, lead)
    assert await _rotting(db, lead) is False

    await _set(db, out["id"], status="lost", finished_at=NOW)
    lead.is_rotting_stage = True
    await db.flush()
    code, body = await call(db, user, "POST", f"/projects/{out['id']}/resume")
    assert code == 200, body
    assert await _rotting(db, lead) is False


async def test_overdue_step_flag_ignores_project(db, workspace, user, funnel):
    """Просрочка назначенного шага — это про срок, её проект не гасит."""
    lead = await _old_lead(db, workspace, user, funnel["pilot"])
    lead.next_action_at = NOW - timedelta(days=1)
    await _create(db, user, lead)
    await recompute_workspace_rotting(db, workspace.id)
    flags = (await db.execute(text(
        "SELECT is_rotting_stage, is_rotting_next_step FROM leads WHERE id = :id"
    ), {"id": lead.id})).one()
    assert tuple(flags) == (False, True)
