"""«Метка с сайта» у источника лида: lead_sources.utm_key.

A web-form submission whose utm_source equals the key gets that source.
Nullable column + partial unique index; existing rows stay NULL.

Revision ID: 0067_lead_source_utm_key
Revises: 0066_lead_participants
Create Date: 2026-11-30
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0067_lead_source_utm_key"
down_revision: Union[str, None] = "0066_lead_participants"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("lead_sources", sa.Column("utm_key", sa.String(length=120), nullable=True))
    op.create_index(
        "uq_lead_sources_ws_utm_key",
        "lead_sources",
        ["workspace_id", "utm_key"],
        unique=True,
        postgresql_where=sa.text("utm_key IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_lead_sources_ws_utm_key", table_name="lead_sources")
    op.drop_column("lead_sources", "utm_key")
