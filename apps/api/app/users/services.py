"""Users domain services — Sprint 2.4 G1.

Three operations live here:
  - list workspace users (read by any role)
  - invite a new team member by email (admin + head at the router;
    head may not hand out the admin role)
  - change a user's role (admin-only at the router) — defensive
    against demoting the last admin to keep the workspace
    bootstrappable.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User, UserInvite
from app.users import repositories as repo
from app.users.supabase_admin import (
    InviteOutcome,
    SupabaseInviteError,
    send_invite_email,
)

log = structlog.get_logger()

VALID_ROLES = ("admin", "head", "manager")


# ---------------------------------------------------------------------------
# Custom exceptions — router maps to HTTP
# ---------------------------------------------------------------------------

class UserNotFound(Exception):
    """404."""


class InvalidRole(Exception):
    """400 — the role string isn't one of admin/head/manager."""


class LastAdminRefusal(Exception):
    """409 — refuse to demote the workspace's last admin. Without
    this guard, the workspace could end up with zero admins, leaving
    no one able to invite / promote / settings."""


class InviteSendFailed(Exception):
    """502 — the row was created but Supabase didn't deliver. The
    invite stays in `user_invites` table; admin can retry."""


class RoleEscalation(Exception):
    """403 — the actor tried to hand out a role above their own.
    A head can bring in managers and other heads, but minting an
    admin stays with the admins: admin owns billing, the audit log
    and the last-admin guard, so an invite must not be a back door
    into it."""


class CannotDeleteSelf(Exception):
    """400 — admin can't delete their own user row."""


class DeleteResult:
    """Container for delete_user() so the router can audit-log + return
    a structured response. `freed_leads` is how many active leads
    were reassigned back to the pool."""

    def __init__(
        self, *, email: str, name: str, role: str, freed_leads: int, freed_tasks: int = 0
    ):
        self.email = email
        self.name = name
        self.role = role
        self.freed_leads = freed_leads
        self.freed_tasks = freed_tasks


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

async def list_users(
    session: AsyncSession, *, workspace_id: uuid.UUID
) -> tuple[list[User], int]:
    return await repo.list_for_workspace(session, workspace_id=workspace_id)


async def list_invites(
    session: AsyncSession, *, workspace_id: uuid.UUID
) -> Iterable[UserInvite]:
    return await repo.list_invites_for_workspace(
        session, workspace_id=workspace_id
    )


# ---------------------------------------------------------------------------
# Writes
# ---------------------------------------------------------------------------

async def invite_user(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    invited_by_user_id: uuid.UUID,
    actor_role: str,
    email: str,
    role: str,
) -> tuple[UserInvite, InviteOutcome]:
    """Send the magic-link via Supabase + persist a UserInvite row.

    Idempotent: if an invite for this (workspace, email) pair
    already exists, return the existing row (re-send the magic-link
    too — the inviter's intent is «invite this person», whether or
    not we've tried before).

    `actor_role` is the inviter's own role. Only an admin may invite
    someone as admin — a head inviting an admin raises RoleEscalation
    rather than quietly downgrading the request.

    Returns the row plus what happened to the email, so the caller can
    tell the inviter whether anything actually landed in the inbox.

    Caller commits.
    """
    if role not in VALID_ROLES:
        raise InvalidRole(role)

    if actor_role != "admin" and role == "admin":
        raise RoleEscalation(role)

    existing = await repo.get_invite_by_email(
        session, workspace_id=workspace_id, email=email
    )

    # Re-send the magic-link first; if Supabase chokes we don't
    # want to have created a row that's a lie. «Аккаунт уже есть» —
    # не отказ: доступ даёт строка ниже, а не письмо.
    try:
        outcome = await send_invite_email(email=email)
    except SupabaseInviteError as exc:
        raise InviteSendFailed(str(exc)) from exc

    if existing is not None:
        # Re-inviting must also restore access after a former member was
        # deleted. The row is unique per workspace/email, so turn the
        # historical acceptance back into a pending invitation.
        #
        # `expires_at` MUST be reset here too. Without it, re-inviting
        # someone whose original invite already expired (14 days is easy
        # to miss) looks like success — 201, "письмо отправлено" — but the
        # gate in auth/services.py still sees a stale `expires_at` and
        # keeps rejecting them with InviteRequired forever, no matter how
        # many times the admin re-invites. Found by workflow review before
        # this path ever ran in prod (send_invite_email used to 404 first).
        existing.accepted_at = None
        existing.invited_by_user_id = invited_by_user_id
        existing.suggested_role = role
        existing.expires_at = datetime.now(timezone.utc) + timedelta(days=14)
        await session.flush()
        return existing, outcome

    created = await repo.create_invite(
        session,
        workspace_id=workspace_id,
        invited_by_user_id=invited_by_user_id,
        email=email,
        suggested_role=role,
    )
    return created, outcome


