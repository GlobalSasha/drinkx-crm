"""Notification ORM model — Sprint 1.5."""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, TimestampedMixin, UUIDPrimaryKeyMixin
# FK notifications.project_id: без этой регистрации запись уведомления падает в
# процессе, где проекты никто не импортировал.
from app.projects import models as _projects_models  # noqa: F401


class NotificationKind(str, Enum):
    lead_transferred = "lead_transferred"
    enrichment_done = "enrichment_done"
    enrichment_failed = "enrichment_failed"
    daily_plan_ready = "daily_plan_ready"
    followup_due = "followup_due"
    mention = "mention"
    project_due = "project_due"
    system = "system"
    # Sprint 2.5 G4 — fired by `app.auth.services.upsert_user_from_token`
    # when a UserInvite's `accepted_at` flips from NULL on the
    # invitee's first sign-in. Targeted at `invite.invited_by_user_id`.
    invite_accepted = "invite_accepted"


class Notification(Base, UUIDPrimaryKeyMixin, TimestampedMixin):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_created", "user_id", text("created_at DESC")),
        Index("ix_notifications_user_read", "user_id", "read_at"),
        Index(
            "ix_notifications_project_id",
            "project_id",
            postgresql_where=text("project_id IS NOT NULL"),
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(
        Text, default="", server_default="", nullable=False
    )
    lead_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("leads.id", ondelete="SET NULL"),
        nullable=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class PushSubscription(Base, UUIDPrimaryKeyMixin, TimestampedMixin):
    """One browser / installed app that agreed to receive Web Push.

    A user may have several (phone + laptop). The endpoint is unique per
    device; re-subscribing from the same device under another user moves
    it over. Rows the push service reports gone (404/410) are deleted.
    """

    __tablename__ = "push_subscriptions"
    __table_args__ = (Index("ix_push_subscriptions_user", "user_id"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200), nullable=False)
    auth: Mapped[str] = mapped_column(String(100), nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
