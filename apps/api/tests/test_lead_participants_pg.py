"""Участники лида: второй менеджер видит карточку рядом с ответственным.

Решение 30.11.2026: Дмитрий добавляет Антона в свой лид — оба видят карточку.
Антон пишет комментарии, звонит, ведёт свои задачи; этап, поля, передачу и
состав участников меняет только ответственный. «Передать» по умолчанию
оставляет прежнего ответственного участником. Needs PostgreSQL.
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")
pytestmark = [skip_no_pg, pytest.mark.asyncio]


async def _manager(db, workspace_id, name):
    from app.auth.models import User

    u = User(
        workspace_id=workspace_id,
        email=f"{uuid.uuid4().hex}@example.com",
        name=name,
        role="manager",
    )
    db.add(u)
    await db.flush()
    return u


async def _lead(db, workspace_id, owner):
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace_id,
        company_name=f"Кофейня {uuid.uuid4().hex[:4]}",
        assignment_status="assigned",
        assigned_to=owner.id,
    )
    db.add(lead)
    await db.flush()
    return lead


async def _call(db, actor, method, path, **kwargs):
    from app.auth.dependencies import current_user
    from app.db import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: actor
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            return await c.request(method, path, **kwargs)
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
async def team(db, workspace):
    dmitry = await _manager(db, workspace.id, "Дмитрий")
    anton = await _manager(db, workspace.id, "Антон")
    vlada = await _manager(db, workspace.id, "Влада")
    lead = await _lead(db, workspace.id, dmitry)
    return dmitry, anton, vlada, lead


async def test_added_participant_sees_the_lead_and_owner_keeps_it(db, team):
    from sqlalchemy import select

    from app.notifications.models import Notification

    dmitry, anton, _vlada, lead = team
    assert (await _call(db, anton, "GET", f"/leads/{lead.id}")).status_code == 404

    r = await _call(db, dmitry, "POST", f"/leads/{lead.id}/participants",
                    json={"user_id": str(anton.id)})
    assert r.status_code == 200, r.text
    assert [p["name"] for p in r.json()] == ["Антон"]

    assert (await _call(db, anton, "GET", f"/leads/{lead.id}")).status_code == 200
    for who in (dmitry, anton):
        listed = await _call(db, who, "GET", "/leads")
        assert str(lead.id) in [i["id"] for i in listed.json()["items"]]

    note = (await db.execute(
        select(Notification).where(Notification.user_id == anton.id)
    )).scalar_one()
    assert note.lead_id == lead.id

    feed = await _call(db, dmitry, "GET", f"/leads/{lead.id}/activities")
    assert "Добавлен участник: Антон" in [a.get("body") for a in feed.json()["items"]]


async def test_participant_writes_comments_but_not_the_deal(db, team):
    dmitry, anton, vlada, lead = team
    await _call(db, dmitry, "POST", f"/leads/{lead.id}/participants",
                json={"user_id": str(anton.id)})

    comment = await _call(db, anton, "POST", f"/leads/{lead.id}/activities",
                          json={"type": "comment", "body": "Созвонился, ждут КП"})
    assert comment.status_code == 201, comment.text

    denied = [
        ("PATCH", f"/leads/{lead.id}", {"city": "Казань"}),
        ("POST", f"/leads/{lead.id}/move-stage", {"stage_id": str(uuid.uuid4())}),
        ("POST", f"/leads/{lead.id}/transfer", {"to_user_id": str(anton.id)}),
        ("POST", f"/leads/{lead.id}/participants", {"user_id": str(vlada.id)}),
        ("POST", f"/leads/{lead.id}/activities", {"type": "stage_change", "body": "x"}),
    ]
    for method, path, body in denied:
        r = await _call(db, anton, method, path, json=body)
        assert r.status_code == 403, (method, path, r.status_code, r.text)

    # Не участник — лида для неё нет вовсе.
    assert (await _call(db, vlada, "GET", f"/leads/{lead.id}")).status_code == 404


async def test_owner_sets_task_for_participant_only(db, team):
    dmitry, anton, vlada, lead = team
    await _call(db, dmitry, "POST", f"/leads/{lead.id}/participants",
                json={"user_id": str(anton.id)})

    ok = await _call(db, dmitry, "POST", f"/leads/{lead.id}/activities",
                     json={"type": "task", "body": "Отправить КП", "assignee_user_id": str(anton.id)})
    assert ok.status_code == 201, ok.text

    mine = await _call(db, anton, "GET", "/me/tasks")
    assert "Отправить КП" in [t.get("body") or t.get("text") for t in mine.json()["items"]]

    outsider = await _call(db, dmitry, "POST", f"/leads/{lead.id}/activities",
                           json={"type": "task", "body": "x", "assignee_user_id": str(vlada.id)})
    assert outsider.status_code == 403


async def test_task_on_someone_elses_lead_is_not_found(db, team):
    _dmitry, _anton, vlada, lead = team
    r = await _call(db, vlada, "POST", "/tasks",
                    json={"text": "чужое", "lead_id": str(lead.id)})
    assert r.status_code == 404


async def test_participant_can_leave(db, team):
    dmitry, anton, _vlada, lead = team
    await _call(db, dmitry, "POST", f"/leads/{lead.id}/participants",
                json={"user_id": str(anton.id)})

    r = await _call(db, anton, "DELETE", f"/leads/{lead.id}/participants/{anton.id}")
    assert r.status_code == 200, r.text
    assert (await _call(db, anton, "GET", f"/leads/{lead.id}")).status_code == 404


async def test_transfer_keeps_previous_owner_as_participant(db, team):
    dmitry, anton, vlada, lead = team

    r = await _call(db, dmitry, "POST", f"/leads/{lead.id}/transfer",
                    json={"to_user_id": str(anton.id)})
    assert r.status_code == 200, r.text
    assert (await _call(db, dmitry, "GET", f"/leads/{lead.id}")).status_code == 200
    people = await _call(db, anton, "GET", f"/leads/{lead.id}/participants")
    assert [p["name"] for p in people.json()] == ["Дмитрий"]

    # Доска: переданный лид уходит из «Мои» и лежит в «Я участник» (15.12).
    async def board(who, participation):
        r = await _call(db, who, "GET", "/leads", params={"participation": participation})
        assert r.status_code == 200, r.text
        return str(lead.id) in [i["id"] for i in r.json()["items"]]

    assert not await board(dmitry, "owned")
    assert await board(dmitry, "participating")
    assert await board(anton, "owned")
    assert not await board(anton, "participating")
    assert not await board(vlada, "participating")

    # Без галочки — как раньше: лид уходит целиком.
    r = await _call(db, anton, "POST", f"/leads/{lead.id}/transfer",
                    json={"to_user_id": str(vlada.id), "keep_as_participant": False})
    assert r.status_code == 200, r.text
    assert (await _call(db, anton, "GET", f"/leads/{lead.id}")).status_code == 404


async def test_participant_tags_colleagues_in_a_comment(db, team):
    """Антон пишет комментарий и отмечает @Дмитрий и @Влада. Обоим приходит
    уведомление; ссылка на лид — только тому, кто лид видит."""
    from sqlalchemy import select

    from app.notifications.models import Notification

    dmitry, anton, vlada, lead = team
    await _call(db, dmitry, "POST", f"/leads/{lead.id}/participants",
                json={"user_id": str(anton.id)})

    r = await _call(db, anton, "POST", f"/leads/{lead.id}/activities",
                    json={"type": "comment", "body": "@Дмитрий @Влада клиент просит КП до пятницы"})
    assert r.status_code == 201, r.text

    notes = {
        n.user_id: n
        for n in (await db.execute(
            select(Notification).where(Notification.kind == "mention")
        )).scalars()
    }
    assert notes[dmitry.id].lead_id == lead.id
    assert vlada.id in notes and notes[vlada.id].lead_id is None
