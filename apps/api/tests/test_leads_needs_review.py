"""План 030, BUG-14: «Подтвердить» в базе лидов.

Кнопка шлёт `PATCH /leads/{id}` с `{"needs_review": false}`. В `LeadUpdate`
поля не было, pydantic его отбрасывал, и ответ приходил 200 с прежним
`needs_review: true` — лид оставался «на проверке» навсегда.
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from app.leads.schemas import LeadUpdate
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


def test_lead_update_keeps_needs_review():
    assert LeadUpdate.model_validate({"needs_review": False}).model_dump(
        exclude_unset=True
    ) == {"needs_review": False}


def test_lead_update_without_the_field_does_not_touch_it():
    assert "needs_review" not in LeadUpdate.model_validate({"city": "Казань"}).model_dump(
        exclude_unset=True
    )


def test_lead_update_rejects_null_needs_review():
    """Колонка NOT NULL — null должен отсекаться на входе, а не падать в базе."""
    with pytest.raises(ValidationError):
        LeadUpdate.model_validate({"needs_review": None})


async def _user(db, workspace_id, role):
    from app.auth.models import User

    u = User(
        workspace_id=workspace_id,
        email=f"{role}-{uuid.uuid4().hex}@example.com",
        name=role.title(),
        role=role,
    )
    db.add(u)
    await db.flush()
    return u


async def _call(db, actor, method, path, body):
    from app.auth.dependencies import current_user
    from app.db import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[current_user] = lambda: actor
    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            return await c.request(method, path, json=body)
    finally:
        app.dependency_overrides.clear()


async def _auto_created_pool_lead(db, workspace_id):
    from app.leads import repositories as repo

    lead = await repo.create_lead(db, workspace_id, dict(company_name="Из письма"))
    lead.needs_review = True
    await db.flush()
    return lead


@skip_no_pg
@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["head", "admin"])
async def test_confirm_clears_needs_review(db, workspace, role):
    """Кнопку видят только руководитель и админ (`canReview` в /leads-pool)."""
    actor = await _user(db, workspace.id, role)
    lead = await _auto_created_pool_lead(db, workspace.id)

    res = await _call(db, actor, "PATCH", f"/leads/{lead.id}", {"needs_review": False})

    assert res.status_code == 200, res.text
    assert res.json()["needs_review"] is False
    await db.refresh(lead)
    assert lead.needs_review is False


@skip_no_pg
@pytest.mark.asyncio
async def test_other_patches_leave_needs_review_alone(db, workspace):
    head = await _user(db, workspace.id, "head")
    lead = await _auto_created_pool_lead(db, workspace.id)

    res = await _call(db, head, "PATCH", f"/leads/{lead.id}", {"city": "Казань"})

    assert res.status_code == 200, res.text
    assert res.json()["needs_review"] is True


@skip_no_pg
@pytest.mark.asyncio
async def test_null_needs_review_is_a_validation_error(db, workspace):
    head = await _user(db, workspace.id, "head")
    lead = await _auto_created_pool_lead(db, workspace.id)

    res = await _call(db, head, "PATCH", f"/leads/{lead.id}", {"needs_review": None})

    assert res.status_code == 422, res.text
    await db.refresh(lead)
    assert lead.needs_review is True
