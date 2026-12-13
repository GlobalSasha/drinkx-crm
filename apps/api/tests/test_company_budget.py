"""Потенциальный бюджет для /today руководителя — DB-backed."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from tests.conftest import POSTGRES_AVAILABLE

# Trigger ORM mapper configuration (Lead string-referenced relationships).
from app.activity.models import Activity  # noqa: F401
from app.followups.models import Followup  # noqa: F401
from app.presence.models import PresenceMinute  # noqa: F401

from app.company import budget as budget_svc

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires Postgres")


async def _stages(db, workspace, names, **flags):
    from app.pipelines.models import Pipeline, Stage

    p = Pipeline(workspace_id=workspace.id, name="Sales", type="sales", position=0)
    db.add(p)
    await db.flush()
    out = {}
    for i, name in enumerate(names):
        s = Stage(pipeline_id=p.id, name=name, position=i, color="#ccc", rot_days=14)
        db.add(s)
        out[name] = s
    won = Stage(pipeline_id=p.id, name="Договор подписан", position=90, color="#ccc",
                rot_days=14, is_won=True)
    lost = Stage(pipeline_id=p.id, name="Проиграно (оплата)", position=91, color="#ccc",
                 rot_days=14, is_lost=True)
    db.add_all([won, lost])
    await db.flush()
    out["__pipeline"] = p
    out["__won"] = won
    out["__lost"] = lost
    return out


async def _lead(db, workspace, stages, stage, name, amount=None, month=None, user=None, **kw):
    from app.leads.models import Lead

    lead = Lead(
        workspace_id=workspace.id,
        company_name=name,
        pipeline_id=stages["__pipeline"].id,
        stage_id=stage.id,
        assignment_status="assigned" if user else "pool",
        assigned_to=user.id if user else None,
        deal_amount=amount,
        expected_close_month=month,
        **kw,
    )
    db.add(lead)
    await db.flush()
    return lead


@skip_no_pg
@pytest.mark.asyncio
async def test_budget_tiers_months_and_gaps(db, workspace, user):
    st = await _stages(
        db,
        workspace,
        ["Договор_счет_оплата", "Пилотный проект", "Думают", "Первый контакт"],
    )
    m1, m2 = date(2027, 1, 1), date(2027, 2, 1)

    await _lead(db, workspace, st, st["Договор_счет_оплата"], "C1", 1000, m1, user)
    await _lead(db, workspace, st, st["Пилотный проект"], "P1", 500, m1, user)
    await _lead(db, workspace, st, st["Пилотный проект"], "P2", 200, m2)
    await _lead(db, workspace, st, st["Думают"], "T1", 50, None)
    await _lead(db, workspace, st, st["Думают"], "T2", None, m2, user)
    # игнорируются: чужой этап, won, lost, архив, удалён
    await _lead(db, workspace, st, st["Первый контакт"], "Ignored", 9999, m1)
    await _lead(db, workspace, st, st["__won"], "Won", 9999, m1)
    await _lead(db, workspace, st, st["__lost"], "Lost", 9999, m1)
    now = datetime.now(timezone.utc)
    await _lead(db, workspace, st, st["Думают"], "Arch", 9999, m1, archived_at=now)
    await _lead(db, workspace, st, st["Думают"], "Del", 9999, m1, deleted_at=now)

    out = await budget_svc.company_budget(db, workspace_id=workspace.id)

    assert [t["key"] for t in out["tiers"]] == ["contract", "close", "thinking"]
    contract, close, thinking = out["tiers"]
    assert (contract["deals"], contract["with_amount"], contract["amount"]) == (1, 1, 1000.0)
    assert (close["deals"], close["with_amount"], close["amount"]) == (2, 2, 700.0)
    assert (thinking["deals"], thinking["with_amount"], thinking["amount"]) == (2, 1, 50.0)
    assert out["total_amount"] == 1750.0

    assert out["months"] == [
        {"month": m1, "contract": 1000.0, "close": 500.0, "thinking": 0.0},
        {"month": m2, "contract": 0.0, "close": 200.0, "thinking": 0.0},
        {"month": None, "contract": 0.0, "close": 0.0, "thinking": 50.0},
    ]

    # пробелы: P2 (нет менеджера, есть сумма и месяц → не пробел), T1 (нет месяца), T2 (нет суммы)
    assert out["gaps_total"] == 2
    assert [g["company_name"] for g in out["gaps"]] == ["T1", "T2"] or [
        g["company_name"] for g in out["gaps"]
    ] == ["T2", "T1"]
    t2 = next(g for g in out["gaps"] if g["company_name"] == "T2")
    assert t2["tier"] == "thinking"
    assert t2["has_amount"] is False and t2["has_month"] is True
    assert t2["manager_name"] == user.name
    t1 = next(g for g in out["gaps"] if g["company_name"] == "T1")
    assert t1["has_amount"] is True and t1["has_month"] is False
    assert t1["manager_name"] is None


@skip_no_pg
@pytest.mark.asyncio
async def test_budget_empty_workspace_returns_zero_tiers(db, workspace):
    out = await budget_svc.company_budget(db, workspace_id=workspace.id)
    assert [t["key"] for t in out["tiers"]] == ["contract", "close", "thinking"]
    assert all(t["deals"] == 0 and t["amount"] == 0.0 for t in out["tiers"])
    assert out["total_amount"] == 0.0
    assert out["months"] == []
    assert out["gaps"] == [] and out["gaps_total"] == 0


@skip_no_pg
@pytest.mark.asyncio
async def test_budget_first_matching_tier_wins_and_case_insensitive(db, workspace):
    st = await _stages(db, workspace, ["СЧЁТ на оплату", "Коммерческое предложение"])
    await _lead(db, workspace, st, st["СЧЁТ на оплату"], "A", 10, date(2027, 1, 1))
    await _lead(db, workspace, st, st["Коммерческое предложение"], "B", 20, date(2027, 1, 1))
    out = await budget_svc.company_budget(db, workspace_id=workspace.id)
    assert out["tiers"][0]["amount"] == 10.0
    assert out["tiers"][1]["amount"] == 20.0
