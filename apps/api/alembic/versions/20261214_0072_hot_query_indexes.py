"""Индексы под частые запросы и внешние ключи без индекса.

- comment_insight_scans (workspace_id, scanned_at): «когда последний раз
  смотрели комментарии» — ORDER BY scanned_at DESC по рабочему пространству.
  Обычный b-tree читается и в обратную сторону, DESC в индексе не нужен.
- budget_suggestions (lead_id, status, created_at): предложения бюджета по лиду.
- comment_insights (lead_id): внешний ключ на leads; без индекса удаление
  лида перебирает всю таблицу.
- activities (workspace_id) WHERE lead_id IS NULL: задачи без лида.

CONCURRENTLY — чтобы не блокировать запись на время постройки: контейнер
API стартует через `alembic upgrade head`. IF NOT EXISTS — повторный запуск
после прерванной постройки не падает.

Revision ID: 0072_hot_query_indexes
Revises: 0071_budget_suggestion_quote_at
Create Date: 2026-12-14
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0072_hot_query_indexes"
down_revision: Union[str, None] = "0071_budget_suggestion_quote_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEXES = (
    ("ix_comment_insight_scans_ws_scanned", "comment_insight_scans (workspace_id, scanned_at)"),
    ("ix_budget_suggestions_lead_status", "budget_suggestions (lead_id, status, created_at)"),
    ("ix_comment_insights_lead_id", "comment_insights (lead_id)"),
    ("ix_activities_standalone_ws", "activities (workspace_id) WHERE lead_id IS NULL"),
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for name, target in INDEXES:
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {target}")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name, _ in INDEXES:
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
