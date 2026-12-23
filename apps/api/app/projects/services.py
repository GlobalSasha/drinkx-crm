"""Проекты: создание, чтение, правка и доступ.

Сервисы не делают commit — это дело маршрута. Отказы пользователю — свои
исключения с русским текстом, в HTTP их переводит `routers`.
"""
from __future__ import annotations

import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import Activity, ActivityType
from app.auth.models import User
from app.leads.access import ensure_lead_access, may_manage_lead
from app.leads.deal_items import MAX_EQUIPMENT_LEN, MAX_QUANTITY
from app.leads.models import Lead, LeadParticipant
from app.pipelines.models import Stage
from app.projects.models import Project, ProjectPoint, ProjectStep
from app.projects.rules import (
    DOCUMENTS_STEP,
    OPEN_STATUSES,
    has_open_project,
    is_overdue,
    list_key,
    missing_items,
    msk_today,
    project_day,
)
from app.projects.schemas import (
    NextStepOut,
    Person,
    PointOut,
    ProblemOut,
    ProjectBrief,
    ProjectMarkOut,
    ProjectOut,
    StepOut,
)

DEFAULT_STEPS = (DOCUMENTS_STEP, "Локации")
PILOT_STAGE_MARKER = "пилот"
OPEN_LEAD_INDEX = "uq_projects_open_lead"
ALREADY_OPEN = "У лида уже есть незавершённый проект"

MAX_TEXT = 200
MAX_LONG_TEXT = 500
MAX_NOTE = 5000
MAX_URL = 2000
MAX_LIST = 20
MAX_ROWS = 100
MIN_DATE = date(2020, 1, 1)
MAX_DATE = date(2100, 12, 31)

_HTTP_URL = re.compile(r"https?://[^\s/]\S*", re.IGNORECASE)

_EVENT_TEXT = {
    "created": "Создан проект",
    "launched": "Пилот запущен",
    "won": "Проект завершён успешно",
    "lost": "Проект завершён отказом",
    "resumed": "Проект возвращён в работу",
}


class ProjectError(Exception):
    """Отказ с текстом для пользователя; код ответа — у класса."""

    status_code: int


class ProjectConflict(ProjectError):
    """Состояние проекта или лида не позволяет это сделать."""

    status_code = status.HTTP_409_CONFLICT


class ProjectInvalid(ProjectError):
    """Недопустимое значение."""

    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY


class ProjectForbidden(ProjectError):
    """Лид пользователю доступен, но на это действие прав нет."""

    status_code = status.HTTP_403_FORBIDDEN


class RowNotFound(ProjectError):
    """Этапа или точки нет в этом проекте."""

    status_code = status.HTTP_404_NOT_FOUND


# --- доступ -----------------------------------------------------------------


async def ensure_project_access(
    db: AsyncSession, *, project_id: UUID, user: User, write: bool = False
) -> tuple[Project, Lead]:
    """Правило лида. Нет проекта и нет права отвечают одинаково.

    `write=True` ещё и блокирует строку лида до конца транзакции: проект и
    лид возвращаются такими, какими их оставил предыдущий запрос."""
    not_found = HTTPException(status.HTTP_404_NOT_FOUND, detail="Проект не найден")
    project = await db.get(Project, project_id)
    if project is None:
        raise not_found
    try:
        lead = await ensure_lead_access(db, lead_id=project.lead_id, user=user, write=write)
        if write:
            await lock_lead(db, lead, user)
    except HTTPException as exc:
        if exc.status_code == status.HTTP_404_NOT_FOUND:
            raise not_found from None
        raise
    if write:
        project = await db.get(Project, project_id, populate_existing=True)
        # Удалили или перенесли в другой лид, пока ждали.
        if project is None or project.lead_id != lead.id:
            raise not_found
    return project, lead


async def lock_lead(db: AsyncSession, lead: Lead, user: User) -> None:
    """Блокирует строку лида, перечитывает её целиком и проверяет право ещё
    раз. Пока ждали, лид могли закрыть, удалить, передать или поправить сделку;
    а правку, равную устаревшему значению, SQLAlchemy не записал бы."""
    await db.refresh(lead, with_for_update=True)
    await ensure_lead_access(db, lead_id=lead.id, user=user, write=True)


def ensure_open(project: Project) -> None:
    if project.status not in OPEN_STATUSES:
        raise ProjectConflict("Проект завершён, изменить его нельзя")


