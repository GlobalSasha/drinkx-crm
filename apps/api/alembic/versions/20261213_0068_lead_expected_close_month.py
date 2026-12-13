"""Ожидаемый месяц сделки: leads.expected_close_month.

Nullable DATE, всегда 1-е число месяца. Существующие строки остаются NULL.

Revision ID: 0068_lead_expected_close_month
Revises: 0067_lead_source_utm_key
Create Date: 2026-12-13
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0068_lead_expected_close_month"
down_revision: Union[str, None] = "0067_lead_source_utm_key"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("leads", sa.Column("expected_close_month", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("leads", "expected_close_month")
