"""Трек T5 (план 033): корзина, влитые дубли, слияние, удаление сотрудника.

BUG-31 — лид в корзине и удалённая задача больше не меняются.
BUG-32 — влитый дубль (`archived_at`) не виден и не раздаётся.
BUG-33 — слияние переносит всё, что принадлежит клиенту.
BUG-34 — удаление сотрудника возвращает в пул только открытые лиды.
BUG-35 — передача и участники. Третья часть BUG-35 (409 вместо 404 при
одновременном «Взять») не сделана: `test_lead_pool_access.py` закрепляет 404
как правило безопасности — чужой лид неотличим от несуществующего.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from tests.conftest import POSTGRES_AVAILABLE

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")

NOW = datetime.now(timezone.utc)


async def _user(db, workspace_id, role="manager", *, pool=False):
    from app.auth.models import User

    u = User(
        workspace_id=workspace_id,
        email=f"{role}-{uuid.uuid4().hex}@example.com",
        name=role.title(),
        role=role,
        can_access_lead_pool=pool,
    )
    db.add(u)
    await db.flush()
    return u


async def _lead(db, workspace_id, owner=None, **kwargs):
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace_id,
        company_name=kwargs.pop("company_name", f"Ко {uuid.uuid4().hex[:6]}"),
        assignment_status=kwargs.pop(
            "assignment_status", "assigned" if owner is not None else "pool"
        ),
        assigned_to=owner.id if owner is not None else None,
        tags_json=[],
        **kwargs,
    )
    db.add(lead)
    await db.flush()
    return lead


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


# ---------------------------------------------------------------------------
# BUG-31 — корзина
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_trashed_lead_is_not_found_everywhere_but_restore(
    db, workspace, admin_user, pipeline
):
    p, stage = pipeline
    other = await _user(db, workspace.id)
    lead = await _lead(
        db, workspace.id, admin_user, pipeline_id=p.id, stage_id=stage.id,
        deleted_at=NOW, deleted_by=admin_user.id,
    )
    base = f"/leads/{lead.id}"

    attempts = [
        ("POST", f"{base}/move-stage", {"stage_id": str(stage.id)}),
        ("PATCH", f"{base}/deal", {"deal_amount": 100}),
        ("POST", f"{base}/transfer", {"to_user_id": str(other.id)}),
        ("POST", f"{base}/unclaim", None),
        ("GET", f"{base}/contacts", None),
        ("POST", f"{base}/contacts", {"name": "Иван"}),
        ("GET", f"/api{base}/quotes", None),
        ("POST", f"/api{base}/quotes", {"lines": []}),
        ("POST", f"{base}/activities", {"type": "comment", "body": "x"}),
        ("GET", f"{base}/feed", None),
        ("GET", f"{base}/tasks", None),
    ]
    for method, path, body in attempts:
        r = await _call(db, admin_user, method, path, json=body)
        assert r.status_code == 404, (method, path, r.status_code, r.text)

    await db.refresh(lead)
    assert lead.deal_amount is None
    assert lead.assigned_to == admin_user.id

    # Восстановление и окончательное удаление корзину видят по-прежнему.
    r = await _call(db, admin_user, "POST", f"{base}/restore")
    assert r.status_code == 200, r.text
    assert r.json()["deleted_at"] is None

    r = await _call(db, admin_user, "DELETE", base)
    assert r.status_code == 204, r.text
    r = await _call(db, admin_user, "DELETE", f"{base}/permanent")
    assert r.status_code == 204, r.text


@skip_no_pg
async def test_task_of_trashed_lead_cannot_be_restored_via_activity_route(
    db, workspace, admin_user
):
    """`…/activities/{id}/restore` кончается на /restore, но корзину лида
    не открывает: исключение сделано только для самого лида."""
    from app.activity.models import Activity

    lead = await _lead(db, workspace.id, admin_user, deleted_at=NOW)
    task = Activity(
        lead_id=lead.id, user_id=admin_user.id, type="task", body="Позвонить",
        archived_at=NOW,
    )
    db.add(task)
    await db.flush()

    r = await _call(
        db, admin_user, "POST", f"/leads/{lead.id}/activities/{task.id}/restore"
    )
    assert r.status_code == 404, r.text


@skip_no_pg
@pytest.mark.parametrize("case", ["archived_task", "trashed_lead", "merged_lead"])
async def test_dead_task_is_404_and_not_changed(db, workspace, admin_user, case):
    from app.activity.models import Activity

    lead = await _lead(
        db, workspace.id, admin_user,
        deleted_at=NOW if case == "trashed_lead" else None,
        archived_at=NOW if case == "merged_lead" else None,
    )
    task = Activity(
        lead_id=lead.id, user_id=admin_user.id, type="task", body="Позвонить",
        payload_json={"title": "Позвонить"},
        archived_at=NOW if case == "archived_task" else None,
    )
    db.add(task)
    await db.commit()

    for method, path, body in (
        ("PATCH", f"/tasks/{task.id}", {"text": "Переписано"}),
        ("POST", f"/tasks/{task.id}/complete", None),
    ):
        r = await _call(db, admin_user, method, path, json=body)
        assert r.status_code == 404, (method, r.status_code, r.text)

    # Было: правка сохранялась, а ответом приходило 404.
    await db.refresh(task)
    assert task.payload_json == {"title": "Позвонить"}
    assert task.task_done is False


# ---------------------------------------------------------------------------
# BUG-32 — влитые дубли
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_merged_duplicate_is_gone_from_lists_pool_and_claims(db, workspace):
    from app.leads import repositories as repo

    head = await _user(db, workspace.id, "head")
    manager = await _user(db, workspace.id)
    live_pool = await _lead(db, workspace.id, city="Казань", company_name="Живой пул")
    merged_pool = await _lead(
        db, workspace.id, city="Казань", company_name="Влитый пул",
        archived_at=NOW, merged_into_id=live_pool.id,
    )
    trashed_pool = await _lead(
        db, workspace.id, city="Казань", company_name="Корзина пул", deleted_at=NOW
    )
    live_mine = await _lead(db, workspace.id, manager, company_name="Живой мой")
    merged_mine = await _lead(
        db, workspace.id, manager, company_name="Влитый мой",
        archived_at=NOW, merged_into_id=live_mine.id,
    )

    r = await _call(db, head, "GET", "/leads", params={"page_size": 100, "all_assignees": "true"})
    assert r.status_code == 200, r.text
    assert {i["company_name"] for i in r.json()["items"]} == {"Живой мой"}

    r = await _call(db, head, "GET", "/leads/pool", params={"page_size": 100})
    assert r.status_code == 200, r.text
    assert {i["company_name"] for i in r.json()["items"]} == {"Живой пул"}
    assert r.json()["total"] == 1

    r = await _call(db, head, "GET", "/leads/pool/facets")
    assert r.status_code == 200, r.text
    cities = {c["value"]: c["count"] for c in r.json()["cities"]}
    assert cities == {"Казань": 1}

    # «Взять» и выдача списком влитый дубль не трогают.
    assert await repo.claim_lead(db, merged_pool.id, workspace.id, manager.id) is None
    assigned, skipped = await repo.assign_leads_by_ids(
        db, workspace.id, [merged_pool.id, trashed_pool.id, live_pool.id], manager.id
    )
    assert [lead.id for lead in assigned] == [live_pool.id]
    assert skipped == 2
    assert merged_mine.assigned_to == manager.id


@skip_no_pg
async def test_claim_sprint_takes_only_live_free_leads(db, workspace):
    from app.leads import repositories as repo

    manager = await _user(db, workspace.id)
    other = await _user(db, workspace.id)
    live = await _lead(db, workspace.id)
    await _lead(db, workspace.id, deleted_at=NOW)
    await _lead(db, workspace.id, archived_at=NOW)
    # Статус «пул», но владелец остался — такую карточку спринт не берёт.
    stale = await _lead(db, workspace.id, other, assignment_status="pool")

    claimed = await repo.claim_sprint(db, workspace.id, manager.id, cities=[], limit=20)
    assert [lead.id for lead in claimed] == [live.id]
    await db.refresh(stale)
    assert stale.assigned_to == other.id


@skip_no_pg
async def test_merged_lead_does_not_rot_or_count_in_form_stats(db, workspace, pipeline):
    from app.forms import inbox
    from app.forms.models import FormSubmission, WebForm
    from app.forms.repositories import channel_analytics
    from app.forms.services import get_form_stats
    from app.leads.rotting import recompute_workspace_rotting

    p, stage = pipeline
    manager = await _user(db, workspace.id)
    past = NOW - timedelta(days=3)
    common = dict(pipeline_id=p.id, stage_id=stage.id, next_action_at=past)
    live = await _lead(db, workspace.id, manager, **common)
    merged = await _lead(
        db, workspace.id, manager, archived_at=NOW, is_rotting_next_step=True, **common
    )
    trashed = await _lead(db, workspace.id, manager, deleted_at=NOW, **common)

    await recompute_workspace_rotting(db, workspace.id)
    for lead in (live, merged, trashed):
        await db.refresh(lead)
    assert (live.is_rotting_next_step, merged.is_rotting_next_step) == (True, False)

    form = WebForm(
        workspace_id=workspace.id, name="Сайт",
        slug=f"site-{uuid.uuid4().hex[:6]}", fields_json=[],
    )
    db.add(form)
    await db.flush()
    # Живой лид прислал форму дважды — это всё равно один лид.
    for lead in (live, live, merged, trashed):
        db.add(FormSubmission(web_form_id=form.id, lead_id=lead.id, raw_payload={}))
    await db.flush()

    stats = await get_form_stats(db, form_id=form.id)
    assert stats.by_stage == {stage.name: 1}
    assert stats.claimed_count == 1

    rows = await channel_analytics(db, workspace_id=workspace.id)
    row = next(r for r in rows if r["form_id"] == form.id)
    assert (row["submissions"], row["leads"]) == (4, 1)

    items, total = await inbox.list_inbox(db, workspace_id=workspace.id, seen_at=None)
    assert total == 1 and [it["lead_id"] for it in items] == [live.id]


# ---------------------------------------------------------------------------
# BUG-33 — слияние
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_merge_moves_everything_that_belongs_to_the_client(db, workspace):
    from app.custom_attributes.models import CustomAttributeDefinition, LeadCustomValue
    from app.enrichment.models import EnrichmentRun
    from app.forms.models import FormSubmission, WebForm
    from app.inbox.models import InboxMessage
    from app.insights.models import BudgetSuggestion
    from app.leads.dedup import merge_leads
    from app.leads.models import LeadParticipant
    from app.notes.models import LeadNote
    from app.quote.models import Quote

    owner = await _user(db, workspace.id)
    helper = await _user(db, workspace.id)
    shared = await _user(db, workspace.id)
    master = await _lead(db, workspace.id, owner)
    dup = await _lead(
        db, workspace.id, helper,
        deal_amount=Decimal("15000.00"), commercial_model="rental",
        country="Казахстан", address="ул. Абая, 1",
    )

    form = WebForm(
        workspace_id=workspace.id, name="Сайт",
        slug=f"site-{uuid.uuid4().hex[:6]}", fields_json=[],
    )
    text_def = CustomAttributeDefinition(
        workspace_id=workspace.id, key=f"k{uuid.uuid4().hex[:6]}", label="A", kind="text"
    )
    both_def = CustomAttributeDefinition(
        workspace_id=workspace.id, key=f"k{uuid.uuid4().hex[:6]}", label="B", kind="text"
    )
    db.add_all([form, text_def, both_def])
    await db.flush()
    db.add_all([
        Quote(workspace_id=workspace.id, lead_id=dup.id, number=f"КП-{uuid.uuid4().hex[:6]}"),
        LeadNote(workspace_id=workspace.id, lead_id=dup.id, user_id=helper.id, text="заметка"),
        InboxMessage(workspace_id=workspace.id, lead_id=dup.id, channel="telegram",
                     direction="inbound", body="привет"),
        FormSubmission(web_form_id=form.id, lead_id=dup.id, raw_payload={}),
        EnrichmentRun(lead_id=dup.id, status="succeeded"),
        LeadCustomValue(lead_id=dup.id, definition_id=text_def.id, value_text="от дубля"),
        LeadCustomValue(lead_id=dup.id, definition_id=both_def.id, value_text="проиграет"),
        LeadCustomValue(lead_id=master.id, definition_id=both_def.id, value_text="основной"),
        # helper и shared — участники дубля; shared уже участник основного,
        # owner — ответственный за основной и участником не становится.
        LeadParticipant(lead_id=dup.id, user_id=shared.id),
        LeadParticipant(lead_id=dup.id, user_id=helper.id),
        LeadParticipant(lead_id=dup.id, user_id=owner.id),
        LeadParticipant(lead_id=master.id, user_id=shared.id),
        BudgetSuggestion(workspace_id=workspace.id, lead_id=master.id, quote="a"),
        BudgetSuggestion(workspace_id=workspace.id, lead_id=dup.id, quote="b"),
        BudgetSuggestion(workspace_id=workspace.id, lead_id=dup.id, quote="c",
                         status="accepted"),
    ])
    await db.flush()

    merged = await merge_leads(
        db, workspace_id=workspace.id, master_id=master.id, duplicate_ids=[dup.id]
    )

    # Сумма и модель приходят парой: аренда не превращается в продажу.
    assert (merged.deal_amount, merged.commercial_model) == (Decimal("15000.00"), "rental")
    assert (merged.country, merged.address) == ("Казахстан", "ул. Абая, 1")

    async def count(model, lead_id):
        return (
            await db.execute(
                select(func.count()).select_from(model).where(model.lead_id == lead_id)
            )
        ).scalar_one()

    for model in (Quote, LeadNote, InboxMessage, FormSubmission, EnrichmentRun):
        assert await count(model, master.id) == 1, model.__name__
        assert await count(model, dup.id) == 0, model.__name__

    values = {
        v.definition_id: v.value_text
        for v in (
            await db.execute(
                select(LeadCustomValue).where(LeadCustomValue.lead_id == master.id)
            )
        ).scalars()
    }
    assert values == {text_def.id: "от дубля", both_def.id: "основной"}
    assert await count(LeadCustomValue, dup.id) == 0

    participants = set(
        (
            await db.execute(
                select(LeadParticipant.user_id).where(LeadParticipant.lead_id == master.id)
            )
        ).scalars()
    )
    assert participants == {shared.id, helper.id}
    assert await count(LeadParticipant, dup.id) == 0

    suggestions = sorted(
        (s.quote, s.status)
        for s in (
            await db.execute(
                select(BudgetSuggestion).where(BudgetSuggestion.lead_id == master.id)
            )
        ).scalars()
    )
    # Ожидающая подсказка остаётся одна — та, что была у основного лида.
    assert suggestions == [("a", "pending"), ("b", "dismissed"), ("c", "accepted")]


@skip_no_pg
async def test_merge_does_not_mix_amount_and_model_from_different_leads(db, workspace):
    from app.leads.dedup import merge_leads

    owner = await _user(db, workspace.id)
    master = await _lead(
        db, workspace.id, owner, deal_amount=Decimal("500.00"), commercial_model="sale"
    )
    dup = await _lead(
        db, workspace.id, owner, deal_amount=Decimal("9.00"), commercial_model="rental"
    )
    merged = await merge_leads(
        db, workspace_id=workspace.id, master_id=master.id, duplicate_ids=[dup.id]
    )
    assert (merged.deal_amount, merged.commercial_model) == (Decimal("500.00"), "sale")


@skip_no_pg
async def test_merge_rejects_already_merged_master(db, workspace):
    from app.leads.dedup import MergeError, merge_leads

    survivor = await _lead(db, workspace.id)
    master = await _lead(
        db, workspace.id, archived_at=NOW, merged_into_id=survivor.id
    )
    dup = await _lead(db, workspace.id)

    # Иначе встречные слияния A→B и B→A архивировали бы оба лида.
    with pytest.raises(MergeError):
        await merge_leads(
            db, workspace_id=workspace.id, master_id=master.id, duplicate_ids=[dup.id]
        )
    await db.refresh(dup)
    assert dup.archived_at is None


def test_every_table_pointing_at_leads_is_handled_by_merge():
    """Новая таблица со ссылкой на лид должна либо переезжать при слиянии,
    либо быть явно оставлена на дубле (`MERGE_KEEPS_ON_DUPLICATE`)."""
    import inspect

    from app.leads import dedup
    from app.models_registry import Base

    referencing = {
        table.name
        for table in Base.metadata.tables.values()
        for fk in table.foreign_keys
        if fk.column.table.name == "leads"
    }
    moved = {
        "activities", "contacts", "followups", "quotes", "lead_notes",
        "inbox_messages", "form_submissions", "enrichment_runs",
        "comment_insights", "budget_suggestions", "lead_participants",
        "lead_custom_values", "projects",
    }
    assert referencing == moved | dedup.MERGE_KEEPS_ON_DUPLICATE

    source = inspect.getsource(dedup.merge_leads)
    by_table = {m.class_.__tablename__: m.class_.__name__ for m in Base.registry.mappers}
    for table in moved:
        assert by_table[table] in source, f"merge_leads не переносит {table}"


# ---------------------------------------------------------------------------
# BUG-34 — удаление сотрудника
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_removed_user_returns_only_open_leads_to_pool(db, workspace):
    from app.pipelines.models import Pipeline, Stage
    from app.users.repositories import return_leads_to_pool

    leaving = await _user(db, workspace.id)
    p = Pipeline(workspace_id=workspace.id, name="B2B", type="sales", position=0)
    db.add(p)
    await db.flush()
    work = Stage(pipeline_id=p.id, name="В работе", position=0)
    won = Stage(pipeline_id=p.id, name="Победа", position=9, is_won=True)
    lost = Stage(pipeline_id=p.id, name="Отказ", position=10, is_lost=True)
    db.add_all([work, won, lost])
    await db.flush()

    def kw(stage):
        return dict(pipeline_id=p.id, stage_id=stage.id)

    opened = await _lead(db, workspace.id, leaving, **kw(work))
    untouched = [
        await _lead(db, workspace.id, leaving, won_at=NOW, **kw(won)),
        await _lead(db, workspace.id, leaving, lost_at=NOW, **kw(lost)),
        # Этап закрытый, а отметки времени нет — тоже не в пул.
        await _lead(db, workspace.id, leaving, **kw(won)),
        await _lead(db, workspace.id, leaving, deleted_at=NOW, **kw(work)),
        await _lead(db, workspace.id, leaving, archived_at=NOW, **kw(work)),
        await _lead(db, workspace.id, leaving, assignment_status="deleted", **kw(work)),
    ]

    freed = await return_leads_to_pool(db, user_id=leaving.id, workspace_id=workspace.id)
    assert freed == 1

    await db.refresh(opened)
    assert (opened.assignment_status, opened.assigned_to) == ("pool", None)
    for lead in untouched:
        await db.refresh(lead)
        assert lead.assignment_status != "pool", lead.company_name
        assert lead.assigned_to == leaving.id


# ---------------------------------------------------------------------------
# BUG-35 — передача и участники
# ---------------------------------------------------------------------------

@skip_no_pg
async def test_ensure_participant_is_idempotent(db, workspace):
    from app.leads.models import LeadParticipant
    from app.leads.participants import ensure_participant

    owner = await _user(db, workspace.id)
    guest = await _user(db, workspace.id)
    lead = await _lead(db, workspace.id, owner)

    assert await ensure_participant(db, lead=lead, user_id=guest.id, added_by=owner.id)
    assert not await ensure_participant(db, lead=lead, user_id=guest.id, added_by=owner.id)
    rows = (
        await db.execute(
            select(func.count()).select_from(LeadParticipant)
            .where(LeadParticipant.lead_id == lead.id)
        )
    ).scalar_one()
    assert rows == 1


@skip_no_pg
async def test_ensure_participant_survives_two_sessions_at_once(db, workspace):
    """Два запроса добавляют одного участника одновременно. Было: второй
    упирался в уникальный индекс и отвечал 500."""
    from tests.conftest import _test_session_factory

    from app.leads.participants import ensure_participant

    owner = await _user(db, workspace.id)
    guest = await _user(db, workspace.id)
    lead = await _lead(db, workspace.id, owner)
    await db.commit()

    first_inserted = asyncio.Event()

    async def first():
        async with _test_session_factory() as s:
            added = await ensure_participant(
                s, lead=lead, user_id=guest.id, added_by=owner.id
            )
            first_inserted.set()
            await asyncio.sleep(0.3)  # второй в это время ждёт на индексе
            await s.commit()
            return added

    async def second():
        await first_inserted.wait()
        async with _test_session_factory() as s:
            added = await ensure_participant(
                s, lead=lead, user_id=guest.id, added_by=owner.id
            )
            await s.commit()
            return added

    assert await asyncio.gather(first(), second()) == [True, False]


@skip_no_pg
@pytest.mark.parametrize("keep", [True, False])
async def test_transfer_keeps_or_removes_previous_owner(db, workspace, keep):
    from app.leads import services
    from app.leads.models import LeadParticipant

    head = await _user(db, workspace.id, "head")
    old = await _user(db, workspace.id)
    new = await _user(db, workspace.id)
    lead = await _lead(db, workspace.id, old)
    # Прежний владелец когда-то был участником — строка осталась в таблице.
    db.add(LeadParticipant(lead_id=lead.id, user_id=old.id))
    await db.flush()

    moved = await services.transfer_lead(
        db, workspace.id, head.id, "head", lead.id, new.id, None,
        keep_as_participant=keep,
    )
    assert (moved.assigned_to, moved.transferred_from) == (new.id, old.id)

    still_there = (
        await db.execute(
            select(func.count()).select_from(LeadParticipant).where(
                LeadParticipant.lead_id == lead.id, LeadParticipant.user_id == old.id
            )
        )
    ).scalar_one()
    # «Не оставлять участником» раньше оставляло скрытый доступ к карточке.
    assert still_there == (1 if keep else 0)