def _visible(user: User) -> list[ColumnElement[bool]]:
    """Чьи проекты видит пользователь: то же правило, что у лида. Лиды из
    корзины и архива скрывают свои проекты."""
    conditions = [
        Project.workspace_id == user.workspace_id,
        Lead.deleted_at.is_(None),
        Lead.archived_at.is_(None),
    ]
    if user.role not in ("admin", "head"):
        joined = select(LeadParticipant.lead_id).where(LeadParticipant.user_id == user.id)
        conditions.append(or_(Lead.assigned_to == user.id, Lead.id.in_(joined)))
    return conditions


# --- чтение -----------------------------------------------------------------


async def _rows(db: AsyncSession, model: Any, project_ids: list[UUID]) -> dict[UUID, list]:
    """Этапы или точки сразу для всех проектов."""
    result = await db.execute(
        select(model)
        .where(model.project_id.in_(project_ids))
        .order_by(model.position, model.created_at, model.id)
    )
    grouped: dict[UUID, list] = {pid: [] for pid in project_ids}
    for row in result.scalars():
        grouped[row.project_id].append(row)
    return grouped


async def _load(
    db: AsyncSession, *conditions: ColumnElement[bool]
) -> list[tuple[Project, ProjectBrief, list[ProjectStep], list[ProjectPoint]]]:
    """Проекты с этапами и точками, новые сверху — три запроса на всё."""
    found = (await db.execute(
        select(Project, Lead.company_name, Lead.assigned_to, User.name)
        .join(Lead, Lead.id == Project.lead_id)
        .outerjoin(User, User.id == Lead.assigned_to)
        .where(*conditions)
        .order_by(Project.created_at.desc(), Project.id)
    )).all()
    if not found:
        return []
    ids = [project.id for project, *_ in found]
    steps = await _rows(db, ProjectStep, ids)
    points = await _rows(db, ProjectPoint, ids)
    today = msk_today()
    return [
        (
            p,
            _brief(p, company, manager_id, manager, steps[p.id], points[p.id], today),
            steps[p.id],
            points[p.id],
        )
        for p, company, manager_id, manager in found
    ]


def _brief(
    p: Project,
    company_name: str,
    manager_id: UUID | None,
    manager_name: str | None,
    steps: list[ProjectStep],
    points: list[ProjectPoint],
    today: date,
) -> ProjectBrief:
    is_open = p.status in OPEN_STATUSES
    ahead = [s for s in steps if is_open and s.ends_on and not s.done_at]
    nearest = min(ahead, key=lambda s: s.ends_on, default=None)
    dated = p.planned_start or p.started_on or any(s.ends_on for s in steps)
    return ProjectBrief(
        id=p.id,
        lead_id=p.lead_id,
        company_name=company_name,
        manager_id=manager_id,
        manager_name=manager_name,
        name=p.name,
        status=p.status,
        day=project_day(p, today),
        planned_start=p.planned_start,
        started_on=p.started_on,
        finished_at=p.finished_at,
        created_at=p.created_at,
        overdue_steps=sum(is_overdue(s, today) for s in ahead),
        next_step=NextStepOut(name=nearest.name, ends_on=nearest.ends_on) if nearest else None,
        problems=[
            ProblemOut(point=point.name, problem=point.problem) for point in points
            if is_open and point.status == "problem" and point.problem
        ],
        no_dates=is_open and not dated,
        steps=[
            StepOut(
                id=s.id,
                name=s.name,
                starts_on=s.starts_on,
                ends_on=s.ends_on,
                responsible=s.responsible,
                done=s.done_at is not None,
                overdue=is_open and is_overdue(s, today),
            )
            for s in steps
        ],
    )


async def list_projects(
    db: AsyncSession, user: User, *, finished: bool, manager_id: UUID | None
) -> list[ProjectBrief]:
    conditions = _visible(user)
    is_open = Project.status.in_(OPEN_STATUSES)
    conditions.append(~is_open if finished else is_open)
    if manager_id is not None and user.role in ("admin", "head"):
        conditions.append(Lead.assigned_to == manager_id)
    loaded = await _load(db, *conditions)
    if finished:
        loaded.sort(key=lambda row: row[0].finished_at or row[0].created_at, reverse=True)
    else:
        today = msk_today()
        loaded.sort(key=lambda row: list_key(row[0], row[2], row[3], today))
    return [brief for _, brief, _, _ in loaded]


