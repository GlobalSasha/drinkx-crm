"""Позиции поставки у лида: несколько единиц оборудования, у каждой своё
количество.

Закреплено: список сохраняется и читается после перезагрузки, старые поля
`deal_equipment` / `deal_quantity` становятся сводкой по позициям, старая пара
по-прежнему правит единственную позицию, а миграция переносит старые значения
одной позицией и ничего не теряет.
"""
from __future__ import annotations

import importlib.util
import pathlib

import pytest
from sqlalchemy import text

import app.main  # noqa: F401  — настраивает мапперы SQLAlchemy
from app.leads.deal_items import normalize_items, summary
from tests.conftest import POSTGRES_AVAILABLE
from tests.test_lead_deal_brand import _admin, _lead, _request

skip_no_pg = pytest.mark.skipif(not POSTGRES_AVAILABLE, reason="requires PostgreSQL")


def test_normalize_drops_empty_rows_and_trims():
    items = normalize_items([
        {"equipment": "  S400 ", "quantity": 2},
        {"equipment": "", "quantity": None},
        {"equipment": None, "quantity": 3},
        {"equipment": "S100", "quantity": 0},
    ])
    assert items == [
        {"equipment": "S400", "quantity": 2},
        {"equipment": None, "quantity": 3},
        {"equipment": "S100", "quantity": None},
    ]


def test_summary_joins_equipment_and_sums_quantity():
    assert summary([
        {"equipment": "S400", "quantity": 2},
        {"equipment": "S100", "quantity": 1},
    ]) == ("S400, S100", 3)
    assert summary([]) == (None, None)


@skip_no_pg
@pytest.mark.asyncio
async def test_two_items_saved_and_reread(db, workspace):
    actor = await _admin(db, workspace.id)
    lead = await _lead(db, workspace.id)
    body = {"deal_items": [
        {"equipment": "S400", "quantity": 2},
        {"equipment": "S100", "quantity": 1},
    ]}
    r = await _request(db, actor, "PATCH", f"/leads/{lead.id}/deal", json=body)
    assert r.status_code == 200, r.text

    reread = (await _request(db, actor, "GET", f"/leads/{lead.id}")).json()
    # Сумма позиции не задана — в ответе она null (поле с 15.12.2026).
    assert reread["deal_items"] == [{**i, "amount": None} for i in body["deal_items"]]
    assert reread["deal_equipment"] == "S400, S100"
    assert reread["deal_quantity"] == 3

    # Пустой список очищает всё.
    r = await _request(db, actor, "PATCH", f"/leads/{lead.id}/deal", json={"deal_items": []})
    assert r.json()["deal_items"] == []
    assert r.json()["deal_equipment"] is None
    assert r.json()["deal_quantity"] is None


@skip_no_pg
@pytest.mark.asyncio
async def test_legacy_pair_edits_single_item_and_refuses_on_many(db, workspace):
    actor = await _admin(db, workspace.id)
    lead = await _lead(db, workspace.id)
    path = f"/leads/{lead.id}/deal"

    r = await _request(db, actor, "PATCH", path, json={"deal_equipment": "S400"})
    r = await _request(db, actor, "PATCH", path, json={"deal_quantity": 4})
    assert r.json()["deal_items"] == [{"equipment": "S400", "quantity": 4, "amount": None}]

    await _request(db, actor, "PATCH", path, json={"deal_items": [
        {"equipment": "S400", "quantity": 1}, {"equipment": "S100", "quantity": 1},
    ]})
    r = await _request(db, actor, "PATCH", path, json={"deal_quantity": 9})
    assert r.status_code == 409
    reread = (await _request(db, actor, "GET", f"/leads/{lead.id}")).json()
    assert len(reread["deal_items"]) == 2


@skip_no_pg
@pytest.mark.asyncio
async def test_too_long_equipment_rejected(db, workspace):
    actor = await _admin(db, workspace.id)
    lead = await _lead(db, workspace.id)
    r = await _request(db, actor, "PATCH", f"/leads/{lead.id}/deal", json={
        "deal_items": [{"equipment": "x" * 51, "quantity": 1}],
    })
    assert r.status_code == 422


