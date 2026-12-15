"""Позиции поставки у лида: какое оборудование и сколько штук.

Источник правды — `leads.deal_items`, список словарей
`{"equipment": str | None, "quantity": int | None}` и, если задана,
`"amount": float` — сумма позиции в рублях, вводится руками (15.12.2026).
Когда хоть у одной позиции есть сумма, `deal_amount` лида — их сложение:
его пересчитывает `set_deal_items`. Без сумм `deal_amount` остаётся ручным.

Старые поля `deal_equipment` и `deal_quantity` остаются сводкой для тех,
кто читает их по-прежнему (внешний API, /today, команда, ИИ-подсказки):
оборудование через запятую и общее число штук. Пишет их только
`set_deal_items`, руками их не трогаем.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

MAX_ITEMS = 20
MAX_EQUIPMENT_LEN = 50
MAX_QUANTITY = 100_000  # та же граница, что у DealItem.quantity в схемах
MAX_AMOUNT = Decimal("9999999999.99")  # колонка deal_amount — Numeric(12, 2)


def _amount(value: Any) -> float | None:
    """Сумма позиции: положительное число в границах колонки, иначе None."""
    if value is None or value == "":
        return None
    try:
        dec = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    if not dec.is_finite() or not 0 < dec <= MAX_AMOUNT:
        return None
    return float(dec)


def normalize_items(raw: list[Any] | None) -> list[dict]:
    """Чистит список: обрезает пробелы, пустое оборудование → None,
    выкидывает строки, где нет ни оборудования, ни количества."""
    items: list[dict] = []
    for it in raw or []:
        if isinstance(it, dict):
            equipment, quantity = it.get("equipment"), it.get("quantity")
            amount = it.get("amount")
        else:  # pydantic-модель
            equipment, quantity = getattr(it, "equipment", None), getattr(it, "quantity", None)
            amount = getattr(it, "amount", None)
        equipment = (equipment or "").strip()[:MAX_EQUIPMENT_LEN] or None
        quantity = int(quantity) if quantity else None
        # Число вне границ не пишем вовсе: `LeadOut` проверяет позиции на
        # чтении, и одна такая запись ломала карточку навсегда (BUG-20).
        if quantity is not None and not 0 < quantity <= MAX_QUANTITY:
            quantity = None
        amount = _amount(amount)
        if equipment is None and quantity is None and amount is None:
            continue
        item: dict = {"equipment": equipment, "quantity": quantity}
        if amount is not None:
            item["amount"] = amount
        items.append(item)
    return items[:MAX_ITEMS]


def summary(items: list[dict]) -> tuple[str | None, int | None]:
    """(оборудование через запятую, сумма штук) для старых полей."""
    names = [it["equipment"] for it in items if it.get("equipment")]
    qtys = [it["quantity"] for it in items if it.get("quantity")]
    return (", ".join(names) or None, sum(qtys) if qtys else None)


def items_total(items: list[dict] | None) -> Decimal | None:
    """Сложение сумм позиций; None, если ни у одной суммы нет."""
    amounts = [Decimal(str(it["amount"])) for it in items or [] if it.get("amount")]
    return min(sum(amounts), MAX_AMOUNT) if amounts else None


def set_deal_items(lead: Any, raw: list[Any] | None) -> None:
    """Записывает позиции и пересчитывает сводные поля.

    Есть суммы у позиций — `deal_amount` становится их сложением. Нет —
    `deal_amount` не трогаем: его по-прежнему вводят руками."""
    items = normalize_items(raw)
    lead.deal_items = items
    lead.deal_equipment, lead.deal_quantity = summary(items)
    total = items_total(items)
    if total is not None:
        lead.deal_amount = total


def items_from_legacy(
    equipment: str | None, quantity: int | None, amount: Any = None
) -> list[dict]:
    """Одна позиция из старой пары полей — для старых клиентов API.
    `amount` — сумма, что уже была у этой позиции: её не теряем."""
    return normalize_items(
        [{"equipment": equipment, "quantity": quantity, "amount": amount}]
    )
