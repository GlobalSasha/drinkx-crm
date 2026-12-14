"""AI-подсказки по бюджету: источник для воркера, проверка, решение руководителя."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from tests.conftest import POSTGRES_AVAILABLE

# Trigger ORM mapper configuration (Lead string-referenced relationships).
from app.activity.models import Activity  # noqa: F401
from app.followups.models import Followup  # noqa: F401
from app.presence.models import PresenceMinute  # noqa: F401

from app.company import budget as budget_svc
from app.company import budget_suggestions as sug_svc
from app.insights.models import BudgetSuggestion
from app.insights.schemas import BudgetSuggestionIn
from tests.test_company_budget import _lead, _stages

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires Postgres")


def _next_month() -> date:
    t = date.today().replace(day=1)
    return date(t.year + (t.month == 12), t.month % 12 + 1, 1)


def _prev_month() -> date:
    t = date.today().replace(day=1)
    return date(t.year - (t.month == 1), (t.month - 2) % 12 + 1, 1)


async def _comment(db, lead, user, body, days_ago=1, by_user=True):
    a = Activity(
        # Как в боевой базе: у комментариев workspace_id пустой, пространство — по лиду.
        lead_id=lead.id, workspace_id=None,
        user_id=user.id if by_user else None, type="comment", body=body,
        payload_json={}, created_at=datetime.now(timezone.utc) - timedelta(days=days_ago),
    )
    db.add(a)
    await db.flush()
    return a


async def _setup(db, workspace, user):
    st = await _stages(db, workspace, ["Думают", "Первый контакт"])
    return st


def _item(lead, quote, **kw):
    return BudgetSuggestionIn(lead_id=lead.id, quote=quote, **kw)


@skip_no_pg
@pytest.mark.asyncio
async def test_source_picks_only_tier_leads_with_gaps_and_user_comments(db, workspace, user):
    st = await _setup(db, workspace, user)
    gap = await _lead(db, workspace, st, st["Думают"], "Gap", None, None, user,
                      deal_quantity=2, deal_equipment="AeroMilk")
    full = await _lead(db, workspace, st, st["Думают"], "Full", 100, date(2027, 1, 1), user)
    no_comment = await _lead(db, workspace, st, st["Думают"], "NoComment", None, None, user)
    bot_only = await _lead(db, workspace, st, st["Думают"], "BotOnly", None, None, user)
    other_stage = await _lead(db, workspace, st, st["Первый контакт"], "Other", None, None, user)
    recent = await _lead(db, workspace, st, st["Думают"], "Recent", None, None, user)
    for lead in (gap, full, other_stage, recent):
        await _comment(db, lead, user, f"беру 3 аппарата {lead.company_name}")
    await _comment(db, bot_only, user, "авто", by_user=False)
    await _comment(db, gap, user, "очень старый", days_ago=200)
    db.add(BudgetSuggestion(workspace_id=workspace.id, lead_id=recent.id, quantity=1, quote="x"))
    await db.flush()

    out = await sug_svc.budget_source(db, workspace_id=workspace.id)

    assert [l["company_name"] for l in out["leads"]] == ["Gap"]
    l = out["leads"][0]
    assert l["tier"] == "thinking" and l["deal_amount"] is None
    assert l["deal_quantity"] == 2 and l["deal_equipment"] == "AeroMilk"
    assert [c["text"] for c in l["comments"]] == ["беру 3 аппарата Gap"]  # 200-дневный отрезан
    assert no_comment.id not in [x["lead_id"] for x in out["leads"]]


@skip_no_pg
@pytest.mark.asyncio
async def test_source_comments_newest_first_capped_and_cut(db, workspace, user):
    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Many", None, None, user)
    for i in range(20):
        await _comment(db, lead, user, f"c{i}", days_ago=i + 1)
    await _comment(db, lead, user, "x" * 2000, days_ago=0)

    out = await sug_svc.budget_source(db, workspace_id=workspace.id)

    comments = out["leads"][0]["comments"]
    assert len(comments) == 15
    assert len(comments[0]["text"]) == 1500
    assert comments[1]["text"] == "c0"


@skip_no_pg
@pytest.mark.asyncio
async def test_ingest_drops_unchecked_items(db, workspace, user):
    st = await _setup(db, workspace, user)
    ok = await _lead(db, workspace, st, st["Думают"], "Ok", None, None, user)
    has_amount = await _lead(db, workspace, st, st["Думают"], "HasAmount", 500, None, user)
    halluc = await _lead(db, workspace, st, st["Думают"], "Halluc", None, None, user)
    past = await _lead(db, workspace, st, st["Думают"], "Past", None, None, user)
    for lead in (ok, has_amount, halluc, past):
        await _comment(db, lead, user, "Берут  три аппарата на 450 000 руб в марте")

    res = await sug_svc.store_suggestions(db, workspace_id=workspace.id, items=[
        _item(ok, "берут три АППАРАТА на 450 000", amount=450000, quantity=3,
              close_month=date(_next_month().year, _next_month().month, 17)),
        _item(has_amount, "три аппарата", amount=999, quantity=0),  # сумма уже есть, кол-во 0 → пусто
        _item(halluc, "это никто не писал", amount=1000),
        _item(past, "три аппарата", close_month=_prev_month()),  # прошлый месяц → пусто
        BudgetSuggestionIn(lead_id=uuid.uuid4(), quote="три аппарата", amount=1),  # чужой лид
    ])

    assert res == {"stored": 1, "dropped": 4}
    [s] = (await db.execute(
        BudgetSuggestion.__table__.select().where(BudgetSuggestion.workspace_id == workspace.id)
    )).all()
    assert s.lead_id == ok.id and s.status == "pending"
    assert float(s.amount) == 450000.0 and s.quantity == 3
    assert s.close_month == _next_month()
    assert s.quote == "берут три АППАРАТА на 450 000"


@skip_no_pg
@pytest.mark.asyncio
async def test_ingest_keeps_part_and_one_per_lead(db, workspace, user):
    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Part", 500, None, user)
    await _comment(db, lead, user, "возьмут 4 штуки в следующем месяце")

    res = await sug_svc.store_suggestions(db, workspace_id=workspace.id, items=[
        _item(lead, "возьмут 4 штуки", amount=1000, quantity=4, close_month=_next_month()),
        _item(lead, "возьмут 4 штуки", quantity=5),  # второй для того же лида
    ])

    assert res == {"stored": 1, "dropped": 1}
    s = (await db.execute(BudgetSuggestion.__table__.select())).one()
    assert s.amount is None and s.quantity == 4 and s.close_month == _next_month()


@skip_no_pg
@pytest.mark.asyncio
async def test_ingest_replaces_older_pending(db, workspace, user):
    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Repl", None, None, user)
    await _comment(db, lead, user, "хотят 2 аппарата")
    db.add(BudgetSuggestion(workspace_id=workspace.id, lead_id=lead.id, quantity=9, quote="старое"))
    await db.flush()

    res = await sug_svc.store_suggestions(
        db, workspace_id=workspace.id, items=[_item(lead, "хотят 2 аппарата", quantity=2)]
    )

    assert res["stored"] == 1
    rows = (await db.execute(BudgetSuggestion.__table__.select())).all()
    assert len(rows) == 1 and rows[0].quantity == 2


@skip_no_pg
@pytest.mark.asyncio
async def test_accept_writes_only_missing_fields(db, workspace, user):
    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Acc", None, None, user, deal_quantity=7)
    sug = BudgetSuggestion(workspace_id=workspace.id, lead_id=lead.id, amount=1234,
                           quantity=3, close_month=_next_month(), quote="q")
    db.add(sug)
    await db.flush()

    lead_id = await sug_svc.decide(
        db, workspace_id=workspace.id, suggestion_id=sug.id, user_id=user.id, accept=True
    )

    assert lead_id == lead.id
    await db.refresh(lead)
    assert float(lead.deal_amount) == 1234.0
    assert lead.expected_close_month == _next_month()
    assert lead.deal_quantity == 7  # уже было — не тронуто
    await db.refresh(sug)
    assert sug.status == "accepted" and sug.decided_by == user.id and sug.decided_at is not None
    # повторное решение — нечего решать
    assert await sug_svc.decide(
        db, workspace_id=workspace.id, suggestion_id=sug.id, user_id=user.id, accept=True
    ) is None


@skip_no_pg
@pytest.mark.asyncio
async def test_accept_does_not_overwrite_filled_amount(db, workspace, user):
    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Keep", 500, None, user)
    sug = BudgetSuggestion(workspace_id=workspace.id, lead_id=lead.id, amount=1234, quote="q")
    db.add(sug)
    await db.flush()

    await sug_svc.decide(
        db, workspace_id=workspace.id, suggestion_id=sug.id, user_id=user.id, accept=True
    )

    await db.refresh(lead)
    assert float(lead.deal_amount) == 500.0


@skip_no_pg
@pytest.mark.asyncio
async def test_dismiss_leaves_lead_untouched(db, workspace, user):
    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Dis", None, None, user)
    sug = BudgetSuggestion(workspace_id=workspace.id, lead_id=lead.id, amount=1234, quote="q")
    db.add(sug)
    await db.flush()

    lead_id = await sug_svc.decide(
        db, workspace_id=workspace.id, suggestion_id=sug.id, user_id=user.id, accept=False
    )

    assert lead_id == lead.id
    await db.refresh(lead)
    await db.refresh(sug)
    assert lead.deal_amount is None
    assert sug.status == "dismissed" and sug.decided_by == user.id


@skip_no_pg
@pytest.mark.asyncio
async def test_budget_lists_pending_suggestions_only_for_tier_leads(db, workspace, user):
    st = await _setup(db, workspace, user)
    a = await _lead(db, workspace, st, st["Думают"], "A", None, None, user)
    b = await _lead(db, workspace, st, st["Думают"], "B", None, None, user)
    left = await _lead(db, workspace, st, st["Первый контакт"], "Left", None, None, user)
    done = await _lead(db, workspace, st, st["Думают"], "Done", None, None, user)
    db.add_all([
        BudgetSuggestion(workspace_id=workspace.id, lead_id=a.id, amount=100, quote="a"),
        BudgetSuggestion(workspace_id=workspace.id, lead_id=b.id, quantity=2, quote="b"),
        BudgetSuggestion(workspace_id=workspace.id, lead_id=left.id, amount=1, quote="l"),
        BudgetSuggestion(workspace_id=workspace.id, lead_id=done.id, amount=1, quote="d",
                         status="dismissed"),
    ])
    await db.flush()

    out = await budget_svc.company_budget(db, workspace_id=workspace.id)

    assert out["suggestions_total"] == 2
    assert {s["company_name"] for s in out["suggestions"]} == {"A", "B"}
    s = next(s for s in out["suggestions"] if s["company_name"] == "A")
    assert s["amount"] == 100.0 and s["stage_name"] == "Думают" and s["quote"] == "a"
    assert s["lead_id"] == a.id


@skip_no_pg
@pytest.mark.asyncio
async def test_other_workspace_suggestion_is_not_found(db, workspace, user):
    from app.auth.models import Workspace

    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Iso", None, None, user)
    sug = BudgetSuggestion(workspace_id=workspace.id, lead_id=lead.id, amount=5, quote="q")
    db.add(sug)
    other = Workspace(name="Other WS", plan="pro", sprint_capacity_per_week=20)
    db.add(other)
    await db.flush()

    for accept in (True, False):
        assert await sug_svc.decide(
            db, workspace_id=other.id, suggestion_id=sug.id, user_id=user.id, accept=accept
        ) is None
    await db.refresh(sug)
    await db.refresh(lead)
    assert sug.status == "pending" and lead.deal_amount is None
    assert (await budget_svc.company_budget(db, workspace_id=other.id))["suggestions_total"] == 0


@skip_no_pg
@pytest.mark.asyncio
async def test_ingest_skips_quantity_the_card_already_has_and_keeps_quote_date(db, workspace, user):
    # Как у «Мамуки»: в карточке уже 1 шт, а в старом комментарии «2 комплекса».
    st = await _setup(db, workspace, user)
    lead = await _lead(db, workspace, st, st["Думают"], "Mamuka", None, None, user, deal_quantity=1)
    old = await _comment(db, lead, user, "предварительный запрос — 2 комплекса", days_ago=70)

    res = await sug_svc.store_suggestions(db, workspace_id=workspace.id, items=[
        _item(lead, "2 комплекса", quantity=2),
    ])
    assert res == {"stored": 0, "dropped": 1}

    res = await sug_svc.store_suggestions(db, workspace_id=workspace.id, items=[
        _item(lead, "2 комплекса", quantity=2, close_month=_next_month()),
    ])
    assert res["stored"] == 1
    s = (await db.execute(BudgetSuggestion.__table__.select())).one()
    assert s.quantity is None and s.close_month == _next_month()
    assert s.quote_at == old.created_at


@skip_no_pg
@pytest.mark.asyncio
async def test_budget_hides_fields_filled_after_the_suggestion(db, workspace, user):
    # Подсказка лежит с ночи, а днём менеджер сам заполнил карточку.
    st = await _setup(db, workspace, user)
    filled = await _lead(db, workspace, st, st["Думают"], "Filled", 500, None, user, deal_quantity=1)
    part = await _lead(db, workspace, st, st["Думают"], "Part", None, None, user, deal_quantity=1)
    db.add_all([
        BudgetSuggestion(workspace_id=workspace.id, lead_id=filled.id, amount=900, quantity=2, quote="f"),
        BudgetSuggestion(workspace_id=workspace.id, lead_id=part.id, quantity=2,
                         close_month=_next_month(), quote="p"),
    ])
    await db.flush()

    out = await budget_svc.company_budget(db, workspace_id=workspace.id)

    assert out["suggestions_total"] == 1
    (s,) = out["suggestions"]
    assert s["company_name"] == "Part"
    assert s["quantity"] is None and s["close_month"] == _next_month()
