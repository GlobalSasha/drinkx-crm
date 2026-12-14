"""Позиции поставки у лида: leads.deal_items.

Раньше у лида было одно «Оборудование» (deal_equipment) и одно
«Количество» (deal_quantity). Теперь — список позиций
[{"equipment": ..., "quantity": ...}]. Старая пара переносится одной
позицией, ничего не теряется. Старые колонки остаются сводкой;
deal_equipment расширяется до text, чтобы сводка нескольких позиций
не обрезалась (varchar → text в Postgres без перезаписи таблицы).

Revision ID: 0070_lead_deal_items
Revises: 0069_budget_suggestions
Create Date: 2026-12-14
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0070_lead_deal_items"
down_revision: Union[str, None] = "0069_budget_suggestions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "leads",
        sa.Column(
            "deal_items",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.alter_column(
        "leads", "deal_equipment",
        type_=sa.Text(), existing_type=sa.String(50), existing_nullable=True,
    )
    # Старое оборудование + старое количество = одна позиция.
    # Пустая строка оборудования считается «нет», количество 0 — тоже.
    op.execute(BACKFILL_SQL)


# Отдельной константой — тест гоняет ровно этот запрос на тестовой базе.
BACKFILL_SQL = """
        UPDATE leads
        SET deal_items = jsonb_build_array(jsonb_build_object(
              'equipment', NULLIF(btrim(deal_equipment), ''),
              'quantity',  NULLIF(deal_quantity, 0)
            ))
        WHERE NULLIF(btrim(deal_equipment), '') IS NOT NULL
           OR NULLIF(deal_quantity, 0) IS NOT NULL
"""


def downgrade() -> None:
    # Сводка в старых колонках уже лежит, её и оставляем; обрезаем до 50.
    # Только длинные строки — без WHERE переписывалась бы вся таблица.
    op.execute(
        "UPDATE leads SET deal_equipment = left(deal_equipment, 50) "
        "WHERE length(deal_equipment) > 50"
    )
    op.alter_column(
        "leads", "deal_equipment",
        type_=sa.String(50), existing_type=sa.Text(), existing_nullable=True,
    )
    op.drop_column("leads", "deal_items")