async def lead_projects(db: AsyncSession, lead: Lead) -> list[ProjectBrief]:
    return [brief for _, brief, _, _ in await _load(db, Project.lead_id == lead.id)]


async def project_out(db: AsyncSession, project: Project, lead: Lead, user: User) -> ProjectOut:
    [(_, brief, steps, points)] = await _load(db, Project.id == project.id)
    can_manage = may_manage_lead(user, lead)
    return ProjectOut(
        **brief.model_dump(),
        equipment=project.equipment,
        criteria=project.criteria,
        people=project.people,
        documents=project.documents,
        points=[PointOut.model_validate(point, from_attributes=True) for point in points],
        missing=missing_items(project, steps, points),
        lost_reason=project.lost_reason,
        can_edit=can_manage and project.status in OPEN_STATUSES,
        can_manage=can_manage,
        lead_closed=_is_closed(await _stage(db, lead)),
    )


async def project_marks(db: AsyncSession, user: User) -> dict[UUID, ProjectMarkOut]:
    result = await db.execute(
        select(Project)
        .join(Lead, Lead.id == Project.lead_id)
        .where(*_visible(user), Project.status.in_(OPEN_STATUSES))
    )
    today = msk_today()
    return {
        p.lead_id: ProjectMarkOut(project_id=p.id, status=p.status, day=project_day(p, today))
        for p in result.scalars()
    }


async def known_people(db: AsyncSession, user: User) -> list[Person]:
    """Кого уже вписывали в видимые проекты, без повторов."""
    result = await db.execute(
        select(Project.people)
        .join(Lead, Lead.id == Project.lead_id)
        .where(*_visible(user))
        .order_by(Project.created_at.desc())
    )
    seen: dict[tuple, Person] = {}
    for people in result.scalars():
        for raw in people:
            person = Person(**raw)
            key = tuple((v or "").casefold() for v in (person.name, person.role, person.phone))
            seen.setdefault(key, person)
    return list(seen.values())


# --- создание и лента -------------------------------------------------------


def log_event(
    db: AsyncSession, project: Project, *, event: str, actor_id: UUID | None
) -> None:
    """Событие проекта в ленте лида: created | launched | won | lost | resumed."""
    db.add(
        Activity(
            lead_id=project.lead_id,
            user_id=actor_id,
            type=ActivityType.system.value,
            payload_json={
                "source": "project", "event": event, "project_id": str(project.id),
            },
            body=f"{_EVENT_TEXT[event]}: {project.name}",
        )
    )


async def _stage(db: AsyncSession, lead: Lead) -> Stage | None:
    return await db.get(Stage, lead.stage_id) if lead.stage_id else None


def _is_closed(stage: Stage | None) -> bool:
    return stage is not None and (stage.is_won or stage.is_lost)


async def _pilot_stage(db: AsyncSession, lead: Lead) -> Stage | None:
    """Этап пилота, если лид до него ещё не дошёл."""
    if lead.pipeline_id is None:
        return None
    stages = (await db.execute(
        select(Stage)
        .where(
            Stage.pipeline_id == lead.pipeline_id,
            Stage.is_won.is_(False),
            Stage.is_lost.is_(False),
        )
        .order_by(Stage.position)
    )).scalars()
    current = await _stage(db, lead)
    pilot = next((s for s in stages if PILOT_STAGE_MARKER in s.name.casefold()), None)
    if pilot is None or (current is not None and current.position >= pilot.position):
        return None
    return pilot


async def ensure_lead_active(db: AsyncSession, lead: Lead) -> None:
    if _is_closed(await _stage(db, lead)):
        raise ProjectConflict("Лид закрыт. Сначала верните его в работу")
    if lead.archived_at is not None:
        raise ProjectConflict("Лид в архиве")


async def ensure_may_open(db: AsyncSession, lead: Lead) -> None:
    """Можно ли лиду получить незавершённый проект — новый или прежний."""
    await ensure_lead_active(db, lead)
    if await has_open_project(db, lead.id):
        raise ProjectConflict(ALREADY_OPEN)


@asynccontextmanager
async def one_open_project(db: AsyncSession) -> AsyncIterator[None]:
    """Запись под savepoint: второй незавершённый проект не пускает индекс."""
    try:
        async with db.begin_nested():
            yield
    except IntegrityError as exc:
        if OPEN_LEAD_INDEX in str(exc.orig):
            raise ProjectConflict(ALREADY_OPEN) from exc
        raise


