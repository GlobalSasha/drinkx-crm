"""ORM-модели проектов (пилотов) — миграция 0078.

Компанию, контакты, менеджера и папку на Диске проект берёт из лида и не
копирует.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, TimestampedMixin, UUIDPrimaryKeyMixin


def _json_list() -> Mapped[list]:
    return mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb"), nullable=False
    )


def _project_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class Project(Base, UUIDPrimaryKeyMixin, TimestampedMixin):
    __tablename__ = "projects"
    __table_args__ = (
        # У лида не больше одного незавершённого проекта.
        Index(
            "uq_projects_open_lead",
            "lead_id",
            unique=True,
            postgresql_where=text("status IN ('preparation','running')"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # preparation | running | won | lost
    status: Mapped[str] = mapped_column(
        String(20), default="preparation", server_default="preparation", nullable=False
    )
    planned_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lost_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # [{"equipment": str, "quantity": int}] — с позициями лида не связано.
    equipment: Mapped[list] = _json_list()
    # [{"name", "target", "fact", "source"}]
    criteria: Mapped[list] = _json_list()
    # [{"name", "role", "phone"}] — наша сторона.
    people: Mapped[list] = _json_list()
    # [{"title", "url"}]
    documents: Mapped[list] = _json_list()
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Плановая дата запуска, о которой уже напомнили.
    start_reminded_for: Mapped[date | None] = mapped_column(Date, nullable=True)


class ProjectStep(Base, UUIDPrimaryKeyMixin, TimestampedMixin):
    """Этап — любое дело со сроком; этапы могут пересекаться."""

    __tablename__ = "project_steps"

    project_id: Mapped[uuid.UUID] = _project_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    responsible: Mapped[str | None] = mapped_column(String(200), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # Срок (ends_on), о котором уже напомнили: за 3 дня и в сам день.
    soon_reminded_for: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_reminded_for: Mapped[date | None] = mapped_column(Date, nullable=True)


class ProjectPoint(Base, UUIDPrimaryKeyMixin, TimestampedMixin):
    __tablename__ = "project_points"

    project_id: Mapped[uuid.UUID] = _project_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # preparing | problem | ready | working | stopped
    status: Mapped[str] = mapped_column(
        String(20), default="preparing", server_default="preparing", nullable=False
    )
    problem: Mapped[str | None] = mapped_column(String(500), nullable=True)
    started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    position: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
