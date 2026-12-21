"""Auth domain services — workspace bootstrap and user upsert.

Hotfix 2026-05-08: single-workspace model. DrinkX needs ONE shared
workspace for the entire team — every user signs in into the same
data plane (same lead pool, same pipelines, same notifications).
The first user creates the workspace. Once it exists, a new user may
join only when an admin has created a pending invite for their email.
Existing users keep signing in normally.

The previous behavior (a workspace per user) was creating
disconnected silos as soon as a second team member signed in —
they'd land in an empty workspace with no leads.

Sprint 2.5 G4 added the invite accept-flow: after the user is
located/created, look for a matching UserInvite row with
`accepted_at IS NULL` and flip it. Notifies the inviter via
`safe_notify(kind="invite_accepted")` — fits the same transaction
boundary as the user upsert, so an inviter ping never lands without
the corresponding `accepted_at` write (and vice versa).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import TokenClaims
from app.auth.models import User, UserInvite, Workspace
from app.config import get_settings
from app.notifications.services import safe_notify
from app.pipelines.models import DEFAULT_STAGES, Pipeline, Stage

VALID_INVITE_ROLES = ("admin", "head", "manager")


class UserDeactivated(Exception):
    """Доступ сотрудника отключён администратором (403)."""


class InviteRequired(Exception):
    """The identity is valid, but this workspace did not invite it."""


async def _apply_pending_invite(
    session: AsyncSession, *, user: User
) -> None:
    """Sprint 2.5 G4. Mark a matching pending invite as accepted and
    ping the inviter. Idempotent — re-runs on subsequent sign-ins are
    no-ops because `accepted_at IS NULL` filters out the now-accepted
    row.

    The notification path goes through `safe_notify`, which means:
      - Sprint 2.5 G2 dedupe applies — a second ping of the same kind
        within an hour silently skips (admin invited several people
        in a row → only the first acceptance pings; the rest go to
        the audit log, not the bell).
      - `invited_by_user_id` is nullable (FK SET NULL on user delete);
        we skip the notify call when it's None instead of letting
        Notification.user_id NOT NULL fail.

    Caller controls the transaction boundary — we only set the
    column and stage the notification row; flush happens via the
    parent `upsert_user_from_token`.
    """
    now = datetime.now(timezone.utc)
    res = await session.execute(
        select(UserInvite)
        .where(
            UserInvite.email == user.email,
            UserInvite.workspace_id == user.workspace_id,
            UserInvite.accepted_at.is_(None),
            # Plan 023: an expired invite is no longer a valid grant. Legacy
            # rows with NULL expires_at stay valid (never expire).
            or_(UserInvite.expires_at.is_(None), UserInvite.expires_at > now),
        )
        .limit(1)
    )
    invite = res.scalar_one_or_none()
    if invite is None:
        return

    invite.accepted_at = datetime.now(timezone.utc)

    if invite.invited_by_user_id is None:
        # Inviter was removed; row stays as a historical breadcrumb.
        return

    await safe_notify(
        session,
        workspace_id=invite.workspace_id,
        user_id=invite.invited_by_user_id,
        kind="invite_accepted",
        title="Приглашение принято",
        body=f"{user.name or user.email} принял приглашение в workspace",
        lead_id=None,
    )


async def upsert_user_from_token(session: AsyncSession, claims: TokenClaims) -> User:
    """Look up or create the User identified by the JWT claims.

    First user to sign in:
      - Creates the shared Workspace (name from settings.workspace_name)
      - Creates the bootstrap Pipeline + 12 stages
      - User joins as role='admin'

    Every subsequent new user:
      - Must have a pending invite for the same email and workspace
      - Joins the EXISTING shared workspace (oldest by created_at)
      - Receives the role selected by the inviter

    Existing users:
      - Continue to sign in without needing a fresh invite
    """
    # 1. Try to find by Supabase user id
    result = await session.execute(
        select(User).where(User.supabase_user_id == claims.sub)
    )
    user = result.scalar_one_or_none()

    if user is None:
        # 2. Or by email (e.g. they signed in via different OAuth at the same
        #    address). Compare case-insensitively — stored emails are
        #    lower-cased, but the IdP claim may carry mixed case (plan 023).
        result = await session.execute(
            select(User).where(func.lower(User.email) == claims.email.lower().strip())
        )
        user = result.scalar_one_or_none()

    if user is not None:
        # Отключённый администратором сотрудник не входит, даже со старой
        # сессией: проверка идёт на каждом запросе (current_user).
        if user.deactivated_at is not None:
            raise UserDeactivated(user.email)
        # Update mutable fields and last_login
        if user.supabase_user_id is None:
            user.supabase_user_id = claims.sub
        if claims.name and not user.name:
            user.name = claims.name
        user.last_login_at = datetime.now(timezone.utc)
        await session.flush()
        # Sprint 2.5 G4: cover the «invite issued for someone who was
        # already a workspace member» edge — re-invite is idempotent
        # at the API layer (services.invite_user just re-sends the
        # magic link), but the row's `accepted_at` was never written.
        # Flip it on the next sign-in so the admin UI doesn't display
        # a stale «pending» chip indefinitely.
        await _apply_pending_invite(session, user=user)
        await session.flush()
        return user

    # 3. New user — find the shared workspace if it exists.
    settings = get_settings()
    # Plan 020: serialize workspace bootstrap so two concurrent first sign-ins
    # can't each create a workspace (split-brain). Transaction-scoped advisory
    # lock — released automatically at commit/rollback.
    await session.execute(text("SELECT pg_advisory_xact_lock(4021)"))
    result = await session.execute(
        select(Workspace).order_by(Workspace.created_at.asc()).limit(1)
    )
    workspace = result.scalar_one_or_none()

    if workspace is None:
        # First-ever user — create the shared workspace + bootstrap pipeline.
        # Plan 020: in production, gate admin bootstrap behind an allow-list.
        # Without this the first caller to authenticate seizes admin of the
        # shared workspace with no invitation. Dev/staging keep the old
        # first-caller-wins convenience.
        normalized_email = claims.email.lower().strip()
        if settings.app_env == "production":
            allow = settings.bootstrap_admin_emails_set()
            if not allow or normalized_email not in allow:
                raise InviteRequired(normalized_email)
        workspace = Workspace(
            name=settings.workspace_name or "DrinkX",
            plan="free",
        )
        session.add(workspace)
        await session.flush()

        pipeline = Pipeline(
            workspace_id=workspace.id,
            name="Новые клиенты",
            type="sales",
            # Sprint 2.4 G1: legacy `is_default` column dropped by
            # migration 0017. The canonical default-pointer is
            # `workspace.default_pipeline_id`, set right below.
            position=0,
        )
        session.add(pipeline)
        await session.flush()

        for s in DEFAULT_STAGES:
            session.add(Stage(pipeline_id=pipeline.id, **s))

        # Sprint 2.3 G1: canonical FK pointer.
        workspace.default_pipeline_id = pipeline.id
        await session.flush()

        # Sprint CEO G1: seed the default lead-source dictionary.
        from app.lead_sources.repositories import seed_defaults as seed_lead_sources

        await seed_lead_sources(session, workspace_id=workspace.id)

        role = "admin"
    else:
        # New identities may join an existing workspace only when an
        # admin explicitly invited this email. Authentication by Google
        # or Supabase alone proves identity, not permission to see CRM data.
        normalized_email = claims.email.lower().strip()
        invite_result = await session.execute(
            select(UserInvite)
            .where(
                UserInvite.workspace_id == workspace.id,
                UserInvite.email == normalized_email,
                UserInvite.accepted_at.is_(None),
                # Plan 023: expired invites are not a valid grant; legacy
                # NULL-expiry rows stay valid.
                or_(
                    UserInvite.expires_at.is_(None),
                    UserInvite.expires_at > datetime.now(timezone.utc),
                ),
            )
            .limit(1)
        )
        invite = invite_result.scalar_one_or_none()
        if invite is None:
            raise InviteRequired(normalized_email)

        role = (
            invite.suggested_role
            if invite.suggested_role in VALID_INVITE_ROLES
            else "manager"
        )

    user = User(
        workspace_id=workspace.id,
        email=claims.email.lower().strip(),
        name=claims.name or claims.email.split("@", 1)[0].title(),
        role=role,
        supabase_user_id=claims.sub,
        last_login_at=datetime.now(timezone.utc),
    )
    # Plan 020: guard against a concurrent duplicate insert (two token
    # validations for the same brand-new identity racing). A unique-violation
    # means the other transaction already created the row — re-select it
    # instead of surfacing a 500. Wrapped in a SAVEPOINT so only the failed
    # insert unwinds, not the caller's transaction.
    try:
        async with session.begin_nested():
            session.add(user)
            await session.flush()
    except IntegrityError:
        result = await session.execute(
            select(User).where(User.supabase_user_id == claims.sub)
        )
        existing = result.scalar_one_or_none()
        if existing is None:
            result = await session.execute(
                select(User).where(func.lower(User.email) == claims.email.lower().strip())
            )
            existing = result.scalar_one()
        return existing
    # Sprint 2.5 G4: typical accept-flow path — first sign-in by a
    # user who got a magic-link invite. `_apply_pending_invite` flips
    # `accepted_at` and pings the inviter inside the same transaction.
    await _apply_pending_invite(session, user=user)
    await session.flush()
    return user