async def create_project(
    db: AsyncSession,
    lead: Lead,
    *,
    actor: User,
    name: str,
    planned_start: date | None,
    move_to_pilot: bool,
) -> Project:
    """Проект с двумя этапами без дат. Не пускает проверка этапа
    (`StageTransitionBlocked`) — не остаётся ничего."""
    from app.leads.services import move_lead_stage

    name = required_text(name, "Название")
    sane_date(planned_start)
    # Без блокировки закрытие лида и создание проекта одновременно оставили
    # бы у закрытого лида живой проект.
    await lock_lead(db, lead, actor)
    await ensure_may_open(db, lead)
    async with one_open_project(db):
        project = Project(
            workspace_id=lead.workspace_id,
            lead_id=lead.id,
            name=name,
            planned_start=planned_start,
            created_by=actor.id,
        )
        db.add(project)
        await db.flush()
        db.add_all(
            ProjectStep(project_id=project.id, name=step, position=i)
            for i, step in enumerate(DEFAULT_STEPS)
        )
        log_event(db, project, event="created", actor_id=actor.id)
        # Снимаем сразу; правило и дальше держит часовой пересчёт.
        lead.is_rotting_stage = False
        pilot = await _pilot_stage(db, lead) if move_to_pilot else None
        if pilot is not None:
            await move_lead_stage(db, lead.workspace_id, actor.id, lead.id, pilot.id)
    return project


# --- правка -----------------------------------------------------------------


def _optional(value: str | None, label: str, limit: int = MAX_TEXT) -> str | None:
    text = (value or "").strip()
    if len(text) > limit:
        raise ProjectInvalid(f"«{label}»: не больше {limit} символов")
    return text or None


def required_text(value: str | None, label: str, limit: int = MAX_TEXT) -> str:
    text = _optional(value, label, limit)
    if text is None:
        raise ProjectInvalid(f"Заполните поле «{label}»")
    return text


def sane_date(value: date | None) -> date | None:
    """Опечатка в годе («0206») растянула бы общую шкалу на века."""
    if value is not None and not MIN_DATE <= value <= MAX_DATE:
        raise ProjectInvalid("Проверьте дату: год должен быть от 2020 до 2100")
    return value


def _equipment(item: dict) -> dict | None:
    name = _optional(item.get("equipment"), "Оборудование", MAX_EQUIPMENT_LEN)
    quantity = item.get("quantity")
    if name is None and not quantity:
        return None  # пустая строка формы
    if name is None:
        raise ProjectInvalid("Укажите оборудование")
    if not quantity or not 0 < quantity <= MAX_QUANTITY:
        raise ProjectInvalid(f"Количество — от 1 до {MAX_QUANTITY}")
    return {"equipment": name, "quantity": quantity}


def _criterion(item: dict) -> dict:
    return {
        "name": required_text(item.get("name"), "Показатель"),
        "target": _optional(item.get("target"), "Цель", MAX_LONG_TEXT),
        "fact": _optional(item.get("fact"), "Факт", MAX_LONG_TEXT),
        "source": _optional(item.get("source"), "Откуда цифры", MAX_LONG_TEXT),
    }


def _person(item: dict) -> dict:
    return {
        "name": required_text(item.get("name"), "Имя"),
        "role": _optional(item.get("role"), "Роль"),
        "phone": _optional(item.get("phone"), "Телефон"),
    }


def _document(item: dict) -> dict:
    url = _optional(item.get("url"), "Ссылка", MAX_URL) or ""
    if not _HTTP_URL.fullmatch(url):
        raise ProjectInvalid("Ссылка должна начинаться с http:// или https://")
    return {"title": _optional(item.get("title"), "Название документа"), "url": url}


_LISTS = {
    "equipment": (_equipment, "позиций"),
    "criteria": (_criterion, "критериев"),
    "people": (_person, "человек"),
    "documents": (_document, "ссылок"),
}


