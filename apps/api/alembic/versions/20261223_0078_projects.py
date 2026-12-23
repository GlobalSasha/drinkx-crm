"""Проекты (пилоты): проект, этапы, точки; ссылка из уведомления.

Revision ID: 0078_projects
Revises: 0077_drive_uploads
Create Date: 2026-12-23
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0078_projects"
down_revision: Union[str, None] = "0077_drive_uploads"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _uuid(name: str, target: str | None = None, ondelete: str = "CASCADE", **kw) -> sa.Column:
    args = [sa.ForeignKey(target, ondelete=ondelete)] if target else []
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kw)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())
        for name in ("created_at", "updated_at")
    ]


def _json_list(name: str) -> sa.Column:
    return sa.Column(
        name, postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")
    )


def upgrade() -> None:
    op.create_table(
        "projects",
        _uuid("id", primary_key=True),
        _uuid("workspace_id", "workspaces.id", nullable=False),
        _uuid("lead_id", "leads.id", nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="preparation"),
        sa.Column("planned_start", sa.Date(), nullable=True),
        sa.Column("started_on", sa.Date(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lost_reason", sa.String(500), nullable=True),
        _json_list("equipment"),
        _json_list("criteria"),
        _json_list("people"),
        _json_list("documents"),
        _uuid("created_by", "users.id", ondelete="SET NULL", nullable=True),
        sa.Column("start_reminded_for", sa.Date(), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_projects_lead_id", "projects", ["lead_id"])
    op.create_index(
        "uq_projects_open_lead",
        "projects",
        ["lead_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('preparation','running')"),
    )

    op.create_table(
        "project_steps",
        _uuid("id", primary_key=True),
        _uuid("project_id", "projects.id", nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("responsible", sa.String(200), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("soon_reminded_for", sa.Date(), nullable=True),
        sa.Column("due_reminded_for", sa.Date(), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_project_steps_project_id", "project_steps", ["project_id"])

    op.create_table(
        "project_points",
        _uuid("id", primary_key=True),
        _uuid("project_id", "projects.id", nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="preparing"),
        sa.Column("problem", sa.String(500), nullable=True),
        sa.Column("started_on", sa.Date(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        *_timestamps(),
    )
    op.create_index("ix_project_points_project_id", "project_points", ["project_id"])

    op.add_column(
        "notifications",
        _uuid("project_id", "projects.id", ondelete="SET NULL", nullable=True),
    )
    op.create_index(
        "ix_notifications_project_id",
        "notifications",
        ["project_id"],
        postgresql_where=sa.text("project_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_notifications_project_id", table_name="notifications")
    op.drop_column("notifications", "project_id")
    op.drop_table("project_points")
    op.drop_table("project_steps")
    op.drop_table("projects")
