"""Папка клиента на Google Диске — маршруты.

Всё, что касается лида, лежит под `/leads/{lead_id}/drive` и закрыто общим
стражем: чужой лид отвечает 404, участник лида только смотрит.
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import current_user, require_admin_or_head
from app.auth.models import User
from app.db import get_db
from app.drive import services
from app.drive.schemas import (
    DriveLinkIn,
    DriveListingOut,
    DriveMatchesOut,
    DrivePickOut,
    FileGroup,
    LeadDriveOut,
)
from app.leads.access import ensure_lead_access, lead_access_guard, may_manage_lead

lead_router = APIRouter(
    prefix="/leads/{lead_id}/drive",
    tags=["drive"],
    dependencies=[Depends(lead_access_guard)],
)
router = APIRouter(prefix="/drive", tags=["drive"])

Db = Annotated[AsyncSession, Depends(get_db)]
CurrentUser = Annotated[User, Depends(current_user)]


def _folder_not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Папка не найдена")


@lead_router.get("", response_model=LeadDriveOut)
async def get_lead_drive(lead_id: UUID, db: Db, user: CurrentUser) -> LeadDriveOut:
    lead = await ensure_lead_access(db, lead_id=lead_id, user=user)
    return await services.lead_drive(db, lead, can_link=may_manage_lead(user, lead))


@lead_router.put("", response_model=LeadDriveOut)
async def link_lead_drive(
    lead_id: UUID, payload: DriveLinkIn, db: Db, user: CurrentUser
) -> LeadDriveOut:
    lead = await ensure_lead_access(db, lead_id=lead_id, user=user, write=True)
    try:
        await services.link_folder(db, lead, actor=user, folder_id=payload.folder_id)
    except services.FolderNotFound:
        raise _folder_not_found()
    except services.FolderNotLinkable:
        raise HTTPException(status_code=400, detail="Это общая папка. Выберите папку клиента внутри неё")
    await db.commit()
    return await services.lead_drive(db, lead, can_link=True)


@lead_router.delete("", response_model=LeadDriveOut)
async def unlink_lead_drive(lead_id: UUID, db: Db, user: CurrentUser) -> LeadDriveOut:
    lead = await ensure_lead_access(db, lead_id=lead_id, user=user, write=True)
    await services.unlink_folder(db, lead, actor=user)
    await db.commit()
    return await services.lead_drive(db, lead, can_link=True)


@lead_router.get("/items", response_model=DriveListingOut)
async def list_lead_files(
    lead_id: UUID,
    db: Db,
    user: CurrentUser,
    folder: Annotated[str | None, Query(max_length=128)] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    group: FileGroup | None = None,
) -> DriveListingOut:
    lead = await ensure_lead_access(db, lead_id=lead_id, user=user)
    try:
        return await services.list_files(db, lead, folder_id=folder, q=q, group=group)
    except services.FolderNotFound:
        raise _folder_not_found()


@lead_router.get("/folders", response_model=DrivePickOut)
async def pick_lead_folder(
    lead_id: UUID,
    db: Db,
    user: CurrentUser,
    parent: Annotated[str | None, Query(max_length=128)] = None,
    q: Annotated[str, Query(max_length=200)] = "",
) -> DrivePickOut:
    """Выбор папки. Это чтение, но нужно оно только для привязки, поэтому
    права — как на запись."""
    lead = await ensure_lead_access(db, lead_id=lead_id, user=user, write=True)
    try:
        return await services.pick_folder(db, lead, parent_id=parent, q=q)
    except services.FolderNotFound:
        raise _folder_not_found()


@router.get("/matches", response_model=DriveMatchesOut)
async def folder_matches(
    db: Db, user: Annotated[User, Depends(require_admin_or_head)]
) -> DriveMatchesOut:
    return await services.folder_matches(db, user.workspace_id)
