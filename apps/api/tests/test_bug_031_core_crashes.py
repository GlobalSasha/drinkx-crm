"""Трек T3 (план 031): падения бэкенда и обходы правил.

BUG-18 — нумерация КП после удаления черновика.
BUG-20 — границы суммы и количества в сделке.
BUG-21 — длинные поля заявки с сайта и длина slug формы.
BUG-22 — этап/воронка/статус через PATCH лида, перенос между воронками.
BUG-23 — границы чисел в КП и чужие контакт/товар.
BUG-24 — лента: мусор в `received_at` и плохой курсор.

BUG-19 сюда не входит: его чинит отдельный PR #257.
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


# ---------------------------------------------------------------------------
# Заготовки
# ---------------------------------------------------------------------------

async def _workspace(db, name="Чужое пространство"):
    from app.auth.models import Workspace

    ws = Workspace(name=name, plan="pro", sprint_capacity_per_week=20)
    db.add(ws)
    await db.flush()
    return ws


async def _stage(db, pipeline_id, *, position, is_won=False, is_lost=False):
    from app.pipelines.models import Stage

    s = Stage(
        pipeline_id=pipeline_id,
        name=f"Этап {position} {uuid.uuid4().hex[:4]}",
        position=position,
        is_won=is_won,
        is_lost=is_lost,
    )
    db.add(s)
    await db.flush()
    return s


async def _pipeline(db, workspace_id):
    from app.pipelines.models import Pipeline

    p = Pipeline(
        workspace_id=workspace_id,
        name=f"Воронка {uuid.uuid4().hex[:6]}",
        type="sales",
        position=0,
    )
    db.add(p)
    await db.flush()
    return p


async def _lead(db, workspace_id, owner, **kwargs):
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace_id,
        company_name=f"Ко {uuid.uuid4().hex[:6]}",
        assignment_status="assigned",
        assigned_to=owner.id,
        tags_json=[],
        **kwargs,
    )
    db.add(lead)
    await db.flush()
    return lead


async def _contact(db, lead):
    from app.contacts.models import Contact

    c = Contact(workspace_id=lead.workspace_id, lead_id=lead.id, name="Иван")
    db.add(c)
    await db.flush()
    return c


async def _call(db, actor, method: str, path: str, **kwargs):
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


_LINE = {"product_name": "Кофейная станция", "quantity": 1, "unit_price": 100}


# ---------------------------------------------------------------------------
# BUG-18 — номер КП
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_quote_number_survives_deleting_an_earlier_draft(db, workspace, admin_user):
    lead = await _lead(db, workspace.id, admin_user)
    url = f"/api/leads/{lead.id}/quotes"

    first = await _call(db, admin_user, "POST", url, json={"lines": [_LINE]})
    second = await _call(db, admin_user, "POST", url, json={"lines": [_LINE]})
    assert first.status_code == 201, first.text
    assert [first.json()["number"], second.json()["number"]] == ["КП-0001", "КП-0002"]

    deleted = await _call(db, admin_user, "DELETE", f"/api/quotes/{first.json()['id']}")
    assert deleted.status_code == 200, deleted.text

    # Было: COUNT(*) + 1 == 2 → номер занят → 500 на каждое следующее КП.
    third = await _call(db, admin_user, "POST", url, json={"lines": [_LINE]})
    assert third.status_code == 201, third.text
    assert third.json()["number"] == "КП-0003"


# ---------------------------------------------------------------------------
# BUG-23 — числа и ссылки в КП
# ---------------------------------------------------------------------------

@skip_no_pg
@pytest.mark.parametrize(
    "body",
    [
        '{"lines": [{"product_name": "x", "unit_price": -1}]}',
        '{"lines": [{"product_name": "x", "quantity": -3}]}',
        '{"lines": [{"product_name": "x", "line_discount_pct": 150}]}',
        '{"vat_rate": 101, "lines": []}',
        '{"discount": -5, "lines": []}',
    ],
)
async def test_quote_rejects_out_of_range_numbers(db, workspace, admin_user, body):
    lead = await _lead(db, workspace.id, admin_user)
    r = await _call(
        db, admin_user, "POST", f"/api/leads/{lead.id}/quotes",
        content=body, headers={"content-type": "application/json"},
    )
    assert r.status_code == 422, r.text


@pytest.mark.parametrize("field", ["quantity", "unit_price", "line_discount_pct"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_quote_line_rejects_nan_and_infinity(field, value):
    """На уровне схемы: NaN/Infinity в КП не проходят и в базу не попадают.

    Через HTTP это не проверяем: стандартный ответ FastAPI на ошибку
    проверки сам не умеет сериализовать NaN и отдаёт 500 вместо 422 —
    так на любом маршруте приложения, к КП это не относится.
    """
    from pydantic import ValidationError

    from app.quote.schemas import QuoteCreate, QuoteLineIn, QuoteUpdate

    with pytest.raises(ValidationError):
        QuoteLineIn(product_name="x", **{field: value})
    for model in (QuoteCreate, QuoteUpdate):
        with pytest.raises(ValidationError):
            model(vat_rate=value)
        with pytest.raises(ValidationError):
            model(discount=value)


@skip_no_pg
async def test_quote_rejects_foreign_contact_and_product(db, workspace, admin_user):
    from app.quote.models import Product

    lead = await _lead(db, workspace.id, admin_user)
    other_lead = await _lead(db, workspace.id, admin_user)
    own_contact = await _contact(db, lead)
    foreign_contact = await _contact(db, other_lead)

    other_ws = await _workspace(db)
    own_product = Product(workspace_id=workspace.id, name="Свой", category="other")
    foreign_product = Product(workspace_id=other_ws.id, name="Чужой", category="other")
    db.add_all([own_product, foreign_product])
    await db.flush()
    url = f"/api/leads/{lead.id}/quotes"

    r = await _call(db, admin_user, "POST", url, json={
        "recipient_contact_id": str(foreign_contact.id), "lines": [_LINE],
    })
    assert r.status_code == 400, r.text

    r = await _call(db, admin_user, "POST", url, json={
        "lines": [{**_LINE, "product_id_ref": str(foreign_product.id)}],
    })
    assert r.status_code == 400, r.text

    ok = await _call(db, admin_user, "POST", url, json={
        "recipient_contact_id": str(own_contact.id),
        "lines": [{**_LINE, "product_id_ref": str(own_product.id)}],
    })
    assert ok.status_code == 201, ok.text

    # Та же проверка на правке уже созданного КП.
    quote_url = f"/api/quotes/{ok.json()['id']}"
    r = await _call(db, admin_user, "PATCH", quote_url, json={
        "recipient_contact_id": str(foreign_contact.id),
    })
    assert r.status_code == 400, r.text
    r = await _call(db, admin_user, "PATCH", quote_url, json={
        "lines": [{**_LINE, "product_id_ref": str(foreign_product.id)}],
    })
    assert r.status_code == 400, r.text
    r = await _call(db, admin_user, "PATCH", quote_url, json={"discount": 10})
    assert r.status_code == 200, r.text


# ---------------------------------------------------------------------------
# BUG-20 — сумма и количество в сделке
# ---------------------------------------------------------------------------

@skip_no_pg
@pytest.mark.parametrize(
    "body",
    [
        {"deal_quantity": -1},
        {"deal_quantity": 200000},
        {"deal_amount": -5},
        {"deal_amount": "99999999999.99"},
    ],
)
async def test_deal_patch_rejects_out_of_range_and_card_still_opens(
    db, workspace, admin_user, body
):
    lead = await _lead(db, workspace.id, admin_user)
    await db.commit()

    r = await _call(db, admin_user, "PATCH", f"/leads/{lead.id}/deal", json=body)
    assert r.status_code == 422, r.text

    # Было: значение сохранялось, и карточка переставала открываться.
    card = await _call(db, admin_user, "GET", f"/leads/{lead.id}")
    assert card.status_code == 200, card.text
    assert card.json()["deal_items"] == []


def test_normalize_items_drops_out_of_range_quantity():
    from app.leads.deal_items import normalize_items

    items = normalize_items([
        {"equipment": "A", "quantity": -1},
        {"equipment": "B", "quantity": 200000},
        {"equipment": "C", "quantity": 100000},
        {"equipment": None, "quantity": -7},
    ])
    assert items == [
        {"equipment": "A", "quantity": None},
        {"equipment": "B", "quantity": None},
        {"equipment": "C", "quantity": 100000},
    ]


# ---------------------------------------------------------------------------
# BUG-22 — PATCH лида
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_lead_patch_cannot_move_stage_or_pipeline(db, workspace, admin_user):
    p = await _pipeline(db, workspace.id)
    first = await _stage(db, p.id, position=0)
    lost = await _stage(db, p.id, position=9, is_lost=True)
    other = await _pipeline(db, workspace.id)
    lead = await _lead(db, workspace.id, admin_user, pipeline_id=p.id, stage_id=first.id)

    r = await _call(db, admin_user, "PATCH", f"/leads/{lead.id}", json={
        "stage_id": str(lost.id), "pipeline_id": str(other.id), "city": "Казань",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["city"] == "Казань"
    # Этап и воронка остались прежними: отказ без причины так не оформить.
    assert body["stage_id"] == str(first.id)
    assert body["pipeline_id"] == str(p.id)
    assert body["lost_at"] is None


def test_lead_update_has_no_stage_or_pipeline_field():
    from app.leads.schemas import LeadUpdate

    assert "stage_id" not in LeadUpdate.model_fields
    assert "pipeline_id" not in LeadUpdate.model_fields


@skip_no_pg
@pytest.mark.parametrize("value", ["pool", "assigned"])
async def test_lead_patch_cannot_set_pool_or_assigned(db, workspace, admin_user, value):
    lead = await _lead(db, workspace.id, admin_user)
    r = await _call(
        db, admin_user, "PATCH", f"/leads/{lead.id}", json={"assignment_status": value}
    )
    assert r.status_code == 422, r.text


@skip_no_pg
async def test_lead_patch_deleted_clears_owner_and_review_flag(db, workspace, admin_user):
    lead = await _lead(db, workspace.id, admin_user, needs_review=True)
    r = await _call(
        db, admin_user, "PATCH", f"/leads/{lead.id}", json={"assignment_status": "deleted"}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["assignment_status"] == "deleted"
    assert body["assigned_to"] is None
    assert body["needs_review"] is False


@skip_no_pg
async def test_lead_refs_must_belong_to_the_workspace(db, workspace, admin_user):
    from app.companies.models import Company
    from app.lead_sources.models import LeadSource

    other_ws = await _workspace(db)
    foreign_source = LeadSource(workspace_id=other_ws.id, name="Чужой источник")
    foreign_company = Company(
        workspace_id=other_ws.id, name="Чужая компания", normalized_name="чужая компания"
    )
    own_source = LeadSource(workspace_id=workspace.id, name="Свой источник")
    db.add_all([foreign_source, foreign_company, own_source])
    foreign_pipeline = await _pipeline(db, other_ws.id)
    foreign_stage = await _stage(db, foreign_pipeline.id, position=0)
    own_pipeline = await _pipeline(db, workspace.id)
    own_stage = await _stage(db, own_pipeline.id, position=0)
    second_pipeline = await _pipeline(db, workspace.id)
    lead = await _lead(db, workspace.id, admin_user)

    r = await _call(db, admin_user, "PATCH", f"/leads/{lead.id}", json={
        "source_id": str(foreign_source.id),
    })
    assert r.status_code == 400, r.text
    r = await _call(db, admin_user, "PATCH", f"/leads/{lead.id}", json={
        "source_id": str(own_source.id),
    })
    assert r.status_code == 200, r.text

    for extra in (
        {"source_id": str(foreign_source.id)},
        {"company_id": str(foreign_company.id)},
        {"pipeline_id": str(foreign_pipeline.id), "stage_id": str(foreign_stage.id)},
        {"stage_id": str(foreign_stage.id)},
        # Этап свой, но из другой воронки.
        {"pipeline_id": str(second_pipeline.id), "stage_id": str(own_stage.id)},
    ):
        r = await _call(db, admin_user, "POST", "/leads", json={
            "company_name": "Новая", **extra,
        })
        assert r.status_code == 400, (extra, r.text)

    ok = await _call(db, admin_user, "POST", "/leads", json={
        "company_name": "Новая",
        "pipeline_id": str(own_pipeline.id),
        "stage_id": str(own_stage.id),
        "source_id": str(own_source.id),
    })
    assert ok.status_code == 201, ok.text


# ---------------------------------------------------------------------------
# BUG-22 — перенос между воронками
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_change_pipeline_rejects_same_pipeline_and_lost_stage(db, workspace, admin_user):
    p = await _pipeline(db, workspace.id)
    first = await _stage(db, p.id, position=0)
    later = await _stage(db, p.id, position=5)
    target = await _pipeline(db, workspace.id)
    await _stage(db, target.id, position=0)
    target_lost = await _stage(db, target.id, position=9, is_lost=True)
    lead = await _lead(db, workspace.id, admin_user, pipeline_id=p.id, stage_id=first.id)
    url = f"/leads/{lead.id}/pipeline"

    # Та же воронка, другой этап: раньше это был переход в обход гейтов.
    r = await _call(db, admin_user, "POST", url, json={
        "pipeline_id": str(p.id), "stage_id": str(later.id),
    })
    assert r.status_code == 400, r.text

    # Этап отказа другой воронки: закрытие сделки без причины.
    r = await _call(db, admin_user, "POST", url, json={
        "pipeline_id": str(target.id), "stage_id": str(target_lost.id),
    })
    assert r.status_code == 400, r.text

    await db.refresh(lead)
    assert (lead.pipeline_id, lead.stage_id, lead.lost_at) == (p.id, first.id, None)


@skip_no_pg
async def test_change_pipeline_picks_first_working_stage_by_order(db, workspace, admin_user):
    """В целевой воронке нет этапа с position == 0 — раньше перенос падал."""
    from app.leads import services

    p = await _pipeline(db, workspace.id)
    start = await _stage(db, p.id, position=0)
    target = await _pipeline(db, workspace.id)
    await _stage(db, target.id, position=1, is_lost=True)
    await _stage(db, target.id, position=7)
    expected = await _stage(db, target.id, position=3)
    lead = await _lead(db, workspace.id, admin_user, pipeline_id=p.id, stage_id=start.id)

    moved = await services.change_pipeline(
        db, workspace.id, admin_user.id, lead.id, target.id
    )
    assert (moved.pipeline_id, moved.stage_id) == (target.id, expected.id)


@skip_no_pg
async def test_change_pipeline_route_collects_and_flushes_emails(
    db, workspace, admin_user, monkeypatch
):
    """Письма автоматизаций копятся в сборщике и уходят после commit.
    Раньше сборщика на этом маршруте не было, и письма пропадали."""
    from app.automation_builder import dispatch
    from app.leads import services

    lead = await _lead(db, workspace.id, admin_user)
    target = await _pipeline(db, workspace.id)
    queued = dispatch.PendingDispatch(
        activity_id=uuid.uuid4(), to="a@example.com", subject="s", body="b",
        automation_id=uuid.uuid4(), template_id=uuid.uuid4(),
    )
    seen: dict = {}

    async def fake_change_pipeline(*args, **kwargs):
        seen["collected"] = dispatch.append_pending_dispatch(queued)
        return lead

    async def fake_flush(pending):
        seen["flushed"] = list(pending)

    monkeypatch.setattr(services, "change_pipeline", fake_change_pipeline)
    monkeypatch.setattr(dispatch, "flush_pending_email_dispatches", fake_flush)

    r = await _call(db, admin_user, "POST", f"/leads/{lead.id}/pipeline", json={
        "pipeline_id": str(target.id),
    })
    assert r.status_code == 200, r.text
    assert seen == {"collected": True, "flushed": [queued]}


# ---------------------------------------------------------------------------
# BUG-21 — заявка с сайта
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_webform_long_phone_and_inn_do_not_lose_the_lead(db, workspace):
    from app.forms.lead_factory import create_lead_from_submission
    from app.forms.models import WebForm

    form = WebForm(
        workspace_id=workspace.id, name="Сайт",
        slug=f"site-{uuid.uuid4().hex[:6]}", fields_json=[],
    )
    db.add(form)
    await db.flush()

    lead = await create_lead_from_submission(
        db,
        form=form,
        payload={
            "company": "Кофейня",
            "phone": "+7 (999) 123-45-67 доб. 1234, звонить после обеда, спросить Олю",
            "inn": "7" * 40,
            "city": "г" * 200,
            "email": "a" * 300 + "@example.com",
        },
        source_domain="example.com",
    )
    await db.flush()  # было: StringDataRightTruncationError → 500, заявка потеряна

    assert len(lead.phone) == 30
    assert len(lead.inn) == 20
    assert len(lead.city) == 120
    assert len(lead.email) == 254


def test_generated_form_slug_fits_into_lead_source():
    from app.forms.slug import generate_slug

    for name in ("Заявка " * 40, "a" * 300, "короткая", "x" * 47 + " y"):
        slug = generate_slug(name)
        assert len(slug) <= 55, slug
        assert len(f"form:{slug}") <= 60
        assert "--" not in slug


# ---------------------------------------------------------------------------
# BUG-24 — лента
# ---------------------------------------------------------------------------

@skip_no_pg
@pytest.mark.parametrize("suffix", ["feed", "activities"])
@pytest.mark.parametrize(
    "cursor", ["not-a-cursor", "2026-01-01T00:00:00+00:00|not-a-uuid", "вчера|" + "0" * 32]
)
async def test_bad_cursor_is_400_not_500(db, workspace, admin_user, suffix, cursor):
    lead = await _lead(db, workspace.id, admin_user)
    r = await _call(
        db, admin_user, "GET", f"/leads/{lead.id}/{suffix}", params={"cursor": cursor}
    )
    assert r.status_code == 400, r.text


@skip_no_pg
@pytest.mark.parametrize("suffix", ["feed", "activities"])
async def test_feed_survives_garbage_received_at(db, workspace, admin_user, suffix):
    from app.activity.models import Activity

    lead = await _lead(db, workspace.id, admin_user)
    # Такие строки уже могли попасть в базу до исправления.
    for junk in ("не дата", "2026-99-99T99:99", "", 5, {"a": 1}, "2026-05-16T10:00 мусор"):
        db.add(Activity(
            lead_id=lead.id, user_id=admin_user.id, type="comment", body="x",
            payload_json={"received_at": junk},
        ))
    db.add(Activity(
        lead_id=lead.id, user_id=None, type="email", body="письмо",
        payload_json={"received_at": "2020-01-02T03:04:05.123456+00:00"},
    ))
    await db.flush()

    r = await _call(db, admin_user, "GET", f"/leads/{lead.id}/{suffix}")
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 7
    # Настоящая дата письма по-прежнему участвует в сортировке: оно старше всех.
    assert items[-1]["type"] == "email"

    # Курсор со временем без часового пояса тоже не роняет выдачу.
    r = await _call(
        db, admin_user, "GET", f"/leads/{lead.id}/{suffix}",
        params={"cursor": f"2030-01-01T00:00:00|{uuid.uuid4()}", "limit": 2},
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["items"]) == 2
    assert r.json()["next_cursor"]


@skip_no_pg
async def test_client_cannot_set_received_at(db, workspace, admin_user):
    lead = await _lead(db, workspace.id, admin_user)
    r = await _call(db, admin_user, "POST", f"/leads/{lead.id}/activities", json={
        "type": "comment",
        "body": "привет",
        "payload_json": {"received_at": "не дата", "note": "остаётся"},
    })
    assert r.status_code == 201, r.text
    assert r.json()["payload_json"] == {"note": "остаётся"}

    feed = await _call(db, admin_user, "GET", f"/leads/{lead.id}/feed")
    assert feed.status_code == 200, feed.text
