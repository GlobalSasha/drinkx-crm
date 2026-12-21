"""Отключение сотрудников вместо удаления.

`users.deactivated_at`: пусто — сотрудник работает; дата — доступ
отключён. Строка сотрудника остаётся, поэтому его имя не пропадает из
истории (комментарии, звонки, задачи, журнал). Раньше удаление стирало
автора у всех его записей, и лента показывала «Менеджер».

Revision ID: 0073_user_deactivated_at
Revises: 0072_hot_query_indexes
Create Date: 2026-12-21
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0073_user_deactivated_at"
down_revision: Union[str, None] = "0072_hot_query_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("users", "deactivated_at")
