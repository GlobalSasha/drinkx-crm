"""Позиции поставки у лида: какое оборудование и сколько штук.

Источник правды — `leads.deal_items`, список словарей
`{"equipment": str | None, "quantity": int | None}`.

Старые поля `deal_equipment` и `deal_quantity` остаются сводкой для тех,
кто читает их по-прежнему (внешний API, /today, команда, ИИ-подсказки):
оборудование через запятую и общее число штук. Пишет их только
`set_deal_items`, руками их не трогаем.
"""
from __future__ import annotations

from typing import Any

MAX_ITEMS = 20
MAX_EQUIPMENT_LEN = 50
MAX_QUANTITY = 100_000  # та же граница, что у DealItem.quantity в схемах


def normalize_items(raw: list[Any] | None) -> list[dict]:
    """Чистит список: обрезает пробелы, пустое оборудование → None,
    выкидывает строки, где нет ни оборудования, ни количества."""
    items: list[dict] = []
    for it in raw or []:
        if isinstance(it, dict):
            equipment, quantity = it.get("equipment"), it.get("quantity")
        else:  # pydantic-модель
            equipment, quantity = getattr(it, "equipment", None), getattr(it, "quantity", None)
        equipment = (equipment or "").strip()[:MAX_EQUIPMENT_LEN] or None
        quantity = int(quantity) if quantity else None
        # Число вне границ не пишем вовсе: `LeadOut` проверяет позиции на
        # чтении, и одна такая запись ломала карточку навсегда (BUG-20).
        if quantity is not None and not 0 < quantity <= MAX_QUANTITY:
            quantity = None
        if equipment is None and quantity is None:
            continue
        items.append({"equipment": equipment, "quantity": quantity})
    return items[:MAX_ITEMS]


def summary(items: list[dict]) -> tuple[str | None, int | None]:
    """(оборудование через запятую, сумма штук) для старых полей."""
    names = [it["equipment"] for it in items if it.get("equipment")]
    qtys = [it["quantity"] for it in items if it.get("quantity")]
    return (", ".join(names) or None, sum(qtys) if qtys else None)


def set_deal_items(lead: Any, raw: list[Any] | None) -> None:
    """Записывает позиции и пересчитывает сводные поля."""
    items = normalize_items(raw)
    lead.deal_items = items
    lead.deal_equipment, lead.deal_quantity = summary(items)


def items_from_legacy(equipment: str | None, quantity: int | None) -> list[dict]:
    """Одна позиция из старой пары полей — для старых клиентов API."""
    return normalize_items([{"equipment": equipment, "quantity": quantity}])
