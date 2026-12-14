"""WebForms data access — SQLAlchemy 2.0 async."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy import update as sa_update
from sqlalchemy.ext.asyncio import AsyncSession

from app.forms.models import FormSubmission, WebForm


async def create(session: AsyncSession, **kwargs: Any) -> WebForm:
    row = WebForm(**kwargs)
    session.add(row)
    await session.flush()  # surface IntegrityError on slug collision pre-commit
    return row


async def get_by_id(
    session: AsyncSession, *, form_id: uuid.UUID, workspace_id: uuid.UUID
) -> WebForm | None:
    res = await session.execute(
        select(WebForm)
        .where(WebForm.id == form_id)
        .where(WebForm.workspace_id == workspace_id)
    )
    return res.scalar_one_or_none()


async def get_by_slug(session: AsyncSession, *, slug: str) -> WebForm | None:
    """Public submit / embed.js use this — slug is globally unique so
    no workspace filter needed."""
    res = await session.execute(select(WebForm).where(WebForm.slug == slug))
    return res.scalar_one_or_none()


async def list_for_workspace(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    is_active: bool | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[WebForm], int]:
    page = max(page, 1)
    page_size = max(min(page_size, 100), 1)
    offset = (page - 1) * page_size

    base = select(WebForm).where(WebForm.workspace_id == workspace_id)
    if is_active is not None:
        base = base.where(WebForm.is_active.is_(is_active))

    total_q = (
        select(func.count())
        .select_from(WebForm)
        .where(WebForm.workspace_id == workspace_id)
    )
    if is_active is not None:
        total_q = total_q.where(WebForm.is_active.is_(is_active))
    total = int((await session.execute(total_q)).scalar_one() or 0)

    rows = await session.execute(
        base.order_by(WebForm.created_at.desc()).offset(offset).limit(page_size)
    )
    return list(rows.scalars()), total


async def update(
    session: AsyncSession, *, form: WebForm, patch: dict[str, Any]
) -> WebForm:
    for k, v in patch.items():
        setattr(form, k, v)
    await session.flush()
    return form


async def soft_delete(session: AsyncSession, *, form: WebForm) -> WebForm:
    form.is_active = False
    await session.flush()
    return form


async def increment_submissions_count(
    session: AsyncSession, *, form: WebForm
) -> None:
    """Called from the public submit handler (Group 2). Счёт ведёт сама база
    (`SET submissions_count = submissions_count + 1`): раньше Python читал
    число, прибавлял единицу и записывал, и две одновременные заявки давали
    +1 вместо +2 (BUG-44). Вызывающий потом делает `refresh(form)`."""
    await session.execute(
        sa_update(WebForm)
        .where(WebForm.id == form.id)
        .values(submissions_count=func.coalesce(WebForm.submissions_count, 0) + 1)
        .execution_options(synchronize_session=False)
    )


async def list_submissions(
    session: AsyncSession,
    *,
    form_id: uuid.UUID,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[FormSubmission], int]:
    page = max(page, 1)
    page_size = max(min(page_size, 100), 1)
    offset = (page - 1) * page_size

    base = select(FormSubmission).where(FormSubmission.web_form_id == form_id)
    total = int(
        (
            await session.execute(
                select(func.count())
                .select_from(FormSubmission)
                .where(FormSubmission.web_form_id == form_id)
            )
        ).scalar_one()
        or 0
    )
    rows = await session.execute(
        base.order_by(FormSubmission.created_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    return list(rows.scalars()), total


async def channel_analytics(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    date_from=None,
    date_to=None,
) -> list[dict]:
    """One row per form in the workspace: submissions, distinct leads,
    won leads. Date filters apply to FormSubmission.created_at via the
    JOIN ON clause so forms with zero in-range submissions still appear."""
    from sqlalchemy import and_, case, func

    from app.leads.models import Lead

    sub_on = [FormSubmission.web_form_id == WebForm.id]
    if date_from is not None:
        sub_on.append(FormSubmission.created_at >= date_from)
    if date_to is not None:
        sub_on.append(FormSubmission.created_at <= date_to)

    won = func.count(func.distinct(case((Lead.won_at.isnot(None), Lead.id))))
    q = (
        select(
            WebForm.id.label("form_id"),
            func.coalesce(WebForm.source_label, WebForm.name).label("channel"),
            func.count(func.distinct(FormSubmission.id)).label("submissions"),
            func.count(func.distinct(Lead.id)).label("leads"),
            won.label("won"),
        )
        .select_from(WebForm)
        .outerjoin(FormSubmission, and_(*sub_on))
        # Лиды из корзины и влитые дубли в «лидах канала» не считаем
        # (BUG-32). Условие в JOIN, а не в WHERE: форма без живых лидов
        # остаётся в отчёте со своими заявками.
        .outerjoin(
            Lead,
            and_(
                Lead.id == FormSubmission.lead_id,
                Lead.deleted_at.is_(None),
                Lead.archived_at.is_(None),
            ),
        )
        .where(WebForm.workspace_id == workspace_id)
        .group_by(WebForm.id, func.coalesce(WebForm.source_label, WebForm.name))
    )
    rows = await session.execute(q)
    return [dict(r._mapping) for r in rows]
