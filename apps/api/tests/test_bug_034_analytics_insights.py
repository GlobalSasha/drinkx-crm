"""Регрессии трека T7 (план 034): BUG-36…BUG-40 — DB-backed.

Бюджет на /today (продажа ≠ аренда, отклонённые и закрытые вне счёта),
«застряли на этапе» по rot_days этапа, подсказки по бюджету, очередь «Голоса
клиентов» и сводка за 5 дней.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient

from tests.conftest import POSTGRES_AVAILABLE

# Trigger ORM mapper configuration (Lead string-referenced relationships).
from app.activity.models import Activity  # noqa: F401
from app.followups.models import Followup  # noqa: F401
from app.presence.models import PresenceMinute  # noqa: F401

from app.company import budget as budget_svc
from app.company import budget_suggestions as sug_svc
from app.company import services as company_svc
from app.insights import digest as dg
from app.insights import services as voice_svc
from app.insights.models import BudgetSuggestion, CommentDigest, CommentInsightScan
from app.insights.schemas import DigestIn
from app.leads.analytics import stage_dwell_summary
from app.leads.models import LeadStageHistory
from tests.test_budget_suggestions import _comment as _lead_comment
from tests.test_budget_suggestions import _next_month, _prev_month
from tests.test_company_budget import _lead, _stages
from tests.test_insights import _comment
from tests.test_insights import _lead as _plain_lead

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires Postgres")


# ── BUG-36: продажа и аренда не складываются; отклонённые и закрытые вне счёта ──

@skip_no_pg
async def test_budget_keeps_sale_and_rental_apart_and_skips_rejected(db, workspace, user):
    st = await _stages(db, workspace, ["Договор_счет_оплата", "Думают"])
    contract, m = st["Договор_счет_оплата"], _next_month()
    now = datetime.now(timezone.utc)

    await _lead(db, workspace, st, contract, "Продажа", 1_000_000, m, user, commercial_model="sale")
    await _lead(db, workspace, st, contract, "Аренда", 30_000, m, user, commercial_model="rental")
    await _lead(db, workspace, st, st["Думают"], "Без модели", 200_000, None, user)
    rejected = await _lead(db, workspace, st, contract, "Отклонён", 500_000, m, user)
    rejected.assignment_status = "deleted"
    # закрыт по дате, а этап ещё открытый — тоже не «потенциальный»
    await _lead(db, workspace, st, contract, "Выигран", 700_000, m, user, won_at=now)
    await _lead(db, workspace, st, contract, "Проигран", 800_000, m, user, lost_at=now)
    await db.flush()

    out = await budget_svc.company_budget(db, workspace_id=workspace.id)

    assert out["total_amount"] == 1_200_000  # продажа + сделка без модели
    assert out["total_rental_mrr"] == 30_000
    tier = {t["key"]: t for t in out["tiers"]}
    assert tier["contract"]["amount"] == 1_000_000
    assert tier["contract"]["rental_mrr"] == 30_000
    assert (tier["contract"]["deals"], tier["contract"]["with_amount"]) == (2, 2)
    assert tier["thinking"]["amount"] == 200_000 and tier["thinking"]["rental_mrr"] == 0
    # аренда в месяц не попадает в «Когда могут подписать»
    assert out["months"] == [
        {"month": m, "contract": 1_000_000.0, "close": 0.0, "thinking": 0.0},
        {"month": None, "contract": 0.0, "close": 0.0, "thinking": 200_000.0},
    ]
    assert out["gaps_total"] == 1  # только «Без модели»: нет месяца


@skip_no_pg
async def test_rejected_lead_is_out_of_inflow_numbers(db, workspace, user):
    from app.leads.models import Lead
    from app.pipelines.models import Pipeline, Stage

    p = Pipeline(workspace_id=workspace.id, name="Sales", type="sales", position=0)
    db.add(p)
    await db.flush()
    stage = Stage(pipeline_id=p.id, name="Новый", position=0, color="#ccc", rot_days=14)
    db.add(stage)
    await db.flush()
    created = datetime.now(timezone.utc) - timedelta(days=2)
    for name in ("Живая", "Отклонённая"):
        db.add(Lead(workspace_id=workspace.id, company_name=name, pipeline_id=p.id,
                    stage_id=stage.id, source="form:landing", assignment_status="assigned",
                    assigned_to=user.id, created_at=created))
    await db.flush()

    before = await company_svc.inflow(db, workspace_id=workspace.id, tz="Europe/Moscow")
    await db.execute(
        Lead.__table__.update()
        .where(Lead.company_name == "Отклонённая")
        .values(assignment_status="deleted")
    )
    after = await company_svc.inflow(db, workspace_id=workspace.id, tz="Europe/Moscow")

    assert before["reaction"]["current"]["total"] == 2
    assert after["reaction"]["current"]["total"] == 1
    assert {w["company_name"] for w in after["reaction"]["waiting"]} == {"Живая"}


# ── BUG-37: порог «застрял» — rot_days этапа, а не «не меньше 14» ──────────────

@skip_no_pg
async def test_stage_dwell_uses_the_stage_rot_days(db, workspace, user):
    st = await _stages(db, workspace, ["Быстрый"])
    fast = st["Быстрый"]
    fast.rot_days = 5
    await db.flush()
    stuck = await _lead(db, workspace, st, fast, "6 дней", user=user)
    fresh = await _lead(db, workspace, st, fast, "4 дня", user=user)
    now = datetime.now(timezone.utc)
    db.add_all([
        LeadStageHistory(lead_id=stuck.id, stage_id=fast.id, entered_at=now - timedelta(days=6)),
        LeadStageHistory(lead_id=fresh.id, stage_id=fast.id, entered_at=now - timedelta(days=4)),
    ])
    await db.flush()

    rows = await stage_dwell_summary(db, workspace.id)

    assert next(r for r in rows if r["stage_id"] == str(fast.id))["stuck_count"] == 1


@skip_no_pg
async def test_stage_dwell_falls_back_to_14_days_without_rot_days(db, workspace, user):
    st = await _stages(db, workspace, ["Без срока"])
    stage = st["Без срока"]
    stage.rot_days = 0
    await db.flush()
    a = await _lead(db, workspace, st, stage, "10 дней", user=user)
    b = await _lead(db, workspace, st, stage, "15 дней", user=user)
    now = datetime.now(timezone.utc)
    db.add_all([
        LeadStageHistory(lead_id=a.id, stage_id=stage.id, entered_at=now - timedelta(days=10)),
        LeadStageHistory(lead_id=b.id, stage_id=stage.id, entered_at=now - timedelta(days=15)),
    ])
    await db.flush()

    rows = await stage_dwell_summary(db, workspace.id)

    assert next(r for r in rows if r["stage_id"] == str(stage.id))["stuck_count"] == 1


# ── BUG-38: «Принять» не пишет прошедший месяц и не трогает архив/отклонённых ──

async def _suggestion(db, workspace, lead, **kw):
    sug = BudgetSuggestion(workspace_id=workspace.id, lead_id=lead.id, quote="q", **kw)
    db.add(sug)
    await db.flush()
    return sug


@skip_no_pg
async def test_accept_skips_a_month_that_has_passed(db, workspace, user):
    st = await _stages(db, workspace, ["Думают"])
    lead = await _lead(db, workspace, st, st["Думают"], "Просрочен", None, None, user)
    sug = await _suggestion(db, workspace, lead, amount=1234, close_month=_prev_month())

    assert await sug_svc.decide(
        db, workspace_id=workspace.id, suggestion_id=sug.id, user_id=user.id, accept=True
    ) == lead.id

    await db.refresh(lead)
    assert float(lead.deal_amount) == 1234.0
    assert lead.expected_close_month is None


@skip_no_pg
@pytest.mark.parametrize("gone", ["archived", "rejected"])
async def test_accept_leaves_archived_and_rejected_leads_alone(db, workspace, user, gone):
    st = await _stages(db, workspace, ["Думают"])
    lead = await _lead(db, workspace, st, st["Думают"], "Нет его", None, None, user)
    if gone == "archived":
        lead.archived_at = datetime.now(timezone.utc)
    else:
        lead.assignment_status = "deleted"
    sug = await _suggestion(db, workspace, lead, amount=1234, close_month=_next_month())

    assert await sug_svc.decide(
        db, workspace_id=workspace.id, suggestion_id=sug.id, user_id=user.id, accept=True
    ) is None

    await db.refresh(lead)
    await db.refresh(sug)
    assert lead.deal_amount is None and lead.expected_close_month is None
    assert sug.status == "pending"


@skip_no_pg
async def test_budget_hides_quantity_when_the_deal_has_several_items(db, workspace, user):
    st = await _stages(db, workspace, ["Думают"])
    two = [{"equipment": "S100", "quantity": None}, {"equipment": "S400", "quantity": None}]
    many = await _lead(db, workspace, st, st["Думают"], "Две позиции", None, None, user,
                       deal_items=two)
    only_qty = await _lead(db, workspace, st, st["Думают"], "Две, только штуки", None, None, user,
                           deal_items=two)
    one = await _lead(db, workspace, st, st["Думают"], "Одна позиция", None, None, user,
                      deal_items=[{"equipment": "S100", "quantity": None}])
    await _suggestion(db, workspace, many, amount=500, quantity=3)
    await _suggestion(db, workspace, only_qty, quantity=3)
    await _suggestion(db, workspace, one, quantity=4)

    out = await budget_svc.company_budget(db, workspace_id=workspace.id)

    shown = {s["company_name"]: s for s in out["suggestions"]}
    assert set(shown) == {"Две позиции", "Одна позиция"}  # «только штуки» предложить нечего
    assert shown["Две позиции"]["quantity"] is None and shown["Две позиции"]["amount"] == 500
    assert shown["Одна позиция"]["quantity"] == 4
    assert out["suggestions_total"] == 2


# ── BUG-39: пустые комментарии не занимают очередь «Голоса клиентов» ───────────

@skip_no_pg
async def test_blank_comments_do_not_starve_the_queue(db, workspace, user):
    lead = await _plain_lead(db, workspace, user)
    for i in range(70):  # старше настоящего — раньше занимали все 60 мест
        await _comment(db, lead, user, "  \n\t " if i % 2 else "", days_ago=5)
    real = await _comment(db, lead, user, "Дорого, думают", days_ago=1)

    out = await voice_svc.pending_comments(db, workspace_id=workspace.id, limit=60)

    assert [c["activity_id"] for c in out] == [real.id]


@skip_no_pg
async def test_voice_pending_skips_blank_and_given_up_comments(db, workspace, user):
    lead = await _plain_lead(db, workspace, user)
    await _comment(db, lead, user, "   ", days_ago=1)
    waiting = await _comment(db, lead, user, "ещё не размечен", days_ago=1)
    retry = await _comment(db, lead, user, "упал один раз", days_ago=1)
    gave_up = await _comment(db, lead, user, "упал три раза", days_ago=1)
    done = await _comment(db, lead, user, "размечен", days_ago=1)
    db.add_all([
        CommentInsightScan(activity_id=retry.id, workspace_id=workspace.id,
                           status="failed", attempts=1),
        CommentInsightScan(activity_id=gave_up.id, workspace_id=workspace.id,
                           status="failed", attempts=voice_svc.MAX_ATTEMPTS),
        CommentInsightScan(activity_id=done.id, workspace_id=workspace.id,
                           status="done", attempts=1),
    ])
    await db.flush()

    v = await voice_svc.voice(db, workspace_id=workspace.id, period="week")

    assert v["comments_total"] == 4  # пустой не считается
    assert v["comments_pending"] == 2  # waiting + retry
    assert {c["activity_id"] for c in await voice_svc.pending_comments(db, workspace_id=workspace.id)} \
        == {waiting.id, retry.id}


# ── BUG-40: пустая сводка не затирает прошлую; период проверяется ──────────────

def _digest(lead_id, text_, days=5):
    now = datetime.now(timezone.utc)
    return DigestIn(
        period_from=now - timedelta(days=days), period_to=now,
        sections=[{"key": "progress", "items": [{"text": text_, "lead_ids": [lead_id]}]}],
    )


@skip_no_pg
async def test_all_dropped_digest_keeps_the_previous_one(db, workspace, user):
    import uuid

    lead = await _plain_lead(db, workspace, user, name="Винегрет")
    await _comment(db, lead, user, "в марте берут 4 AeroMilk", days_ago=1)
    assert await dg.store_digest(
        db, workspace_id=workspace.id, payload=_digest(lead.id, "берут 4 AeroMilk")
    ) == {"accepted": 1, "dropped": 0}

    # ИИ вернул строку про несуществующий лид: ни одна строка не прошла
    res = await dg.store_digest(
        db, workspace_id=workspace.id, payload=_digest(uuid.uuid4(), "кто-то купил")
    )

    assert res == {"accepted": 0, "dropped": 1}
    rows = (await db.execute(CommentDigest.__table__.select())).all()
    assert len(rows) == 1
    card = await dg.company_digest(db, workspace_id=workspace.id)
    assert card["digest"]["sections"][0]["items"][0]["text"] == "берут 4 AeroMilk"


@skip_no_pg
async def test_quiet_period_still_stores_an_empty_digest(db, workspace, user):
    await _plain_lead(db, workspace, user)  # комментариев за период нет

    now = datetime.now(timezone.utc)
    res = await dg.store_digest(db, workspace_id=workspace.id, payload=DigestIn(
        period_from=now - timedelta(days=5), period_to=now, sections=[]))

    assert res == {"accepted": 0, "dropped": 0}
    assert len((await db.execute(CommentDigest.__table__.select())).all()) == 1


@skip_no_pg
@pytest.mark.parametrize("days", [0, -1, 32])
async def test_digest_period_must_be_sane(db, workspace, user, days):
    lead = await _plain_lead(db, workspace, user)
    with pytest.raises(ValueError):
        await dg.store_digest(db, workspace_id=workspace.id, payload=_digest(lead.id, "x", days))
    assert (await db.execute(CommentDigest.__table__.select())).all() == []


# ── BUG-40: одна кривая подсказка не роняет всю ночную пачку ───────────────────

async def _worker_post(db, workspace, path, body):
    from app.db import get_db
    from app.external import keys
    from app.external.models import ServiceApiKey
    from app.main import app

    token, key_hash = keys.generate_key()
    db.add(ServiceApiKey(workspace_id=workspace.id, name="voice", key_hash=key_hash,
                         scopes=["write:insights"]))
    await db.flush()
    app.dependency_overrides[get_db] = lambda: db
    # Роутер делает commit, а фикстура `db` откатывает тест: настоящий commit
    # оставил бы строки в базе для следующих тестов.
    commit, db.commit = db.commit, db.flush
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as cl:
            return await cl.post(path, json=body, headers={"Authorization": f"Bearer {token}"})
    finally:
        db.commit = commit
        app.dependency_overrides.clear()


@skip_no_pg
async def test_one_malformed_suggestion_does_not_drop_the_batch(db, workspace, user):
    st = await _stages(db, workspace, ["Думают"])
    good = await _lead(db, workspace, st, st["Думают"], "Хорошая", None, None, user)
    bad = await _lead(db, workspace, st, st["Думают"], "Кривая", None, None, user)
    await _lead_comment(db, good, user, "берут на 1,9 млн")
    await _lead_comment(db, bad, user, "подпишут в марте")
    month = _next_month()

    resp = await _worker_post(db, workspace, "/worker/v1/insights/budget-suggestions", {"items": [
        {"lead_id": str(bad.id), "close_month": f"{month:%Y-%m}", "quote": "подпишут в марте"},
        {"lead_id": str(good.id), "amount": 1_900_000, "quote": "берут на 1,9 млн"},
        {"lead_id": "не uuid", "amount": "много", "quote": None},
    ]})

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"stored": 1, "dropped": 2}
    [sug] = (await db.execute(BudgetSuggestion.__table__.select())).all()
    assert sug.lead_id == good.id and float(sug.amount) == 1_900_000


@skip_no_pg
async def test_digest_with_a_bad_period_is_a_400(db, workspace, user):
    now = datetime.now(timezone.utc)
    resp = await _worker_post(db, workspace, "/worker/v1/insights/digest", {
        "period_from": now.isoformat(), "period_to": (now - timedelta(days=1)).isoformat(),
        "sections": [],
    })
    assert resp.status_code == 400, resp.text
