"""Жизнь проекта: запуск, перевод в сделку, отказ, возврат в работу и
закрытие вместе с лидом.

Commit делает маршрут, поэтому отказ на любом шаге не оставляет ничего.
Проект и лид должны прийти из `ensure_project_access(write=True)`: она
блокирует строку лида, и из двух одновременных запросов второй видит
результат первого.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.automation.stage_change import CONTRACT_STAGE_MARKER
from app.leads.deal_items import normalize_items, set_deal_items
from app.leads.models import Lead
from app.leads.services import move_lead_stage
from app.pipelines.models import Pipeline, Stage
from app.projects.models import Project, ProjectPoint
from app.projects.rules import OPEN_STATUSES, msk_today
from app.projects.services import (
    MAX_LONG_TEXT,
    ProjectConflict,
    ProjectInvalid,
    RowNotFound,
    ensure_lead_active,
    ensure_may_open,
    log_event,
    one_open_project,
    required_text,
    sane_date,
)

NO_REASON = "Причина не указана"


async def _ensure_unfinished(db: AsyncSession, project: Project, lead: Lead) -> None:
    if project.status not in OPEN_STATUSES:
        raise ProjectConflict("Проект уже завершён")
    await ensure_lead_active(db, lead)


async def launch(
    db: AsyncSession,
    project: Project,
    *,
    started_on: date,
    working_point_ids: list[UUID],
    actor: User,
) -> Project:
    if project.status != "preparation":
        raise ProjectConflict("Пилот уже запущен или завершён")
    await ensure_lead_active(db, await db.get_one(Lead, project.lead_id))
    if started_on > msk_today():
        raise ProjectInvalid("Дата запуска не может быть в будущем")
    sane_date(started_on)
    wanted = set(working_point_ids)
    points = (await db.scalars(
        select(ProjectPoint).where(
            ProjectPoint.project_id == project.id, ProjectPoint.id.in_(wanted)
        )
    )).all()
    if len(points) != len(wanted):
        raise ProjectInvalid("Точка не найдена в этом проекте")

    project.status = "running"
    project.started_on = started_on
    for point in points:
        point.status = "working"
        point.started_on = started_on
        point.problem = None
    log_event(db, project, event="launched", actor_id=actor.id)
    return project


def finish(
    db: AsyncSession,
    project: Project,
    *,
    status: str,
    reason: str | None,
    actor_id: UUID | None,
) -> bool:
    """Единственное место, где проект завершается (`won` | `lost`). Уже
    завершённый не меняет и второй раз в ленту не пишет — вернёт False."""
    if project.status not in OPEN_STATUSES:
        return False
    project.status = status
    project.finished_at = datetime.now(timezone.utc)
    project.lost_reason = reason
    log_event(db, project, event=status, actor_id=actor_id)
    return True


async def close_with_lead(
    db: AsyncSession, lead: Lead, to_stage: Stage, *, actor_id: UUID | None
) -> None:
    """Лид закрыли — его незавершённый проект заканчивается тем же итогом."""
    # Запись этапа блокирует строку лида: проект, который создают или
    # возвращают в работу одновременно, к чтению уже будет виден.
    await db.flush()
    project = await db.scalar(
        select(Project)
        .where(Project.lead_id == lead.id, Project.status.in_(OPEN_STATUSES))
        .execution_options(populate_existing=True)
    )
    if project is None:
        return
    if to_stage.is_won:
        finish(db, project, status="won", reason=None, actor_id=actor_id)
    else:
        finish(
            db, project, status="lost", reason=lead.lost_reason or NO_REASON, actor_id=actor_id
        )


async def close_on_closed_stages(
    db: AsyncSession, pipeline_id: UUID, *, actor_id: UUID | None
) -> None:
    """Этап с лидами сделали закрывающим в настройках воронки: лиды закрылись
    без перехода, причины отказа при этом никто не указывал."""
    rows = await db.execute(
        select(Project, Stage.is_won)
        .join(Lead, Lead.id == Project.lead_id)
        .join(Stage, Stage.id == Lead.stage_id)
        .where(
            Stage.pipeline_id == pipeline_id,
            or_(Stage.is_won, Stage.is_lost),
            Project.status.in_(OPEN_STATUSES),
        )
        # Сначала лид, потом проект — тот же порядок, что у остальных путей.
        .order_by(Lead.id)
        .with_for_update(of=(Lead, Project))
        .execution_options(populate_existing=True)
    )
    for project, is_won in rows.all():
        finish(
            db, project, status="won" if is_won else "lost",
            reason=None if is_won else NO_REASON, actor_id=actor_id,
        )


async def _stages(db: AsyncSession, lead: Lead) -> list[Stage]:
    return list(await db.scalars(
        select(Stage).where(Stage.pipeline_id == lead.pipeline_id).order_by(Stage.position)
    ))


async def _deal_stage_id(db: AsyncSession, lead: Lead, stage_id: UUID | None) -> UUID | None:
    """Куда перевести лид. None — он уже на этапе договора или дальше либо
    стоит на выбранном этапе."""
    stages = await _stages(db, lead)
    current = next((s for s in stages if s.id == lead.stage_id), None)
    contract = next(
        (
            s for s in stages
            if not s.is_won and not s.is_lost and CONTRACT_STAGE_MARKER in s.name.casefold()
        ),
        None,
    )
    if current and contract and current.position >= contract.position:
        return None
    if stage_id is None:
        if contract is None:
            raise ProjectInvalid("Выберите этап")
        return contract.id

    target = await db.scalar(
        select(Stage)
        .join(Pipeline, Pipeline.id == Stage.pipeline_id)
        .where(Stage.id == stage_id, Pipeline.workspace_id == lead.workspace_id)
    )
    if target is None:
        raise RowNotFound("Этап воронки не найден")
    if target.is_lost:
        raise ProjectInvalid("Этап отказа для сделки не подходит")
    # Этап чужой воронки не пустит сам переход (`stage_wrong_pipeline`).
    if current and target.pipeline_id == current.pipeline_id:
        if target.id == current.id:
            return None
        if target.position < current.position:
            raise ProjectInvalid("Нельзя вернуть лид на более ранний этап")
    return target.id


async def convert(
    db: AsyncSession,
    project: Project,
    lead: Lead,
    *,
    deal_items: list[Any],
    commercial_model: str,
    stage_id: UUID | None,
    gate_skipped: bool,
    skip_reason: str | None,
    actor: User,
) -> Project:
    """Сделка — тот же лид. Не пустила проверка этапа
    (`StageTransitionBlocked`) — вызывающий не делает commit."""
    await _ensure_unfinished(db, project, lead)
    target_id = await _deal_stage_id(db, lead, stage_id)
    if gate_skipped:
        skip_reason = required_text(skip_reason, "Причина пропуска проверки", MAX_LONG_TEXT)

    # Без позиций у лида остаются его прежние.
    if normalize_items(deal_items):
        set_deal_items(lead, deal_items)
    lead.commercial_model = commercial_model
    if target_id is not None:
        await move_lead_stage(
            db, lead.workspace_id, actor.id, lead.id, target_id,
            gate_skipped=gate_skipped, skip_reason=skip_reason,
        )
    finish(db, project, status="won", reason=None, actor_id=actor.id)
    return project


async def decline(
    db: AsyncSession, project: Project, lead: Lead, *, reason: str, close_lead: bool, actor: User
) -> Project:
    reason = required_text(reason, "Причина отказа", MAX_LONG_TEXT)
    await _ensure_unfinished(db, project, lead)
    if close_lead:
        lost = next((s for s in await _stages(db, lead) if s.is_lost), None)
        if lost is None:
            raise ProjectInvalid("В воронке нет этапа отказа, закрыть лид нельзя")
        await move_lead_stage(
            db, lead.workspace_id, actor.id, lead.id, lost.id, lost_reason=reason
        )
    finish(db, project, status="lost", reason=reason, actor_id=actor.id)
    return project


async def resume(db: AsyncSession, project: Project, lead: Lead, *, actor: User) -> Project:
    """Дни считаются от прежней даты запуска, включая перерыв."""
    if project.status in OPEN_STATUSES:
        raise ProjectConflict("Проект уже в работе")
    await ensure_may_open(db, lead)
    async with one_open_project(db):
        project.status = "running" if project.started_on else "preparation"
        project.finished_at = None
        project.lost_reason = None
        log_event(db, project, event="resumed", actor_id=actor.id)
        lead.is_rotting_stage = False
    return project
