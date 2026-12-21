"""«Это разные клиенты»: пары лидов, которые не дубли.

Подсветка дублей в воронке находит похожие лиды по сайту, телефону, ИНН,
почте и названию. Если человек решил, что это разные клиенты, пара
запоминается здесь и больше не подсвечивается.

Revision ID: 0074_lead_duplicate_dismissals
Revises: 0073_user_deactivated_at
Create Date: 2026-12-21
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0074_lead_duplicate_dismissals"
down_revision: Union[str, None] = "0073_user_deactivated_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "lead_duplicate_dismissals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "lead_low_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "lead_high_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("leads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dismissed_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "lead_low_id", "lead_high_id", name="uq_lead_duplicate_dismissals_pair"
        ),
    )
    op.create_index(
        "ix_lead_duplicate_dismissals_workspace",
        "lead_duplicate_dismissals",
        ["workspace_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_lead_duplicate_dismissals_workspace", table_name="lead_duplicate_dismissals"
    )
    op.drop_table("lead_duplicate_dismissals")