def _backfill_sql() -> str:
    path = pathlib.Path(__file__).parents[1] / "alembic/versions/20261214_0070_lead_deal_items.py"
    spec = importlib.util.spec_from_file_location("m0070", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.BACKFILL_SQL


@skip_no_pg
@pytest.mark.asyncio
async def test_migration_backfill_keeps_old_values(db, workspace):
    both = await _lead(db, workspace.id, deal_equipment="S400", deal_quantity=2)
    only_qty = await _lead(db, workspace.id, deal_quantity=5)
    only_eq = await _lead(db, workspace.id, deal_equipment=" S100 ")
    empty = await _lead(db, workspace.id, deal_equipment="", deal_quantity=0)
    nothing = await _lead(db, workspace.id)

    ids = [both.id, only_qty.id, only_eq.id, empty.id, nothing.id]
    await db.execute(
        text("UPDATE leads SET deal_items = '[]' WHERE id = ANY(:ids)"), {"ids": ids}
    )
    await db.execute(text(_backfill_sql()))
    rows = dict((await db.execute(
        text("SELECT id, deal_items::text FROM leads WHERE id = ANY(:ids)"), {"ids": ids}
    )).all())
    import json

    got = {k: json.loads(v) for k, v in rows.items()}
    assert got[both.id] == [{"equipment": "S400", "quantity": 2}]
    assert got[only_qty.id] == [{"equipment": None, "quantity": 5}]
    assert got[only_eq.id] == [{"equipment": "S100", "quantity": None}]
    assert got[empty.id] == []
    assert got[nothing.id] == []


# ── Суммы позиций (15.12.2026) ─────────────────────────────────────────────


def test_amount_kept_only_when_positive_and_total_is_their_sum():
    from decimal import Decimal

    from app.leads.deal_items import items_total

    items = normalize_items([
        {"equipment": "S400", "quantity": 2, "amount": "1 000".replace(" ", "")},
        {"equipment": "AeroMilk", "quantity": 3, "amount": 250.5},
        {"equipment": "S100", "quantity": 1, "amount": 0},
        {"equipment": None, "quantity": None, "amount": -5},
    ])
    assert items == [
        {"equipment": "S400", "quantity": 2, "amount": 1000.0},
        {"equipment": "AeroMilk", "quantity": 3, "amount": 250.5},
        {"equipment": "S100", "quantity": 1},
    ]
    assert items_total(items) == Decimal("1250.5")
    assert items_total([{"equipment": "S400", "quantity": 1}]) is None


@skip_no_pg
@pytest.mark.asyncio
async def test_item_amounts_set_deal_amount_and_block_manual_total(db, workspace):
    actor = await _admin(db, workspace.id)
    lead = await _lead(db, workspace.id)
    path = f"/leads/{lead.id}/deal"

    # Без сумм у позиций общая сумма — ручная, как раньше.
    r = await _request(db, actor, "PATCH", path, json={"deal_amount": "700"})
    assert r.status_code == 200, r.text
    r = await _request(db, actor, "PATCH", path, json={"deal_items": [
        {"equipment": "S400", "quantity": 2},
    ]})
    assert float(r.json()["deal_amount"]) == 700

    # С суммами — общая сумма их сложение.
    r = await _request(db, actor, "PATCH", path, json={"deal_items": [
        {"equipment": "S400", "quantity": 2, "amount": 1000000},
        {"equipment": "AeroMilk", "quantity": 3, "amount": 450000},
    ]})
    assert r.status_code == 200, r.text
    assert float(r.json()["deal_amount"]) == 1450000
    reread = (await _request(db, actor, "GET", f"/leads/{lead.id}")).json()
    assert [i["amount"] for i in reread["deal_items"]] == [1000000, 450000]

    # Руками общую сумму уже не поправить — только через позиции.
    r = await _request(db, actor, "PATCH", path, json={"deal_amount": "5"})
    assert r.status_code == 409, r.text

    # Старая пара полей правит количество, но сумму позиции не теряет.
    r = await _request(db, actor, "PATCH", path, json={"deal_items": [
        {"equipment": "S400", "quantity": 2, "amount": 1000000},
    ]})
    r = await _request(db, actor, "PATCH", path, json={"deal_quantity": 4})
    assert r.status_code == 200, r.text
    assert r.json()["deal_items"][0]["amount"] == 1000000
    assert float(r.json()["deal_amount"]) == 1000000