async def change_role(
    session: AsyncSession,
    *,
    target_user_id: uuid.UUID,
    new_role: str,
    workspace_id: uuid.UUID,
) -> User:
    """Promote / demote the target user. Defensive:
      - role must be admin / head / manager
      - if the target is currently admin AND would become non-admin
        AND they're the LAST admin in the workspace, refuse with
        LastAdminRefusal (router → 409). Forces the inviter to
        promote someone else first.
    Caller commits."""
    if new_role not in VALID_ROLES:
        raise InvalidRole(new_role)

    user = await repo.get_by_id(
        session, user_id=target_user_id, workspace_id=workspace_id
    )
    if user is None:
        raise UserNotFound(str(target_user_id))

    if user.role == "admin" and new_role != "admin":
        admin_count = await repo.count_admins(
            session, workspace_id=workspace_id
        )
        if admin_count <= 1:
            raise LastAdminRefusal()

    return await repo.update_role(session, user=user, role=new_role)


async def delete_user(
    session: AsyncSession,
    *,
    target_user_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    workspace_id: uuid.UUID,
) -> DeleteResult:
    """Отключить сотрудника (решение 21.12.2026: отключать, а не удалять).

    Строка пользователя остаётся, поэтому его имя не пропадает из истории —
    раньше удаление стирало автора у всех записей, и лента писала
    «Менеджер». Отключённый не входит в CRM и не виден в списках выбора.

    Guards:
      - cannot disable yourself  → CannotDeleteSelf
      - cannot disable last active admin → LastAdminRefusal
      - target must exist in workspace → UserNotFound

    Side effects: его лиды в работе возвращаются в базу; открытые задачи
    по лидам остаются без исполнителя (их делает владелец лида); из
    участников лидов он выходит. Повторный вызов ничего не меняет.
    Caller commits.
    """
    if target_user_id == actor_user_id:
        raise CannotDeleteSelf()

    user = await repo.get_by_id(
        session, user_id=target_user_id, workspace_id=workspace_id
    )
    if user is None:
        raise UserNotFound(str(target_user_id))

    if user.role == "admin" and user.deactivated_at is None:
        admin_count = await repo.count_admins(
            session, workspace_id=workspace_id
        )
        if admin_count <= 1:
            raise LastAdminRefusal()

    snapshot = DeleteResult(
        email=user.email,
        name=user.name,
        role=user.role,
        freed_leads=await repo.return_leads_to_pool(
            session,
            user_id=target_user_id,
            workspace_id=workspace_id,
        ),
        freed_tasks=await repo.release_work(
            session, user_id=target_user_id, workspace_id=workspace_id
        ),
    )
    if user.deactivated_at is None:
        user.deactivated_at = datetime.now(timezone.utc)
    await session.flush()
    return snapshot


async def reactivate_user(
    session: AsyncSession,
    *,
    target_user_id: uuid.UUID,
    workspace_id: uuid.UUID,
) -> User:
    """Вернуть доступ отключённому сотруднику. Лиды и задачи сами не
    возвращаются — их раздают заново. Caller commits."""
    user = await repo.get_by_id(
        session, user_id=target_user_id, workspace_id=workspace_id
    )
    if user is None:
        raise UserNotFound(str(target_user_id))
    user.deactivated_at = None
    await session.flush()
    return user
