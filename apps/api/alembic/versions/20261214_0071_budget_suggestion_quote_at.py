"""AI-подсказки по бюджету: когда написан комментарий с цитатой.

Одна новая колонка. Уже лежащим подсказкам дата подбирается по комментарию
с той же цитатой; не нашлась — пусто, интерфейс дату тогда не показывает.

Revision ID: 0071_budget_suggestion_quote_at
Revises: 0070_lead_deal_items
Create Date: 2026-12-14
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0071_budget_suggestion_quote_at"
down_revision: Union[str, None] = "0070_lead_deal_items"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "budget_suggestions",
        sa.Column("quote_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Уже лежащим подсказкам — дата самого свежего комментария, где есть
    # цитата (пробелы и регистр не важны). Не нашлась — остаётся пусто.
    op.execute(
        """
        UPDATE budget_suggestions s SET quote_at = (
            SELECT max(a.created_at) FROM activities a
            WHERE a.lead_id = s.lead_id AND a.type = 'comment'
              AND position(
                    lower(regexp_replace(s.quote, '\\s+', ' ', 'g'))
                    IN lower(regexp_replace(COALESCE(NULLIF(a.body, ''), a.payload_json->>'text', ''), '\\s+', ' ', 'g'))
                  ) > 0
        )
        """
    )


def downgrade() -> None:
    op.drop_column("budget_suggestions", "quote_at")
