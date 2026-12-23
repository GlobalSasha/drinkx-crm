"""Ежедневные напоминания о сроках проекта — только о сроках, не о тишине.

Получает ответственный за лид: за 1–3 дня до конца этапа, в день срока (и ещё
два дня, если сервер простоял) и в плановую дату запуска, пока пилот не
запущен. Отметка `*_reminded_for` хранит дату, о которой уже напомнили:
перенесли срок — напоминание придёт снова.

Каждый проект — своя транзакция: уведомления и отметки пишутся вместе. Строка
лида заблокирована, поэтому параллельный запуск ждёт и видит отметки.
"""
from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.leads.models import Lead
from app.notifications.services import notify
from app.projects.models import Project, ProjectStep
from app.projects.rules import OPEN_STATUSES, msk_today

log = structlog.get_logger()

KIND = "project_due"
SOON_DAYS = 3
LATE_DAYS = 2  # столько дней после даты ещё напоминаем


def _has_recipient() -> tuple:
    return (
        Lead.assigned_to.is_not(None),
        Lead.deleted_at.is_(None),
        Lead.archived_at.is_(None),
    )


def _step_reminder(step: ProjectStep, today: date) -> tuple[str, str] | None:
    """(поле отметки, заголовок), если об этапе пора напомнить."""
    if step.done_at is not None or step.ends_on is None:
        return None
    left = (step.ends_on - today).days
    if 0 < left <= SOON_DAYS:
        field, title = "soon_reminded_for", f"Через {left} {'день' if left == 1 else 'дня'} срок"
    elif -LATE_DAYS <= left <= 0:
        field, title = "due_reminded_for", "Сегодня срок" if left == 0 else "Срок прошёл"
    else:
        return None
    if getattr(step, field) == step.ends_on:
        return None
    return field, f"{title}: {step.name}"


async def _remind(db: AsyncSession, project_id: UUID, lead_id: UUID, today: date) -> int:
    # Сначала лид, потом проект — тот же порядок, что у остальных путей.
    lead = (await db.execute(
        select(Lead.company_name, Lead.assigned_to)
        .where(Lead.id == lead_id, *_has_recipient())
        .with_for_update()
    )).first()
    if lead is None:
        return 0
    project = await db.scalar(
        select(Project)
        .where(
            Project.id == project_id,
            Project.lead_id == lead_id,
            Project.status.in_(OPEN_STATUSES),
        )
        .execution_options(populate_existing=True)
    )
    if project is None:
        return 0

    async def send(title: str, body: str) -> bool:
        # None — получателя отключили; отметку тогда не ставим.
        return await notify(
            db,
            workspace_id=project.workspace_id,
            user_id=lead.assigned_to,
            kind=KIND,
            title=title,
            body=body,
            lead_id=lead_id,
            project_id=project.id,
        ) is not None

    sent = 0
    start = project.planned_start
    if (
        project.status == "preparation"
        and start is not None
        and 0 <= (today - start).days <= LATE_DAYS
        and project.start_reminded_for != start
        and await send(f"Плановый запуск: {start:%d.%m.%Y}", lead.company_name)
    ):
        project.start_reminded_for = start
        sent += 1

    steps = await db.scalars(
        select(ProjectStep)
        .where(ProjectStep.project_id == project.id)
        .order_by(ProjectStep.position)
        .execution_options(populate_existing=True)
    )
    for step in steps.all():
        reminder = _step_reminder(step, today)
        if reminder is None:
            continue
        field, title = reminder
        body = lead.company_name
        if step.responsible:
            body = f"{body} · отвечает {step.responsible}"
        if await send(title, body):
            setattr(step, field, step.ends_on)
            sent += 1
    return sent


async def run_project_reminders(db: AsyncSession, now: datetime | None = None) -> int:
    """Возвращает число отправленных напоминаний. Коммитит сам.

    Сбой одного проекта не останавливает остальные, но задача кончается ошибкой.
    """
    today = msk_today(now)
    found = (await db.execute(
        select(Project.id, Project.lead_id)
        .join(Lead, Lead.id == Project.lead_id)
        .where(Project.status.in_(OPEN_STATUSES), *_has_recipient())
    )).all()

    sent = failed = 0
    for project_id, lead_id in found:
        try:
            count = await _remind(db, project_id, lead_id, today)
            await db.commit()
            sent += count
        except Exception:
            await db.rollback()
            failed += 1
            log.exception("project_reminders.failed", project_id=str(project_id))
    if failed:
        raise RuntimeError(f"Не обработано проектов: {failed} из {len(found)}")
    return sent
