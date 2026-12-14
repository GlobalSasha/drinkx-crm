"""Automation Builder REST endpoints — Sprint 2.5 G1.

Surface (mounted at `/api/automations`):
  GET    /api/automations               — list (any role; managers may
                                          want to see what's configured)
  POST   /api/automations               — create (admin/head)
  PATCH  /api/automations/{id}          — update (admin/head)
  DELETE /api/automations/{id}          — delete (admin/head)
  GET    /api/automations/{id}/runs     — recent run history (any role)
  GET    /api/automations/runs/{run_id}/steps — per-step grid (any role)
  POST   /api/automations/{id}/test     — test-fire against a lead
                                          (admin/head; plan 015)
  POST   /api/automations/runs/{run_id}/rerun — re-schedule a
                                          stranded/failed run's steps
                                          (admin/head; plan 015)
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.audit import log as log_audit_event
from app.auth.dependencies import current_user, require_admin_or_head
from app.auth.models import User
from app.automation_builder import services as svc
from app.automation_builder.dispatch import (
    collect_pending_email_dispatches,
    flush_pending_email_dispatches,
)
from app.automation_builder.schemas import (
    AutomationCreate,
    AutomationOut,
    AutomationRunOut,
    AutomationStepRunOut,
    AutomationTestFireRequest,
    AutomationUpdate,
)
from app.db import get_db


router = APIRouter(prefix="/automations", tags=["automations"])


@router.get("", response_model=list[AutomationOut])
async def list_automations_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> list[AutomationOut]:
    rows = await svc.list_automations(db, workspace_id=user.workspace_id)
    return [AutomationOut.model_validate(r) for r in rows]


@router.post(
    "",
    response_model=AutomationOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_automation_endpoint(
    payload: AutomationCreate,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> AutomationOut:
    try:
        automation = await svc.create_automation(
            db,
            workspace_id=user.workspace_id,
            created_by=user.id,
            name=payload.name,
            trigger=payload.trigger,
            trigger_config_json=payload.trigger_config_json,
            condition_json=payload.condition_json,
            action_type=payload.action_type,
            action_config_json=payload.action_config_json,
            steps_json=(
                [s.model_dump() for s in payload.steps_json]
                if payload.steps_json is not None
                else None
            ),
            is_active=payload.is_active,
        )
    except svc.InvalidTrigger as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_trigger", "message": f"Неизвестный триггер: {exc}"},
        ) from exc
    except svc.InvalidAction as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_action", "message": f"Неизвестное действие: {exc}"},
        ) from exc
    except svc.InvalidActionConfig as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_action_config",
                "message": f"Конфигурация действия неполная: {exc}",
            },
        ) from exc
    except svc.InvalidSteps as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_steps",
                "message": f"Шаги цепочки некорректны: {exc}",
            },
        ) from exc
    except svc.UnsupportedTemplateChannel as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "unsupported_template_channel",
                "message": f"Канал шаблона пока не поддерживается автоматизациями: {exc}",
            },
        ) from exc

    await log_audit_event(
        db,
        workspace_id=user.workspace_id,
        user_id=user.id,
        action="automation.create",
        entity_type="automation",
        entity_id=automation.id,
        delta={
            "name": automation.name,
            "trigger": automation.trigger,
            "action_type": automation.action_type,
            "steps_count": len(automation.steps_json or []) or None,
        },
    )
    await db.commit()
    return AutomationOut.model_validate(automation)


@router.patch("/{automation_id}", response_model=AutomationOut)
async def update_automation_endpoint(
    automation_id: uuid.UUID,
    payload: AutomationUpdate,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> AutomationOut:
    sent = payload.model_fields_set
    try:
        automation = await svc.update_automation(
            db,
            automation_id=automation_id,
            workspace_id=user.workspace_id,
            name=payload.name,
            trigger=payload.trigger,
            trigger_config_json=payload.trigger_config_json,
            trigger_config_set="trigger_config_json" in sent,
            condition_json=payload.condition_json,
            condition_set="condition_json" in sent,
            action_type=payload.action_type,
            action_config_json=payload.action_config_json,
            steps_json=(
                [s.model_dump() for s in payload.steps_json]
                if payload.steps_json is not None
                else None
            ),
            steps_set="steps_json" in sent,
            is_active=payload.is_active,
        )
    except svc.AutomationNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="automation not found",
        ) from exc
    except svc.InvalidTrigger as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_trigger", "message": f"Неизвестный триггер: {exc}"},
        ) from exc
    except svc.InvalidAction as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"code": "invalid_action", "message": f"Неизвестное действие: {exc}"},
        ) from exc
    except svc.InvalidActionConfig as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_action_config",
                "message": f"Конфигурация действия неполная: {exc}",
            },
        ) from exc
    except svc.InvalidSteps as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid_steps",
                "message": f"Шаги цепочки некорректны: {exc}",
            },
        ) from exc
    except svc.UnsupportedTemplateChannel as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "unsupported_template_channel",
                "message": f"Канал шаблона пока не поддерживается автоматизациями: {exc}",
            },
        ) from exc

    await log_audit_event(
        db,
        workspace_id=user.workspace_id,
        user_id=user.id,
        action="automation.update",
        entity_type="automation",
        entity_id=automation.id,
        delta=payload.model_dump(exclude_unset=True),
    )
    await db.commit()
    return AutomationOut.model_validate(automation)


@router.delete(
    "/{automation_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_automation_endpoint(
    automation_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> None:
    try:
        await svc.delete_automation(
            db,
            automation_id=automation_id,
            workspace_id=user.workspace_id,
        )
    except svc.AutomationNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="automation not found",
        ) from exc

    await log_audit_event(
        db,
        workspace_id=user.workspace_id,
        user_id=user.id,
        action="automation.delete",
        entity_type="automation",
        entity_id=automation_id,
    )
    await db.commit()


@router.get(
    "/{automation_id}/runs", response_model=list[AutomationRunOut]
)
async def list_automation_runs_endpoint(
    automation_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=200),
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> list[AutomationRunOut]:
    rows = await svc.list_runs(
        db,
        automation_id=automation_id,
        workspace_id=user.workspace_id,
        limit=limit,
    )
    return [AutomationRunOut.model_validate(r) for r in rows]


@router.get(
    "/runs/{run_id}/steps", response_model=list[AutomationStepRunOut]
)
async def list_automation_step_runs_endpoint(
    run_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(current_user)] = ...,
) -> list[AutomationStepRunOut]:
    """Per-step grid for a single parent run — Sprint 2.7 G2.

    The RunsDrawer expands a parent run row to show the chain's
    state: which steps fired, which are still scheduled, which
    failed. Workspace-scoped through the automation join."""
    rows = await svc.list_step_runs_for_run(
        db,
        automation_run_id=run_id,
        workspace_id=user.workspace_id,
    )
    return [AutomationStepRunOut.model_validate(r) for r in rows]


@router.post(
    "/{automation_id}/test", response_model=AutomationRunOut
)
async def test_fire_automation_endpoint(
    automation_id: uuid.UUID,
    payload: AutomationTestFireRequest,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> AutomationRunOut:
    """Fire an automation's chain against a chosen lead — plan 015
    author/debug loop. Runs through the same dispatch path as a real
    trigger; see `svc.test_fire` for the dry-run contract."""
    # BUG-43: без сборщика письмо шага «Отправить шаблон» молча терялось
    # (`no_collector_in_scope`). Письма копятся здесь и уходят после commit —
    # так же, как при живом срабатывании.
    async with collect_pending_email_dispatches() as pending_emails:
        try:
            run = await svc.test_fire(
                db,
                workspace_id=user.workspace_id,
                automation_id=automation_id,
                lead_id=payload.lead_id,
            )
        except svc.AutomationNotFound as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="automation not found",
            ) from exc
        except svc.LeadNotFound as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="lead not found",
            ) from exc

        await log_audit_event(
            db,
            workspace_id=user.workspace_id,
            user_id=user.id,
            action="automation.test_fire",
            entity_type="automation",
            entity_id=automation_id,
            delta={"lead_id": str(payload.lead_id), "run_status": run.status},
        )
        await db.commit()
        out = AutomationRunOut.model_validate(run)

    await flush_pending_email_dispatches(pending_emails)
    return out


@router.post(
    "/runs/{run_id}/rerun", response_model=AutomationRunOut
)
async def rerun_automation_run_endpoint(
    run_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> AutomationRunOut:
    """Re-schedule a stranded/failed run's steps for the scheduler to
    pick up — plan 015 operator recovery path."""
    try:
        run = await svc.rerun_run(
            db,
            workspace_id=user.workspace_id,
            run_id=run_id,
        )
    except svc.RunNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="run not found",
        ) from exc

    await log_audit_event(
        db,
        workspace_id=user.workspace_id,
        user_id=user.id,
        action="automation.rerun",
        entity_type="automation_run",
        entity_id=run_id,
        delta={"run_status": run.status},
    )
    await db.commit()
    return AutomationRunOut.model_validate(run)
