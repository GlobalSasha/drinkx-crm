"""Передача лида от менеджера менеджеру (решение владельца 21.12.2026).

Повод: Дмитрий получил лид на «Коммерческом предложении» с чужой задачей,
просроченной на 42 дня, и не понимал, что с ним делать. Закреплено:
- лид возвращается на начало воронки, кроме «Не отвечает» и закрытых;
- просроченные задачи прежнего владельца уходят в архив, будущие — к новому;
- новому владельцу — одна задача «Освежить контакт» без дублей;
- в ленте остаётся строка «Лид передан: … → …»;
- лид из базы, по которому уже работали, получает то же правило.
Needs PostgreSQL.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")

STAGES = ["Не отвечает_пауза", "Первый контакт", "Квалификация", "Коммерческое предложение"]


async def _setup(db, workspace):
    from app.auth.models import User
    from app.pipelines.models import Pipeline, Stage

    p = Pipeline(workspace_id=workspace.id, name="B2B", type="sales", position=0)
    db.add(p)
    await db.flush()
    stages = {n: Stage(pipeline_id=p.id, name=n, position=i) for i, n in enumerate(STAGES)}
    stages["Выиграно"] = Stage(pipeline_id=p.id, name="Выиграно", position=9, is_won=True)
    db.add_all(stages.values())
    workspace.default_pipeline_id = p.id
    users = {}
    for name, role in (("Кирилл", "head"), ("Пётр", "manager"), ("Дмитрий", "manager")):
        users[name] = User(
            workspace_id=workspace.id, email=f"{uuid.uuid4().hex}@t.ru", name=name, role=role
        )
    db.add_all(users.values())
    await db.flush()
    return p, stages, users


async def _lead(db, workspace, p, stage, owner):
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace.id, company_name=f"Лид {uuid.uuid4().hex[:4]}",
        assignment_status="assigned" if owner else "pool",
        assigned_to=owner.id if owner else None,
        pipeline_id=p.id, stage_id=stage.id,
    )
    db.add(lead)
    await db.flush()
    return lead


def _task(lead, *, assignee, due, text="Позвонить клиенту"):
    from app.activity.models import Activity

    return Activity(
        lead_id=lead.id, user_id=None, type="task", body=text,
        assignee_user_id=assignee.id if assignee else None,
        payload_json={"title": text}, task_due_at=due,
    )


async def _tasks(db, lead):
    from app.activity.models import Activity

    rows = await db.execute(
        select(Activity).where(Activity.lead_id == lead.id, Activity.type == "task")
    )
    return list(rows.scalars().all())


@skip_no_pg
@pytest.mark.asyncio
async def test_transfer_resets_stage_and_hands_over_tasks(db, workspace):
    from app.leads import services
    from app.leads.handover import FRESH_TASK_SOURCE

    p, stages, u = await _setup(db, workspace)
    lead = await _lead(db, workspace, p, stages["Коммерческое предложение"], u["Кирилл"])
    now = datetime.now(timezone.utc)
    overdue = _task(lead, assignee=u["Кирилл"], due=now - timedelta(days=42))
    future = _task(lead, assignee=None, due=now + timedelta(days=3), text="Отправить КП")
    db.add_all([overdue, future])
    await db.flush()

    moved = await services.transfer_lead(
        db, workspace.id, u["Кирилл"].id, "head", lead.id, u["Дмитрий"].id, "Бери"
    )

    assert moved.stage_id == stages["Первый контакт"].id
    await db.refresh(overdue)
    await db.refresh(future)
    assert overdue.archived_at is not None and not overdue.task_done
    assert future.assignee_user_id == u["Дмитрий"].id
    fresh = [t for t in await _tasks(db, lead) if t.payload_json.get("source") == FRESH_TASK_SOURCE]
    assert len(fresh) == 1
    assert fresh[0].assignee_user_id == u["Дмитрий"].id and fresh[0].user_id is None
    assert fresh[0].task_due_at > now

    from app.activity.models import Activity

    log = (
        await db.execute(
            select(Activity).where(Activity.lead_id == lead.id, Activity.type == "lead_assigned")
        )
    ).scalar_one()
    assert log.payload_json == {"source": "transfer", "from_name": "Кирилл", "to_name": "Дмитрий"}
    assert log.body == "Бери"


@skip_no_pg
@pytest.mark.asyncio
async def test_parking_and_won_stages_stay(db, workspace):
    from app.leads import services

    p, stages, u = await _setup(db, workspace)
    parked = await _lead(db, workspace, p, stages["Не отвечает_пауза"], u["Кирилл"])
    won = await _lead(db, workspace, p, stages["Выиграно"], u["Кирилл"])
    for lead in (parked, won):
        moved = await services.transfer_lead(
            db, workspace.id, u["Кирилл"].id, "head", lead.id, u["Дмитрий"].id, None
        )
        assert moved.stage_id == lead.stage_id
    assert await _tasks(db, won) == []
    assert len(await _tasks(db, parked)) == 1


@skip_no_pg
@pytest.mark.asyncio
async def test_ping_pong_keeps_one_refresh_task(db, workspace):
    from app.leads import services
    from app.leads.handover import FRESH_TASK_SOURCE

    p, stages, u = await _setup(db, workspace)
    lead = await _lead(db, workspace, p, stages["Квалификация"], u["Пётр"])
    for to in ("Дмитрий", "Пётр", "Дмитрий"):
        await services.transfer_lead(
            db, workspace.id, u["Кирилл"].id, "head", lead.id, u[to].id, None
        )
    open_fresh = [
        t for t in await _tasks(db, lead)
        if t.payload_json.get("source") == FRESH_TASK_SOURCE and t.archived_at is None
    ]
    assert len(open_fresh) == 1
    assert open_fresh[0].assignee_user_id == u["Дмитрий"].id


@skip_no_pg
@pytest.mark.asyncio
async def test_participant_tasks_stay_with_participant(db, workspace):
    from app.leads import services

    p, stages, u = await _setup(db, workspace)
    lead = await _lead(db, workspace, p, stages["Квалификация"], u["Пётр"])
    theirs = _task(lead, assignee=u["Кирилл"], due=datetime.now(timezone.utc) + timedelta(days=1))
    db.add(theirs)
    await db.flush()

    await services.transfer_lead(
        db, workspace.id, u["Кирилл"].id, "head", lead.id, u["Дмитрий"].id, None
    )
    await db.refresh(theirs)
    assert theirs.assignee_user_id == u["Кирилл"].id and theirs.archived_at is None


@skip_no_pg
@pytest.mark.asyncio
async def test_pool_claim_of_worked_lead_gets_fresh_start(db, workspace):
    """Лид уволенного менеджера: вернулся в базу, его взяли снова."""
    from app.activity.models import Activity
    from app.leads import services
    from app.leads.handover import FRESH_TASK_SOURCE

    p, stages, u = await _setup(db, workspace)
    worked = await _lead(db, workspace, p, stages["Квалификация"], None)
    clean = await _lead(db, workspace, p, stages["Квалификация"], None)
    db.add(Activity(lead_id=worked.id, user_id=None, type="phone", body="Звонил"))
    db.add(Activity(
        lead_id=clean.id, user_id=None, type="comment", body="Заявка",
        payload_json={"source": "webform"},
    ))
    await db.flush()

    await services.claim_lead(db, workspace.id, u["Дмитрий"].id, worked.id)
    await services.claim_lead(db, workspace.id, u["Дмитрий"].id, clean.id)

    assert worked.stage_id == stages["Первый контакт"].id
    assert clean.stage_id == stages["Квалификация"].id
    assert [t.payload_json.get("source") for t in await _tasks(db, worked)] == [FRESH_TASK_SOURCE]
    assert await _tasks(db, clean) == []


def test_next_working_day_skips_weekend_and_new_year():
    from app.leads.handover import WORK_TZ, next_working_day_due

    friday = datetime(2026, 12, 25, 15, 0, tzinfo=WORK_TZ)
    assert next_working_day_due(friday).astimezone(WORK_TZ) == datetime(
        2026, 12, 28, 11, 0, tzinfo=WORK_TZ
    )
    dec30 = datetime(2026, 12, 30, 18, 0, tzinfo=WORK_TZ)
    assert next_working_day_due(dec30).astimezone(WORK_TZ).date().isoformat() == "2027-01-11"
