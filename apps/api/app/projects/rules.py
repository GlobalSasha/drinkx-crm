"""Правила проекта: дни, чего не хватает, порядок списка.

Дни и «сегодня» считаются по Москве, день запуска — первый.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.projects.models import Project, ProjectPoint, ProjectStep

MSK = ZoneInfo("Europe/Moscow")
OPEN_STATUSES = ("preparation", "running")
DOCUMENTS_STEP = "Документы"

# Для сырого SQL, где таблица лидов названа `l`.
HAS_OPEN_PROJECT_SQL = (
    "EXISTS (SELECT 1 FROM projects open_pj WHERE open_pj.lead_id = l.id "
    f"AND open_pj.status IN {OPEN_STATUSES})"
)


def msk_today(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(MSK).date()


def project_day(p: Project, today: date) -> int | None:
    """Какой идёт день пилота. До запуска — None; у завершённого счёт стоит."""
    if p.started_on is None:
        return None
    if p.status not in OPEN_STATUSES and p.finished_at is not None:
        today = msk_today(p.finished_at)
    return (today - p.started_on).days + 1


def missing_items(
    p: Project, steps: list[ProjectStep], points: list[ProjectPoint]
) -> list[str]:
    """Чего не хватает из четырёх основных пунктов подготовки."""
    documents = any(s.name == DOCUMENTS_STEP and s.done_at for s in steps) or any(
        d.get("url") for d in p.documents or []
    )
    locations = bool(points) and all((point.name or "").strip() for point in points)
    ready = {
        "documents": documents,
        "locations": locations,
        "equipment": bool(p.equipment),
        "start": bool(p.planned_start or p.started_on),
    }
    return [key for key, done in ready.items() if not done]


def is_overdue(step: ProjectStep, today: date) -> bool:
    """Конец прошёл, а отметки «Готово» нет."""
    return step.done_at is None and step.ends_on is not None and step.ends_on < today


def list_key(
    p: Project, steps: list[ProjectStep], points: list[ProjectPoint], today: date
) -> tuple:
    """Порядок списка: просрочка и проблема на точке, дальше по дате запуска.
    У завершённого проекта просрочки и проблемы уже не важны."""
    attention = p.status in OPEN_STATUSES and (
        any(is_overdue(s, today) for s in steps)
        or any(point.status == "problem" for point in points)
    )
    start = p.started_on or p.planned_start
    return (not attention, start is None, start or date.max, p.created_at)


async def has_open_project(db: AsyncSession, lead_id: UUID) -> bool:
    row = await db.execute(
        select(Project.id)
        .where(Project.lead_id == lead_id, Project.status.in_(OPEN_STATUSES))
        .limit(1)
    )
    return row.first() is not None
