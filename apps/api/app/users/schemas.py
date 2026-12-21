"""Users domain Pydantic schemas — Sprint 2.4 G1."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


Role = Literal["admin", "head", "manager"]


class UserListItemOut(BaseModel):
    """Row shape for the «Команда» Settings table. Lighter than
    `UserOut` from auth/schemas.py — drops onboarding/profile noise
    that the team list doesn't need to render."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    name: str
    role: str
    can_access_lead_pool: bool = False
    last_login_at: datetime | None
    avatar_url: str | None = None
    # Отключён администратором: в списках выбора не показывать,
    # имя в истории — показывать.
    deactivated_at: datetime | None = None


class UserListOut(BaseModel):
    items: list[UserListItemOut]
    total: int


class UserInviteIn(BaseModel):
    email: EmailStr
    role: Role = "manager"


class UserInviteOut(BaseModel):
    """Returned both by `POST /invite` (fresh row) and the listing
    endpoint when a pending-invite row exists. `accepted_at` flips
    when the invitee signs in for the first time and the auth
    bootstrap inserts their User row — see services.mark_accepted."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    suggested_role: str
    invited_by_user_id: uuid.UUID | None
    created_at: datetime
    accepted_at: datetime | None
    # Что произошло с письмом: "invited" — ушло приглашение;
    # "sign_in_link" — аккаунт уже был, ушла ссылка для входа;
    # "not_sent" — аккаунт уже был, письмо отправить не вышло, человеку
    # надо просто зайти самому. Доступ во всех трёх случаях открыт.
    # None на строках из листинга — там мы про письмо ничего не знаем.
    email_outcome: str | None = None


class UserRoleUpdateIn(BaseModel):
    role: Role = Field(..., description="admin / head / manager")


class UserLeadPoolAccessUpdateIn(BaseModel):
    can_access_lead_pool: bool
