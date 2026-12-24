"""Экран «Корзина»: кто что видит, поиск и кто может вернуть лид.

Правило одно на список и на восстановление: руководитель и админ — любой
удалённый лид, менеджер — только свой. Иначе на экране была бы кнопка,
которая отвечает отказом.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="Requires a running Postgres")

NOW = datetime.now(tz=timezone.utc)


async def _user(db, workspace_id, role="manager"):
    from app.auth.models import User

    u = User(
        workspace_id=workspace_id, email=f"{uuid.uuid4().hex[:8]}@example.com",
        name="Тест", role=role,
    )
    db.add(u)
    await db.flush()
    return u


async def _trashed(db, workspace_id, owner, name, *, days_ago=1, **kwargs):
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace_id, company_name=name, assignment_status="assigned",
        assigned_to=owner.id, deleted_at=NOW - timedelta(days=days_ago),
        deleted_by=owner.id, **kwargs,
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
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)
    finally:
        app.dependency_overrides.clear()


async def _names(db, actor, **params):
    r = await _call(db, actor, "GET", "/leads/trash", params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    return [i["company_name"] for i in body["items"]], body["total"]


@skip_no_pg
@pytest.mark.parametrize("role", ["manager", "head", "admin"])
async def test_everyone_can_restore_exactly_what_the_trash_shows(db, workspace, role):
    actor = await _user(db, workspace.id, role)
    colleague = await _user(db, workspace.id)
    mine = await _trashed(db, workspace.id, actor, "Кофейня Ромашка", days_ago=1)
    theirs = await _trashed(db, workspace.id, colleague, "Сеть Василёк", days_ago=2)

    sees_all = role != "manager"
    names, total = await _names(db, actor)
    assert names == ["Кофейня Ромашка", "Сеть Василёк"][: 2 if sees_all else 1]
    assert total == len(names)

    assert (await _call(db, actor, "POST", f"/leads/{mine.id}/restore")).status_code == 200
    r = await _call(db, actor, "POST", f"/leads/{theirs.id}/restore")
    assert r.status_code == (200 if sees_all else 404)

    assert (await _names(db, actor))[1] == 0
    # Повторное «Восстановить» (другой успел раньше) — «не найден», а не сбой.
    assert (await _call(db, actor, "POST", f"/leads/{mine.id}/restore")).status_code == 404


@skip_no_pg
async def test_participant_neither_sees_nor_restores(db, workspace):
    from app.leads.models import LeadParticipant

    owner = await _user(db, workspace.id)
    guest = await _user(db, workspace.id)
    lead = await _trashed(db, workspace.id, owner, "Кофейня Ромашка")
    db.add(LeadParticipant(
        lead_id=lead.id, user_id=guest.id, added_by=owner.id,
    ))
    await db.flush()

    assert await _names(db, guest) == ([], 0)
    assert (await _call(db, guest, "POST", f"/leads/{lead.id}/restore")).status_code == 403


@skip_no_pg
async def test_search_narrows_rows_and_total_within_own_scope(db, workspace):
    manager = await _user(db, workspace.id)
    head = await _user(db, workspace.id, "head")
    colleague = await _user(db, workspace.id)
    await _trashed(db, workspace.id, manager, "Кофейня Ромашка", inn="7700000001")
    await _trashed(db, workspace.id, manager, "Скидка 100%", days_ago=2)
    await _trashed(db, workspace.id, colleague, "Ромашка-Юг", days_ago=3)

    assert await _names(db, manager, q="ромашка") == (["Кофейня Ромашка"], 1)
    assert await _names(db, head, q=" ромашка ") == (["Кофейня Ромашка", "Ромашка-Юг"], 2)
    assert await _names(db, head, q="7700000001") == (["Кофейня Ромашка"], 1)
    assert await _names(db, head, q="0%") == (["Скидка 100%"], 1)
    assert await _names(db, head, q="   ") == (
        ["Кофейня Ромашка", "Скидка 100%", "Ромашка-Юг"], 3,
    )


@skip_no_pg
async def test_pages_do_not_repeat_or_lose_leads_deleted_at_once(db, workspace):
    head = await _user(db, workspace.id, "head")
    expected = {f"Клиент {n}" for n in range(5)}
    for name in expected:
        await _trashed(db, workspace.id, head, name)

    seen: list[str] = []
    for page in (1, 2, 3):
        names, total = await _names(db, head, page=page, page_size=2)
        assert total == 5
        seen += names
    assert len(seen) == 5 and set(seen) == expected
