"""Папка клиента на Google Диске.

`leads.drive_folder_id` — какая папка привязана, рядом — кто и когда привязал.
`drive_items` — копия сведений о файлах (название, размер, дата, ссылка);
сами файлы остаются на Диске.

Revision ID: 0076_drive_folders
Revises: 0075_import_job_progress_at
Create Date: 2026-12-23
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0076_drive_folders"
down_revision: Union[str, None] = "0075_import_job_progress_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "drive_items",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("parent_id", sa.String(128), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=True),
        sa.Column("modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modified_by", sa.Text(), nullable=True),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_drive_items_parent_id", "drive_items", ["parent_id"])

    op.add_column("leads", sa.Column("drive_folder_id", sa.String(128), nullable=True))
    op.add_column(
        "leads", sa.Column("drive_linked_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "leads",
        sa.Column(
            "drive_linked_by",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index("ix_leads_drive_folder_id", "leads", ["drive_folder_id"])


def downgrade() -> None:
    op.drop_index("ix_leads_drive_folder_id", table_name="leads")
    op.drop_column("leads", "drive_linked_by")
    op.drop_column("leads", "drive_linked_at")
    op.drop_column("leads", "drive_folder_id")
    op.drop_index("ix_drive_items_parent_id", table_name="drive_items")
    op.drop_table("drive_items")
