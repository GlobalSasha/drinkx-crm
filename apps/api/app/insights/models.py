"""«Голос клиентов»: AI tags on manager comments and the scan ledger."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.common.models import Base, UUIDPrimaryKeyMixin


class CommentInsight(Base, UUIDPrimaryKeyMixin):
    """One tag on one comment, always with a verbatim quote from it."""

    __tablename__ = "comment_insights"
    __table_args__ = (
        Index("ix_comment_insights_ws_at", "workspace_id", "comment_at"),
        Index("ix_comment_insights_lead_id", "lead_id"),  # migration 0072
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    activity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("activities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    competitor: Mapped[str | None] = mapped_column(String(80), nullable=True)
    quote: Mapped[str] = mapped_column(String(300), nullable=False)
    comment_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CommentInsightScan(Base):
    """Which comments the worker has already looked at — so nothing is tagged
    twice, and a failed batch is retried a few times, not forever."""

    __tablename__ = "comment_insight_scans"
    __table_args__ = (
        # migration 0072: last scan per workspace (ORDER BY scanned_at DESC)
        Index("ix_comment_insight_scans_ws_scanned", "workspace_id", "scanned_at"),
    )

    activity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("activities.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # "done" | "failed"
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    scanned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CommentDigest(Base, UUIDPrimaryKeyMixin):
    """«Сводка за 5 дней»: the AI's retelling of recent manager comments,
    already checked by the CRM. The card shows the newest one."""

    __tablename__ = "comment_digests"
    __table_args__ = (Index("ix_comment_digests_ws_created", "workspace_id", "created_at"),)

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    period_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_to: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # [{"key": "progress", "items": [{"text": "...", "lead_ids": ["..."]}]}]
    sections: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BudgetSuggestion(Base, UUIDPrimaryKeyMixin):
    """The AI's guess at a budget deal's amount / quantity / month, with a
    verbatim quote from a manager comment. Pending until the head accepts or
    dismisses it on /today — nothing reaches the lead without that click."""

    __tablename__ = "budget_suggestions"
    __table_args__ = (
        Index("ix_budget_suggestions_ws_status", "workspace_id", "status"),
        # migration 0072
        Index("ix_budget_suggestions_lead_status", "lead_id", "status", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    close_month: Mapped[date | None] = mapped_column(Date, nullable=True)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    # Когда написан комментарий с цитатой: по нему видно, свежая ли подсказка.
    quote_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # "pending" | "accepted" | "dismissed"
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending", server_default="pending"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