async def update_project(project: Project, data: dict[str, Any]) -> None:
    """`data` — только присланные поля. Сначала проверяем всё, потом пишем."""
    ensure_open(project)
    values: dict[str, Any] = {}
    if "name" in data:
        values["name"] = required_text(data["name"], "Название")
    if "planned_start" in data:
        values["planned_start"] = sane_date(data["planned_start"])
    if "started_on" in data:
        if project.status != "running":
            raise ProjectConflict("Пилот ещё не запущен")
        if data["started_on"] is None:
            raise ProjectInvalid("Укажите дату запуска")
        if data["started_on"] > msk_today():
            raise ProjectInvalid("Дата запуска не может быть в будущем")
        values["started_on"] = sane_date(data["started_on"])
    for field, (clean, label) in _LISTS.items():
        if field in data:
            items = [item for item in map(clean, data[field]) if item is not None]
            if len(items) > MAX_LIST:
                raise ProjectInvalid(f"Не больше {MAX_LIST} {label}")
            values[field] = items
    _assign(project, values)


def _assign(row: Any, values: dict[str, Any]) -> None:
    for field, value in values.items():
        setattr(row, field, value)


async def delete_project(db: AsyncSession, project: Project, *, actor: User) -> None:
    if project.status != "preparation" and actor.role not in ("admin", "head"):
        raise ProjectForbidden("Удалить запущенный или завершённый проект может только руководитель")
    await db.delete(project)


async def _append(db: AsyncSession, project: Project, row: Any, label: str) -> None:
    rows = (await _rows(db, type(row), [project.id]))[project.id]
    if len(rows) >= MAX_ROWS:
        raise ProjectInvalid(f"Не больше {MAX_ROWS} {label}")
    row.project_id = project.id
    row.position = rows[-1].position + 1 if rows else 0
    db.add(row)


async def _child(db: AsyncSession, project: Project, model: Any, row_id: UUID, missing: str) -> Any:
    row = await db.get(model, row_id)
    if row is None or row.project_id != project.id:
        raise RowNotFound(missing)
    return row


def _apply_step(step: ProjectStep, data: dict[str, Any]) -> None:
    values = {k: sane_date(data[k]) for k in ("starts_on", "ends_on") if k in data}
    if "name" in data:
        values["name"] = required_text(data["name"], "Название этапа")
    if "responsible" in data:
        values["responsible"] = _optional(data["responsible"], "Ответственный")
    if "done" in data:
        values["done_at"] = (
            (step.done_at or datetime.now(timezone.utc)) if data["done"] else None
        )
    starts_on = values.get("starts_on", step.starts_on)
    ends_on = values.get("ends_on", step.ends_on)
    if starts_on and ends_on and ends_on < starts_on:
        raise ProjectInvalid("Конец этапа раньше начала")
    _assign(step, values)


async def add_step(db: AsyncSession, project: Project, data: dict[str, Any]) -> None:
    ensure_open(project)
    step = ProjectStep()
    _apply_step(step, data)
    await _append(db, project, step, "этапов")


async def update_step(
    db: AsyncSession, project: Project, step_id: UUID, data: dict[str, Any]
) -> None:
    ensure_open(project)
    _apply_step(await _child(db, project, ProjectStep, step_id, "Этап не найден"), data)


async def delete_step(db: AsyncSession, project: Project, step_id: UUID) -> None:
    ensure_open(project)
    await db.delete(await _child(db, project, ProjectStep, step_id, "Этап не найден"))


def _apply_point(point: ProjectPoint, data: dict[str, Any]) -> None:
    values = {k: data[k] for k in ("status", "started_on") if k in data}
    sane_date(values.get("started_on"))
    if "name" in data:
        values["name"] = required_text(data["name"], "Название точки")
    if "note" in data:
        values["note"] = _optional(data["note"], "Заметка", MAX_NOTE)
    # Текст проблемы живёт, только пока статус — «Есть проблема».
    values["problem"] = None
    if values.get("status", point.status) == "problem":
        values["problem"] = _optional(
            data.get("problem", point.problem), "Что мешает", MAX_LONG_TEXT
        )
        if values["problem"] is None:
            raise ProjectInvalid("Напишите, что мешает")
    _assign(point, values)


async def add_point(db: AsyncSession, project: Project, data: dict[str, Any]) -> None:
    ensure_open(project)
    point = ProjectPoint()
    _apply_point(point, data)
    await _append(db, project, point, "точек")


async def update_point(
    db: AsyncSession, project: Project, point_id: UUID, data: dict[str, Any]
) -> None:
    ensure_open(project)
    _apply_point(await _child(db, project, ProjectPoint, point_id, "Точка не найдена"), data)


async def delete_point(db: AsyncSession, project: Project, point_id: UUID) -> None:
    ensure_open(project)
    await db.delete(await _child(db, project, ProjectPoint, point_id, "Точка не найдена"))
