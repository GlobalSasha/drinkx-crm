"""Участники лида: второй менеджер видит карточку рядом с ответственным.

New table only, nothing existing changes.

Revision ID: 0066_lead_participants
Revises: 0065_comment_digests
Create Date: 2026-11-30
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0066_lead_participants"
down_revision: Union[str, None] = "0065_comment_digests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "lead_participants",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "lead_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "added_by", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            server_default=sa.text("now()"), nullable=False,
        ),
        sa.UniqueConstraint("lead_id", "user_id", name="uq_lead_participants_lead_user"),
    )
    op.create_index("ix_lead_participants_user", "lead_participants", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_lead_participants_user", table_name="lead_participants")
    op.drop_table("lead_participants")
