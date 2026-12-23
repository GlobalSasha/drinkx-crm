"""Когда импорт последний раз продвинулся.

`import_jobs.progress_at` ставится при запуске и вместе с каждой
обработанной строкой. По нему сторож отличает идущий импорт от
прерванного: раньше задание, чей worker умер, оставалось `running` навсегда.

Revision ID: 0075_import_job_progress_at
Revises: 0074_lead_duplicate_dismissals
Create Date: 2026-12-23
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0075_import_job_progress_at"
down_revision: Union[str, None] = "0074_lead_duplicate_dismissals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "import_jobs", sa.Column("progress_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("import_jobs", "progress_at")
