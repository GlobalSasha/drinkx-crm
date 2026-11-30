"""Business logic for the lead-source dictionary."""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.lead_sources import repositories as repo
from app.lead_sources.models import LeadSource
from app.lead_sources.schemas import LeadSourceCreateIn, LeadSourceUpdateIn


class LeadSourceNotFound(Exception):
    pass


class LeadSourceNameConflict(Exception):
    """A source with this name already exists in the workspace."""


class LeadSourceUtmKeyConflict(Exception):
    """Another source in the workspace already owns this site tag."""


class LeadSourceIsSystem(Exception):
    """System sources (Яндекс Директ, Сайт) cannot be deleted."""


def _norm_utm_key(value: str | None) -> str | None:
    """Trim + lower-case; blank → None (no auto-match)."""
    if value is None:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


async def _ensure_utm_key_free(
    db: AsyncSession, *, workspace_id: uuid.UUID, utm_key: str | None, own_id: uuid.UUID | None
) -> None:
    if utm_key is None:
        return
    clash = await repo.get_by_utm_key(db, workspace_id=workspace_id, utm_key=utm_key)
    if clash is not None and clash.id != own_id:
        raise LeadSourceUtmKeyConflict(utm_key)


async def match_utm_source(
    db: AsyncSession, *, workspace_id: uuid.UUID, utm_source: str | None
) -> uuid.UUID | None:
    """Active lead source whose site tag equals `utm_source`, else None."""
    key = _norm_utm_key(utm_source)
    if key is None:
        return None
    source = await repo.get_by_utm_key(
        db, workspace_id=workspace_id, utm_key=key, active_only=True
    )
    return source.id if source is not None else None


async def list_sources(
    db: AsyncSession, *, workspace_id: uuid.UUID, active_only: bool = False
) -> list[LeadSource]:
    return await repo.list_sources(db, workspace_id=workspace_id, active_only=active_only)


async def create_source(
    db: AsyncSession, *, workspace_id: uuid.UUID, payload: LeadSourceCreateIn
) -> LeadSource:
    name = payload.name.strip()
    if await repo.get_by_name(db, workspace_id=workspace_id, name=name):
        raise LeadSourceNameConflict(name)
    utm_key = _norm_utm_key(payload.utm_key)
    await _ensure_utm_key_free(db, workspace_id=workspace_id, utm_key=utm_key, own_id=None)
    source = LeadSource(
        workspace_id=workspace_id,
        name=name,
        is_paid=payload.is_paid,
        sort_order=payload.sort_order,
        is_system=False,
        utm_key=utm_key,
    )
    return await repo.create_source(db, source)


async def update_source(
    db: AsyncSession,
    *,
    source_id: uuid.UUID,
    workspace_id: uuid.UUID,
    payload: LeadSourceUpdateIn,
) -> LeadSource:
    source = await repo.get_source(db, source_id=source_id, workspace_id=workspace_id)
    if source is None:
        raise LeadSourceNotFound(source_id)

    if payload.name is not None:
        name = payload.name.strip()
        if name != source.name:
            clash = await repo.get_by_name(db, workspace_id=workspace_id, name=name)
            if clash is not None and clash.id != source.id:
                raise LeadSourceNameConflict(name)
        source.name = name
    if payload.is_active is not None:
        source.is_active = payload.is_active
    if payload.is_paid is not None:
        source.is_paid = payload.is_paid
    if payload.sort_order is not None:
        source.sort_order = payload.sort_order
    if "utm_key" in payload.model_fields_set:
        utm_key = _norm_utm_key(payload.utm_key)
        await _ensure_utm_key_free(
            db, workspace_id=workspace_id, utm_key=utm_key, own_id=source.id
        )
        source.utm_key = utm_key

    await db.flush()
    return source


async def delete_source(
    db: AsyncSession, *, source_id: uuid.UUID, workspace_id: uuid.UUID
) -> None:
    source = await repo.get_source(db, source_id=source_id, workspace_id=workspace_id)
    if source is None:
        raise LeadSourceNotFound(source_id)
    if source.is_system:
        raise LeadSourceIsSystem(source_id)
    await db.delete(source)
    await db.flush()
