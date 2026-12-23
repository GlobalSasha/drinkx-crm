"""Проекты (пилоты) — маршруты.

Всё под `/leads/{lead_id}/projects` закрыто общим стражем лида. У маршрутов
`/projects/{project_id}` лида в пути нет, право проверяет
`services.ensure_project_access`.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import current_user
from app.auth.models import User
from app.automation.stage_change import StageTransitionBlocked
from app.db import get_db
from app.leads.access import ensure_lead_access, lead_access_guard
from app.leads.models import Lead
from app.leads.schemas import GateViolationOut, MoveStageBlockedDetail
from app.projects import lifecycle, services
from app.projects.models import Project
from app.projects.schemas import (
    ConvertIn,
    DeclineIn,
    LaunchIn,
    Person,
    PointCreateIn,
    PointPatchIn,
    ProjectBrief,
    ProjectCreateIn,
    ProjectListOut,
    ProjectMarkOut,
    ProjectOut,
    ProjectPatchIn,
    StepCreateIn,
    StepPatchIn,
)

lead_router = APIRouter(
    prefix="/leads/{lead_id}/projects",
    tags=["projects"],
    dependencies=[Depends(lead_access_guard)],
)
router = APIRouter(prefix="/projects", tags=["projects"])

Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]


@contextmanager
def http_errors() -> Iterator[None]:
    """Отказы сервиса — в HTTP. Непройденная проверка этапа отвечает тем же
    телом, что `POST /leads/{id}/move-stage`."""
    try:
        yield
    except services.ProjectError as exc:
        raise HTTPException(exc.status_code, detail=str(exc)) from exc
    except StageTransitionBlocked as exc:
        detail = MoveStageBlockedDetail(
            message="Stage transition blocked by gate criteria",
            violations=[
                GateViolationOut(code=v.code, message=v.message, hard=v.hard)
                for v in exc.violations
            ],
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail=detail.model_dump()) from exc


async def _change(
    db: AsyncSession,
    user: User,
    project_id: UUID,
    change: Callable[[Project, Lead], Awaitable[object]],
) -> ProjectOut:
    """Общий путь правки: право на запись, изменение, commit, свежий проект.
    Сделка и отказ двигают лид по этапам, а письма автоматизаций, как в
    move_stage, уходят после commit."""
    from app.automation_builder.dispatch import (
        collect_pending_email_dispatches,
        flush_pending_email_dispatches,
    )

    project, lead = await services.ensure_project_access(
        db, project_id=project_id, user=user, write=True
    )
    async with collect_pending_email_dispatches() as pending_emails:
        with http_errors():
            await change(project, lead)
        await db.commit()

    await flush_pending_email_dispatches(pending_emails)
    return await services.project_out(db, project, lead, user)


@lead_router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    lead_id: UUID, payload: ProjectCreateIn, db: Db, user: CurrentUser
) -> ProjectOut:
    # Как в move_stage: письма автоматизаций уходят после commit.
    from app.automation_builder.dispatch import (
        collect_pending_email_dispatches,
        flush_pending_email_dispatches,
    )

    lead = await ensure_lead_access(db, lead_id=lead_id, user=user, write=True)
    async with collect_pending_email_dispatches() as pending_emails:
        with http_errors():
            project = await services.create_project(
                db,
                lead,
                actor=user,
                name=payload.name,
                planned_start=payload.planned_start,
                move_to_pilot=payload.move_to_pilot,
            )
        await db.commit()

    await flush_pending_email_dispatches(pending_emails)
    return await services.project_out(db, project, lead, user)


@lead_router.get("", response_model=list[ProjectBrief])
async def list_lead_projects(lead_id: UUID, db: Db, user: CurrentUser) -> list[ProjectBrief]:
    lead = await ensure_lead_access(db, lead_id=lead_id, user=user)
    return await services.lead_projects(db, lead)


@router.get("", response_model=ProjectListOut)
async def list_projects(
    db: Db,
    user: CurrentUser,
    tab: Literal["active", "finished"] = "active",
    manager_id: UUID | None = None,
) -> ProjectListOut:
    """`manager_id` действует только у руководителя и администратора."""
    items = await services.list_projects(
        db, user, finished=tab == "finished", manager_id=manager_id
    )
    return ProjectListOut(items=items)


@router.get("/marks", response_model=dict[UUID, ProjectMarkOut])
async def project_marks(db: Db, user: CurrentUser) -> dict[UUID, ProjectMarkOut]:
    """Метки для карточек воронки: лид → его незавершённый проект."""
    return await services.project_marks(db, user)


@router.get("/people", response_model=list[Person])
async def known_people(db: Db, user: CurrentUser) -> list[Person]:
    return await services.known_people(db, user)


@router.get("/{project_id}", response_model=ProjectOut)
async def get_project(project_id: UUID, db: Db, user: CurrentUser) -> ProjectOut:
    project, lead = await services.ensure_project_access(db, project_id=project_id, user=user)
    return await services.project_out(db, project, lead, user)


@router.patch("/{project_id}", response_model=ProjectOut)
async def patch_project(
    project_id: UUID, payload: ProjectPatchIn, db: Db, user: CurrentUser
) -> ProjectOut:
    data = payload.model_dump(exclude_unset=True)
    return await _change(db, user, project_id, lambda p, _: services.update_project(p, data))


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: UUID, db: Db, user: CurrentUser) -> None:
    project, _ = await services.ensure_project_access(
        db, project_id=project_id, user=user, write=True
    )
    with http_errors():
        await services.delete_project(db, project, actor=user)
    await db.commit()


@router.post(
    "/{project_id}/steps", response_model=ProjectOut, status_code=status.HTTP_201_CREATED
)
async def add_step(
    project_id: UUID, payload: StepCreateIn, db: Db, user: CurrentUser
) -> ProjectOut:
    data = payload.model_dump(exclude_unset=True)
    return await _change(db, user, project_id, lambda p, _: services.add_step(db, p, data))


@router.patch("/{project_id}/steps/{step_id}", response_model=ProjectOut)
async def patch_step(
    project_id: UUID, step_id: UUID, payload: StepPatchIn, db: Db, user: CurrentUser
) -> ProjectOut:
    data = payload.model_dump(exclude_unset=True)
    return await _change(
        db, user, project_id, lambda p, _: services.update_step(db, p, step_id, data)
    )


@router.delete("/{project_id}/steps/{step_id}", response_model=ProjectOut)
async def delete_step(project_id: UUID, step_id: UUID, db: Db, user: CurrentUser) -> ProjectOut:
    return await _change(db, user, project_id, lambda p, _: services.delete_step(db, p, step_id))


@router.post(
    "/{project_id}/points", response_model=ProjectOut, status_code=status.HTTP_201_CREATED
)
async def add_point(
    project_id: UUID, payload: PointCreateIn, db: Db, user: CurrentUser
) -> ProjectOut:
    data = payload.model_dump(exclude_unset=True)
    return await _change(db, user, project_id, lambda p, _: services.add_point(db, p, data))


@router.patch("/{project_id}/points/{point_id}", response_model=ProjectOut)
async def patch_point(
    project_id: UUID, point_id: UUID, payload: PointPatchIn, db: Db, user: CurrentUser
) -> ProjectOut:
    data = payload.model_dump(exclude_unset=True)
    return await _change(
        db, user, project_id, lambda p, _: services.update_point(db, p, point_id, data)
    )


@router.delete("/{project_id}/points/{point_id}", response_model=ProjectOut)
async def delete_point(project_id: UUID, point_id: UUID, db: Db, user: CurrentUser) -> ProjectOut:
    return await _change(db, user, project_id, lambda p, _: services.delete_point(db, p, point_id))


@router.post("/{project_id}/launch", response_model=ProjectOut)
async def launch(project_id: UUID, payload: LaunchIn, db: Db, user: CurrentUser) -> ProjectOut:
    return await _change(
        db, user, project_id,
        lambda p, _: lifecycle.launch(db, p, actor=user, **dict(payload)),
    )


@router.post("/{project_id}/convert", response_model=ProjectOut)
async def convert(project_id: UUID, payload: ConvertIn, db: Db, user: CurrentUser) -> ProjectOut:
    """409 с `violations` — проверка этапа не пустила, не изменилось ничего."""
    return await _change(
        db, user, project_id,
        lambda p, lead: lifecycle.convert(db, p, lead, actor=user, **dict(payload)),
    )


@router.post("/{project_id}/decline", response_model=ProjectOut)
async def decline(project_id: UUID, payload: DeclineIn, db: Db, user: CurrentUser) -> ProjectOut:
    return await _change(
        db, user, project_id,
        lambda p, lead: lifecycle.decline(db, p, lead, actor=user, **dict(payload)),
    )


@router.post("/{project_id}/resume", response_model=ProjectOut)
async def resume(project_id: UUID, db: Db, user: CurrentUser) -> ProjectOut:
    return await _change(
        db, user, project_id, lambda p, lead: lifecycle.resume(db, p, lead, actor=user)
    )
