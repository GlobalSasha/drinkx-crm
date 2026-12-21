"""Users domain data access — Sprint 2.4 G1."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User, UserInvite


async def list_for_workspace(
    db: AsyncSession, *, workspace_id: uuid.UUID, active_only: bool = False
) -> tuple[list[User], int]:
    """Return all users in the workspace + total count. Sorted by
    role priority (admin → head → manager) then created_at — admins
    surface at the top of the «Команда» table.

    `active_only` — без отключённых (панели команды). Общий список
    отдаёт всех: по нему интерфейс подписывает имена в истории."""
    base = select(User).where(User.workspace_id == workspace_id)
    if active_only:
        base = base.where(User.deactivated_at.is_(None))

    count_result = await db.execute(
        select(func.count()).select_from(base.subquery())
    )
    total = int(count_result.scalar_one())

    rows_result = await db.execute(
        base.order_by(User.role.asc(), User.created_at.asc())
    )
    return list(rows_result.scalars().all()), total


async def get_by_id(
    db: AsyncSession, *, user_id: uuid.UUID, workspace_id: uuid.UUID
) -> User | None:
    """Workspace-scoped fetch — admin can't accidentally edit a
    foreign workspace's user. Wrong-workspace lookups return None,
    router maps to 404."""
    result = await db.execute(
        select(User).where(
            User.id == user_id, User.workspace_id == workspace_id
        )
    )
    return result.scalar_one_or_none()


async def count_admins(
    db: AsyncSession, *, workspace_id: uuid.UUID
) -> int:
    """Number of admins in the workspace. Used by the demote-guard
    in services — refuse to drop the count below 1."""
    result = await db.execute(
        select(func.count(User.id)).where(
            User.workspace_id == workspace_id,
            User.role == "admin",
            User.deactivated_at.is_(None),
        )
    )
    return int(result.scalar_one())


async def update_role(
    db: AsyncSession, *, user: User, role: str
) -> User:
    """Set + flush. Caller commits."""
    user.role = role
    await db.flush()
    return user


async def return_leads_to_pool(
    db: AsyncSession, *, user_id: uuid.UUID, workspace_id: uuid.UUID
) -> int:
    """Reassign the open leads owned by user_id back to the pool.
    Returns rows-affected so the caller can show «N лидов возвращены в
    пул». Caller commits.

    В пул уходит только то, что в работе. Закрытые (победа и отказ),
    лежащие в корзине и отклонённые карточки раньше тоже возвращались в
    базу как свободные, и их раздавали заново (BUG-34).
    """
    from sqlalchemy import exists, or_, select, update
    from app.leads.models import Lead
    from app.pipelines.models import Stage

    on_closed_stage = exists(
        select(1).where(
            Stage.id == Lead.stage_id,
            or_(Stage.is_won.is_(True), Stage.is_lost.is_(True)),
        )
    )

    result = await db.execute(
        update(Lead)
        .where(
            Lead.workspace_id == workspace_id,
            Lead.assigned_to == user_id,
            Lead.assignment_status == "assigned",
            Lead.archived_at.is_(None),
            Lead.deleted_at.is_(None),
            Lead.won_at.is_(None),
            Lead.lost_at.is_(None),
            ~on_closed_stage,
        )
        .values(assignment_status="pool", assigned_to=None)
        .execution_options(synchronize_session=False)
    )
    return int(result.rowcount or 0)


async def release_work(
    db: AsyncSession, *, user_id: uuid.UUID, workspace_id: uuid.UUID
) -> int:
    """Снять с отключаемого сотрудника текущую работу по лидам. Caller commits.

    - открытые задачи по лидам, где он исполнитель, остаются без
      исполнителя — их делает тот, у кого лид (effective_assignee_id);
    - из участников лидов он выходит.
    Задачи без лида (личные) и вся история остаются как есть.
    Returns сколько задач освобождено.
    """
    from sqlalchemy import delete, update

    from app.activity.models import Activity
    from app.leads.models import Lead, LeadParticipant

    lead_ids = select(Lead.id).where(Lead.workspace_id == workspace_id)
    result = await db.execute(
        update(Activity)
        .where(
            Activity.assignee_user_id == user_id,
            Activity.type == "task",
            Activity.task_done.is_(False),
            Activity.lead_id.in_(lead_ids),
        )
        .values(assignee_user_id=None)
        .execution_options(synchronize_session=False)
    )
    await db.execute(
        delete(LeadParticipant).where(
            LeadParticipant.user_id == user_id, LeadParticipant.lead_id.in_(lead_ids)
        )
    )
    return int(result.rowcount or 0)


# ---------------------------------------------------------------------------
# Invites
# ---------------------------------------------------------------------------

async def create_invite(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    invited_by_user_id: uuid.UUID,
    email: str,
    suggested_role: str,
) -> UserInvite:
    """Create a UserInvite row. Caller handles the unique-constraint
    collision (re-invite to the same email in the same workspace)."""
    invite = UserInvite(
        workspace_id=workspace_id,
        invited_by_user_id=invited_by_user_id,
        email=email.lower().strip(),
        suggested_role=suggested_role,
        # Plan 023: invites are valid for 14 days.
        expires_at=datetime.now(timezone.utc) + timedelta(days=14),
    )
    db.add(invite)
    await db.flush()
    return invite


async def get_invite_by_email(
    db: AsyncSession, *, workspace_id: uuid.UUID, email: str
) -> UserInvite | None:
    result = await db.execute(
        select(UserInvite).where(
            UserInvite.workspace_id == workspace_id,
            UserInvite.email == email.lower().strip(),
        )
    )
    return result.scalar_one_or_none()


async def list_invites_for_workspace(
    db: AsyncSession, *, workspace_id: uuid.UUID
) -> list[UserInvite]:
    """All invite rows for the workspace, both pending + accepted.
    Pending sort to the top by accepted_at NULLS FIRST."""
    from sqlalchemy import nullsfirst

    result = await db.execute(
        select(UserInvite)
        .where(UserInvite.workspace_id == workspace_id)
        .order_by(nullsfirst(UserInvite.accepted_at), UserInvite.created_at.desc())
    )
    return list(result.scalars().all())
