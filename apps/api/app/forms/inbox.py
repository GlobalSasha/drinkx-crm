"""Website-leads inbox — read model over FormSubmission.

A single section that lists ONLY form/website submissions (not the whole
lead base), newest first, with the joined lead + form context the inbox
UI needs. The "new" state is per-user: a submission is new when it was
created after the caller's `users.forms_inbox_seen_at`.

The inbox is a to-do list, not an archive: a submission stays only while
its lead is alive and still on the first stage of its pipeline. Once a
manager moves the lead on (or closes / deletes it) it leaves the inbox;
the history lives on the lead card and in /today stats.

In production the leftmost stage is «Не отвечает»: new requests land there
and a manager moves them to «Первый контакт» once handled. So «still on the
first stage» means «on the leftmost column», not «on Первый контакт»
(PR #248 got this wrong for a day, 27–28.11.2026).

One card per lead: when a client submits the form again, only the latest
submission is shown.

Kept separate from `repositories.py` because this is a cross-form read
model (joins submissions ⋈ forms ⋈ leads ⋈ assignee), distinct from the
per-form CRUD the repository handles.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.forms.lead_factory import (
    extract_person_name,
    extract_question,
    extract_summary,
)
from app.forms.models import FormSubmission, WebForm
from app.leads.models import Lead, LeadParticipant
from app.pipelines.models import Stage


def _pending(q):
    """Keep only submissions still waiting for a manager (see module doc)."""
    first_position = (
        select(func.min(Stage.position))
        .where(Stage.pipeline_id == Lead.pipeline_id)
        .correlate(Lead)
        .scalar_subquery()
    )
    return (
        q.join(Lead, FormSubmission.lead_id == Lead.id)
        .outerjoin(Stage, Lead.stage_id == Stage.id)
        .where(
            Lead.deleted_at.is_(None),
            Lead.archived_at.is_(None),
            (Lead.stage_id.is_(None)) | (Stage.position == first_position),
        )
    )


def _visible_to(user: User):
    """Which leads' submissions `user` may see, as a SQL condition.

    Admin / head — everything (None). A manager — leads they own or take
    part in, plus unassigned pool leads when they are allowed into the pool.
    The same rule as the lead list; before this the inbox showed every
    manager all incoming requests with phone and email."""
    if user.role in ("admin", "head"):
        return None
    conds = [
        Lead.assigned_to == user.id,
        exists().where(
            LeadParticipant.lead_id == Lead.id,
            LeadParticipant.user_id == user.id,
        ),
    ]
    if user.can_access_lead_pool:
        conds.append(
            and_(Lead.assignment_status == "pool", Lead.assigned_to.is_(None))
        )
    return or_(*conds)


def _latest_per_lead(
    workspace_id: uuid.UUID,
    *,
    form_id: uuid.UUID | None = None,
    newer_than: datetime | None = None,
    user: User | None = None,
):
    """Ids of the newest pending submission of each lead (one card per lead).

    `user` scopes the result to what that user may see (`_visible_to`);
    None — no scoping, for internal callers."""
    q = _pending(
        select(FormSubmission.id)
        .join(WebForm, FormSubmission.web_form_id == WebForm.id)
        .where(WebForm.workspace_id == workspace_id)
    )
    if form_id is not None:
        q = q.where(FormSubmission.web_form_id == form_id)
    if newer_than is not None:
        q = q.where(FormSubmission.created_at > newer_than)
    visible = _visible_to(user) if user is not None else None
    if visible is not None:
        q = q.where(visible)
    return q.distinct(FormSubmission.lead_id).order_by(
        FormSubmission.lead_id, FormSubmission.created_at.desc()
    )


async def count_new(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    seen_at: datetime | None,
    user: User | None = None,
) -> int:
    """Badge count: leads with a submission newer than `seen_at`
    (all of them when the user has never opened the inbox)."""
    q = select(func.count()).select_from(
        _latest_per_lead(workspace_id, newer_than=seen_at, user=user).subquery()
    )
    return int((await session.execute(q)).scalar_one() or 0)


async def list_inbox(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    seen_at: datetime | None,
    form_id: uuid.UUID | None = None,
    unseen_only: bool = False,
    page: int = 1,
    page_size: int = 30,
    user: User | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Return (items, total). Each item is a flat dict the router maps to
    `InboxItemOut`. Newest first."""
    page = max(page, 1)
    page_size = max(min(page_size, 100), 1)
    offset = (page - 1) * page_size

    latest = _latest_per_lead(
        workspace_id,
        form_id=form_id,
        newer_than=seen_at if unseen_only else None,
        user=user,
    ).subquery()
    total = int(
        (await session.execute(select(func.count()).select_from(latest))).scalar_one()
        or 0
    )

    base = (
        select(FormSubmission, WebForm, Lead, User.name)
        .join(latest, latest.c.id == FormSubmission.id)
        .join(WebForm, FormSubmission.web_form_id == WebForm.id)
        .join(Lead, FormSubmission.lead_id == Lead.id)
        .join(User, Lead.assigned_to == User.id, isouter=True)
    )

    rows = await session.execute(
        base.order_by(FormSubmission.created_at.desc()).offset(offset).limit(page_size)
    )

    items: list[dict[str, Any]] = []
    for sub, form, lead, assignee_name in rows.all():
        is_new = seen_at is None or sub.created_at > seen_at
        items.append(
            {
                "submission_id": sub.id,
                "lead_id": sub.lead_id,
                "created_at": sub.created_at,
                "is_new": is_new,
                "contact_name": extract_person_name(sub.raw_payload),
                "question": extract_question(sub.raw_payload),
                "summary": extract_summary(sub.raw_payload),
                "source_domain": sub.source_domain,
                "utm_json": sub.utm_json,
                # form context
                "form_id": form.id,
                "form_name": form.name,
                "form_slug": form.slug,
                "channel": form.source_label or form.name,
                "company_name": lead.company_name,
                "phone": lead.phone,
                "email": lead.email,
                "assignment_status": lead.assignment_status,
                "assignee_name": assignee_name,
            }
        )
    return items, total


__all__ = ["count_new", "list_inbox"]
