"""Отключение сотрудника вместо удаления (решение владельца 21.12.2026).

Повод: после удаления Петра его звонки, задачи и смены этапов в ленте
подписывались «Менеджер» — удаление стирало автора. Закреплено:
- строка остаётся, имя автора в истории сохраняется;
- лиды в работе уходят в базу, открытые задачи по лидам — без исполнителя,
  из участников лидов он выходит;
- войти нельзя, передать лид / поручить задачу отключённому нельзя,
  уведомления ему не создаются, в панели команды его нет;
- доступ можно вернуть.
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


async def _people(db, workspace):
    from app.auth.models import User

    people = {}
    for name, role in (("Админ", "admin"), ("Пётр", "manager"), ("Дмитрий", "manager")):
        people[name] = User(
            workspace_id=workspace.id, email=f"{uuid.uuid4().hex}@t.ru", name=name, role=role,
            supabase_user_id=uuid.uuid4().hex,
        )
    db.add_all(people.values())
    await db.flush()
    return people


@skip_no_pg
@pytest.mark.asyncio
async def test_deactivation_keeps_history_and_releases_work(db, workspace):
    from app.activity.models import Activity
    from app.leads.models import Lead, LeadParticipant
    from app.users import services as svc

    p = await _people(db, workspace)
    own = Lead(workspace_id=workspace.id, company_name="Свой", assignment_status="assigned",
               assigned_to=p["Пётр"].id)
    other = Lead(workspace_id=workspace.id, company_name="Чужой", assignment_status="assigned",
                 assigned_to=p["Дмитрий"].id)
    db.add_all([own, other])
    await db.flush()
    call = Activity(lead_id=own.id, user_id=p["Пётр"].id, type="phone", body="Звонил")
    task = Activity(lead_id=other.id, user_id=p["Пётр"].id, assignee_user_id=p["Пётр"].id,
                    type="task", body="Помочь Диме",
                    task_due_at=datetime.now(timezone.utc) + timedelta(days=1))
    db.add_all([call, task, LeadParticipant(lead_id=other.id, user_id=p["Пётр"].id)])
    await db.flush()

    result = await svc.delete_user(
        db, target_user_id=p["Пётр"].id, actor_user_id=p["Админ"].id, workspace_id=workspace.id
    )

    assert result.freed_leads == 1 and result.freed_tasks == 1
    await db.refresh(p["Пётр"])
    assert p["Пётр"].deactivated_at is not None
    await db.refresh(call)
    assert call.user_id == p["Пётр"].id  # автор в истории остался
    await db.refresh(task)
    assert task.assignee_user_id is None  # задачу делает владелец лида
    await db.refresh(own)
    assert own.assignment_status == "pool"
    left = (await db.execute(
        select(LeadParticipant).where(LeadParticipant.user_id == p["Пётр"].id)
    )).scalars().all()
    assert left == []


@skip_no_pg
@pytest.mark.asyncio
async def test_deactivated_user_is_locked_out_and_hidden(db, workspace):
    from app.auth.jwt import TokenClaims
    from app.auth.services import UserDeactivated, upsert_user_from_token
    from app.company.repositories import manager_roster
    from app.leads import services as leads_svc
    from app.leads.models import Lead
    from app.notifications.services import notify
    from app.users import services as svc

    p = await _people(db, workspace)
    petr = p["Пётр"]
    await svc.delete_user(
        db, target_user_id=petr.id, actor_user_id=p["Админ"].id, workspace_id=workspace.id
    )

    claims = TokenClaims(sub=petr.supabase_user_id, email=petr.email, name=petr.name)
    with pytest.raises(UserDeactivated):
        await upsert_user_from_token(db, claims)

    roster = await manager_roster(db, workspace_id=workspace.id)
    assert petr.id not in {r["user_id"] for r in roster}

    lead = Lead(workspace_id=workspace.id, company_name="Лид", assignment_status="assigned",
                assigned_to=p["Дмитрий"].id)
    db.add(lead)
    await db.flush()
    with pytest.raises(leads_svc.TransferTargetInvalid):
        await leads_svc.transfer_lead(
            db, workspace.id, p["Админ"].id, "admin", lead.id, petr.id, None
        )

    assert await notify(
        db, workspace_id=workspace.id, user_id=petr.id, kind="lead_transferred", title="x"
    ) is None

    await svc.reactivate_user(db, target_user_id=petr.id, workspace_id=workspace.id)
    assert (await upsert_user_from_token(db, claims)).id == petr.id


@skip_no_pg
@pytest.mark.asyncio
async def test_last_active_admin_cannot_be_disabled(db, workspace):
    from app.users import services as svc

    p = await _people(db, workspace)
    with pytest.raises(svc.CannotDeleteSelf):
        await svc.delete_user(
            db, target_user_id=p["Админ"].id, actor_user_id=p["Админ"].id,
            workspace_id=workspace.id,
        )
    with pytest.raises(svc.LastAdminRefusal):
        await svc.delete_user(
            db, target_user_id=p["Админ"].id, actor_user_id=p["Пётр"].id,
            workspace_id=workspace.id,
        )
