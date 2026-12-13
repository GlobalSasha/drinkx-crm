"""Company overview REST endpoints — Sprint CEO G4 (admin/head only).

  GET /api/company/summary?period=week|month   — incoming-lead pulse + sources + daily
  GET /api/company/attention                    — stuck leads + per-manager load
  GET /api/company/inflow                       — new leads by day / month and source
  GET /api/company/manager-speed                — per-manager handling speed, today / week
  GET /api/company/brands                       — active leads per brand
  GET /api/company/cities-products              — last 3 months by city and product
  GET /api/company/budget                       — potential budget by deal tier / month
  POST /api/company/budget/suggestions/{id}/accept|dismiss — head's decision on an AI suggestion
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_admin_or_head
from app.auth.models import User
from app.company import budget as budget_svc
from app.company import budget_suggestions as budget_sug_svc
from app.company import services as svc
from app.company.schemas import (
    BudgetSuggestionDecisionOut,
    CompanyBudgetOut,
    CompanyAttentionOut,
    CompanyBrandsOut,
    CompanyCitiesProductsOut,
    CompanyInflowOut,
    CompanyManagerSpeedOut,
    CompanyManagersOut,
    CompanySummaryOut,
)
from app.db import get_db

router = APIRouter(prefix="/company", tags=["company"])


@router.get("/summary", response_model=CompanySummaryOut)
async def company_summary(
    period: Annotated[str, Query()] = "week",
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanySummaryOut:
    try:
        data = await svc.summary(db, workspace_id=user.workspace_id, period=period)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return data  # type: ignore[return-value]


@router.get("/attention", response_model=CompanyAttentionOut)
async def company_attention(
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanyAttentionOut:
    data = await svc.attention(db, workspace_id=user.workspace_id)
    return data  # type: ignore[return-value]


@router.get("/managers", response_model=CompanyManagersOut)
async def company_managers(
    period: Annotated[str, Query()] = "week",
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanyManagersOut:
    try:
        data = await svc.managers(
            db, workspace_id=user.workspace_id, period=period, tz=user.timezone
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return data  # type: ignore[return-value]


@router.get("/inflow", response_model=CompanyInflowOut)
async def company_inflow(
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanyInflowOut:
    data = await svc.inflow(db, workspace_id=user.workspace_id, tz=user.timezone)
    return data  # type: ignore[return-value]


@router.get("/manager-speed", response_model=CompanyManagerSpeedOut)
async def company_manager_speed(
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanyManagerSpeedOut:
    data = await svc.manager_speed(db, workspace_id=user.workspace_id, tz=user.timezone)
    return data  # type: ignore[return-value]


@router.get("/brands", response_model=CompanyBrandsOut)
async def company_brands(
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanyBrandsOut:
    data = await svc.brands(db, workspace_id=user.workspace_id)
    return data  # type: ignore[return-value]


@router.get("/cities-products", response_model=CompanyCitiesProductsOut)
async def company_cities_products(
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanyCitiesProductsOut:
    data = await svc.cities_products(db, workspace_id=user.workspace_id)
    return data  # type: ignore[return-value]


@router.get("/budget", response_model=CompanyBudgetOut)
async def company_budget(
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> CompanyBudgetOut:
    data = await budget_svc.company_budget(db, workspace_id=user.workspace_id)
    return data  # type: ignore[return-value]


async def _decide(
    suggestion_id: uuid.UUID, accept: bool, db: AsyncSession, user: User
) -> BudgetSuggestionDecisionOut:
    lead_id = await budget_sug_svc.decide(
        db,
        workspace_id=user.workspace_id,
        suggestion_id=suggestion_id,
        user_id=user.id,
        accept=accept,
    )
    if lead_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Suggestion not found")
    await db.commit()
    return BudgetSuggestionDecisionOut(
        status="accepted" if accept else "dismissed", lead_id=lead_id
    )


@router.post("/budget/suggestions/{suggestion_id}/accept", response_model=BudgetSuggestionDecisionOut)
async def accept_budget_suggestion(
    suggestion_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> BudgetSuggestionDecisionOut:
    return await _decide(suggestion_id, True, db, user)


@router.post("/budget/suggestions/{suggestion_id}/dismiss", response_model=BudgetSuggestionDecisionOut)
async def dismiss_budget_suggestion(
    suggestion_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
    user: Annotated[User, Depends(require_admin_or_head)] = ...,
) -> BudgetSuggestionDecisionOut:
    return await _decide(suggestion_id, False, db, user)
