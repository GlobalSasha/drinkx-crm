"""Leads service layer — business validation on top of repositories."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User, Workspace
from app.automation.stage_change import (
    StageTransitionBlocked,
    StageTransitionInvalid,
    move_stage as automation_move_stage,
)
from app.leads import repositories as repo
from app.leads.deal_items import items_from_legacy, items_total, set_deal_items
from app.leads.models import DealType, Lead, Priority
from app.leads.selection import LeadSelection  # noqa: F401
from app.leads.schemas import LeadCreate, LeadUpdate
from app.pipelines.models import Stage

# NOTE: app.followups.services is imported lazily inside create_lead() to avoid
# a module-level circular import (followups.services imports leads.services for
# LeadNotFound). With both top-level imports in place, load order becomes fragile.


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class LeadNotFound(Exception):
    pass


class DealAmountFromItems(Exception):
    """Сумму сделки задают суммы позиций — общую руками не правят."""


class DealItemsAmbiguous(Exception):
    """Старая пара «оборудование + количество» прислана лиду, у которого
    несколько позиций: непонятно, какую править."""


class LeadAlreadyClaimed(Exception):
    pass


class LeadNotOwnedByUser(Exception):
    pass


class TransferTargetInvalid(Exception):
    pass


class StageNotFound(Exception):
    pass


class PrimaryContactInvalid(Exception):
    """Raised when the requested contact doesn't exist or doesn't belong
    to the target lead."""


# Re-export so callers can catch without importing from automation directly
__all__ = [
    "StageNotFound",
    "StageTransitionBlocked",
    "StageTransitionInvalid",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_VALID_PRIORITIES = {p.value for p in Priority}
_VALID_DEAL_TYPES = {d.value for d in DealType}


def _validate_enum_fields(priority: str | None, deal_type: str | None) -> None:
    if priority is not None and priority not in _VALID_PRIORITIES:
        raise ValueError(f"Invalid priority '{priority}'. Allowed: {_VALID_PRIORITIES}")
    if deal_type is not None and deal_type not in _VALID_DEAL_TYPES:
        raise ValueError(f"Invalid deal_type '{deal_type}'. Allowed: {_VALID_DEAL_TYPES}")


def _log_lead_assigned(
    db: AsyncSession,
    *,
    lead_id: uuid.UUID,
    user_id: uuid.UUID,
    source: str,
) -> None:
    """Insert a `lead_assigned` Activity into the session — caller
    commits in their own flow. Lazy-imports the Activity model to
    avoid eager-loading the activity domain at module import time.
    `source` distinguishes single-claim from sprint-claim in the
    payload for downstream filtering."""
    from app.activity.models import Activity, ActivityType

    db.add(
        Activity(
            lead_id=lead_id,
            user_id=user_id,
            type=ActivityType.lead_assigned.value,
            payload_json={"source": source},
        )
    )


async def _fresh_start_from_pool(
    db: AsyncSession,
    lead: Lead,
    *,
    new_owner_id: uuid.UUID,
    actor_id: uuid.UUID,
) -> None:
    """Лид из базы, по которому уже работали (например, остался от
    уволенного менеджера), получает то же правило, что при передаче.
    Чистый лид из базы выдаётся как раньше."""
    from app.leads import handover

    if await handover.was_worked(db, lead.id):
        await handover.fresh_start(
            db, lead, old_owner_id=None, new_owner_id=new_owner_id, actor_id=actor_id
        )


async def _log_lead_transferred(
    db: AsyncSession,
    *,
    lead_id: uuid.UUID,
    actor_id: uuid.UUID,
    from_user_id: uuid.UUID | None,
    to_user: User,
    comment: str | None,
) -> None:
    """Строка «Передан: Кирилл → Дмитрий» в ленте лида. Имена пишем
    сразу: если сотрудника потом удалят, история останется читаемой."""
    from app.activity.models import Activity, ActivityType

    from_name = None
    if from_user_id is not None:
        from_name = (
            await db.execute(select(User.name).where(User.id == from_user_id))
        ).scalar_one_or_none()
    db.add(
        Activity(
            lead_id=lead_id,
            user_id=actor_id,
            type=ActivityType.lead_assigned.value,
            body=(comment or "").strip() or None,
            payload_json={
                "source": "transfer",
                "from_name": from_name,
                "to_name": to_user.name,
            },
        )
    )


# ---------------------------------------------------------------------------
# Service functions
# ---------------------------------------------------------------------------

async def get_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> Lead:
    """Fetch one lead, scoped to workspace. Raises LeadNotFound otherwise.

    Used by endpoints (e.g. /leads/{id}/attributes) that need workspace
    isolation but don't want to duplicate the 404-or-Lead branching.
    """
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None or lead.deleted_at is not None:
        raise LeadNotFound(lead_id)
    return lead


async def current_stage_days(db: AsyncSession, lead: Lead) -> int:
    """Days the lead has spent on its current stage.

    Source: the open `lead_stage_history` row (exited_at IS NULL) for
    the lead's current stage. Fallback to `lead.created_at` when there
    is no history row (older leads / pre-history-tracking).
    floor((now - entered_at) / 86400).
    """
    import math
    from datetime import datetime, timezone

    from sqlalchemy import select

    from app.leads.models import LeadStageHistory

    start = None
    if lead.stage_id is not None:
        row = (
            await db.execute(
                select(LeadStageHistory)
                .where(
                    LeadStageHistory.lead_id == lead.id,
                    LeadStageHistory.stage_id == lead.stage_id,
                    LeadStageHistory.exited_at.is_(None),
                )
                .order_by(LeadStageHistory.entered_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if row is not None:
            start = row.entered_at
    if start is None:
        start = lead.created_at
    elapsed = (datetime.now(timezone.utc) - start).total_seconds()
    return max(0, int(math.floor(elapsed / 86400)))


async def _check_lead_refs(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    source_id: uuid.UUID | None = None,
    company_id: uuid.UUID | None = None,
    pipeline_id: uuid.UUID | None = None,
    stage_id: uuid.UUID | None = None,
) -> None:
    """Ссылки лида обязаны вести в то же рабочее пространство.

    Раньше присланный UUID писался как есть: лид можно было привязать к
    чужому источнику, компании, воронке или этапу (BUG-22). `ValueError`
    роутер превращает в 400.
    """
    from sqlalchemy import select

    from app.companies.models import Company
    from app.lead_sources.models import LeadSource
    from app.pipelines.models import Pipeline, Stage

    async def _exists(stmt) -> bool:
        return (await db.execute(stmt.limit(1))).scalar_one_or_none() is not None

    if source_id is not None and not await _exists(
        select(LeadSource.id).where(
            LeadSource.id == source_id, LeadSource.workspace_id == workspace_id
        )
    ):
        raise ValueError("Источник лида не найден")
    if company_id is not None and not await _exists(
        select(Company.id).where(
            Company.id == company_id, Company.workspace_id == workspace_id
        )
    ):
        raise ValueError("Компания не найдена")
    if pipeline_id is not None and not await _exists(
        select(Pipeline.id).where(
            Pipeline.id == pipeline_id, Pipeline.workspace_id == workspace_id
        )
    ):
        raise ValueError("Воронка не найдена")
    if stage_id is not None:
        stmt = (
            select(Stage.id)
            .join(Pipeline, Pipeline.id == Stage.pipeline_id)
            .where(Stage.id == stage_id, Pipeline.workspace_id == workspace_id)
        )
        if pipeline_id is not None:
            stmt = stmt.where(Stage.pipeline_id == pipeline_id)
        if not await _exists(stmt):
            raise ValueError("Этап не найден в выбранной воронке")


async def create_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: LeadCreate,
) -> Lead:
    from app.followups import services as followups_services  # lazy: avoid circular import
    from app.pipelines import repositories as pipelines_repo

    _validate_enum_fields(payload.priority, payload.deal_type)
    data = payload.model_dump(exclude_none=False)
    await _check_lead_refs(
        db,
        workspace_id,
        source_id=data.get("source_id"),
        company_id=data.get("company_id"),
        pipeline_id=data.get("pipeline_id"),
        stage_id=data.get("stage_id"),
    )

    # Default placement: position-0 stage of the workspace's default pipeline.
    # Without this, manager-created leads land in no column on the Kanban.
    if data.get("stage_id") is None and data.get("pipeline_id") is None:
        first = await pipelines_repo.get_default_first_stage(db, workspace_id)
        if first is not None:
            data["pipeline_id"], data["stage_id"] = first

    # Sprint 3.3 — when payload carries `company_id`, replace
    # `company_name` with the authoritative `companies.name` so the
    # snapshot is correct from t=0 (ADR-022).
    if data.get("company_id") is not None:
        from app.companies.repositories import get_by_id as _get_company

        company = await _get_company(
            db, workspace_id=workspace_id, company_id=data["company_id"]
        )
        if company is not None:
            data["company_name"] = company.name

    lead = await repo.create_lead(
        db,
        workspace_id,
        data,
        assigned_to=user_id,
        assignment_status="assigned",
    )
    await followups_services.seed_for_lead(db, lead.id)

    # Audit: lead.create
    from app.audit.audit import log as audit_log

    await audit_log(
        db,
        action="lead.create",
        workspace_id=workspace_id,
        user_id=user_id,
        entity_type="lead",
        entity_id=lead.id,
        delta={
            "company_name": lead.company_name,
            "stage_id": str(lead.stage_id) if lead.stage_id else None,
        },
    )
    return lead


async def list_leads(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    filters: dict[str, Any],
) -> tuple[list[Lead], int]:
    return await repo.list_leads(db, workspace_id, **filters)


async def list_pool(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    selection: "LeadSelection",
    *,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[Lead], int]:
    return await repo.list_pool(
        db, workspace_id, selection, page=page, page_size=page_size
    )


async def pool_facets(
    db: AsyncSession, workspace_id: uuid.UUID, selection: "LeadSelection"
) -> dict[str, list[dict]]:
    """Значения фасетов и их размеры по всей выборке на сервере."""
    return await repo.pool_facets(db, workspace_id, selection)


async def list_selection_ids(
    db: AsyncSession, workspace_id: uuid.UUID, selection: "LeadSelection"
) -> list[uuid.UUID]:
    """Все идентификаторы выборки без страниц — тем же порядком, что список."""
    return await repo.list_selection_ids(db, workspace_id, selection)


async def update_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    payload: LeadUpdate,
) -> Lead:
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None or lead.deleted_at is not None:
        raise LeadNotFound(lead_id)
    _validate_enum_fields(payload.priority, payload.deal_type)
    patch = payload.model_dump(exclude_unset=True)
    # `company_name` is the card title. It starts as the company's name, but
    # managers rename it to carry segment, volume and the like — linked or
    # not. A company rename only follows titles nobody changed by hand.
    if "company_name" in patch:
        title = (patch["company_name"] or "").strip()
        if not title:
            raise ValueError("Название лида не может быть пустым")
        patch["company_name"] = title
    await _check_lead_refs(db, workspace_id, source_id=patch.get("source_id"))
    # Отклонить авто-созданную карточку (кнопка в базе лидов). Вместе со
    # статусом снимаем владельца и пометку «на проверке»: иначе карточка
    # оставалась и отклонённой, и закреплённой, и ждущей подтверждения.
    if patch.get("assignment_status") == "deleted":
        patch["assigned_to"] = None
        patch["needs_review"] = False
    # company_profile is the manager-editable AI brief narrative. It lives
    # inside the ai_data JSON, not as a column — merge it so AI signals
    # (coffee/growth/triggers) aren't clobbered. New dict assignment so
    # SQLAlchemy detects the change.
    if "company_profile" in patch:
        profile = patch.pop("company_profile") or ""
        lead.ai_data = {**(lead.ai_data or {}), "company_profile": profile}
    return await repo.update_lead(db, lead, patch)


async def soft_delete_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Move a lead to Trash. Recoverable via `restore_lead`."""
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None or lead.deleted_at is not None:
        raise LeadNotFound(lead_id)
    await repo.soft_delete_lead(db, lead, user_id)


async def restore_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> Lead:
    """Restore a lead out of Trash. Raises LeadNotFound if the lead
    doesn't exist in the workspace or isn't currently trashed."""
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None or lead.deleted_at is None:
        raise LeadNotFound(lead_id)
    await repo.restore_lead(db, lead)
    return lead


async def destroy_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> None:
    """Permanent, irreversible delete. Router gates this to admin/head."""
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)
    await repo.destroy_lead(db, lead)


async def list_trash(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    filters: dict[str, Any],
) -> tuple[list[Lead], int]:
    return await repo.list_trash(db, workspace_id, **filters)


async def claim_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> Lead:
    lead = await repo.claim_lead(db, lead_id, workspace_id, user_id)
    if lead is None:
        raise LeadAlreadyClaimed(lead_id)
    _log_lead_assigned(db, lead_id=lead_id, user_id=user_id, source="manual_claim")
    await _fresh_start_from_pool(db, lead, new_owner_id=user_id, actor_id=user_id)
    return lead


async def unclaim_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> Lead:
    """Return an assigned lead to the pool. Caller must own it (or be
    privileged — admins/heads can re-pool any lead). Raises
    LeadNotFound if the lead doesn't exist in the workspace, or
    LeadNotOwnedByUser if it's owned by a different manager."""
    existing = await repo.get_by_id(db, lead_id, workspace_id)
    if existing is None:
        raise LeadNotFound(lead_id)
    if existing.assigned_to != user_id:
        raise LeadNotOwnedByUser(lead_id)
    lead = await repo.unclaim_lead(db, lead_id, workspace_id, user_id)
    if lead is None:
        # Race: ownership was valid at the read above but flipped before
        # the atomic UPDATE. Surface as «not owned» — same shape the
        # caller already handles for the static-check failure.
        raise LeadNotOwnedByUser(lead_id)
    return lead


async def claim_sprint(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    cities: list[str],
    segment: str | None,
    limit: int | None,
) -> tuple[list[Lead], int]:
    """Claim N leads from pool. Returns (claimed_leads, resolved_limit)."""
    if limit is None:
        ws_result = await db.execute(select(Workspace).where(Workspace.id == workspace_id))
        workspace = ws_result.scalar_one_or_none()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} not found")
        limit = workspace.sprint_capacity_per_week

    items = await repo.claim_sprint(
        db,
        workspace_id,
        user_id,
        cities=cities,
        segment=segment,
        limit=limit,
    )
    for claimed in items:
        _log_lead_assigned(db, lead_id=claimed.id, user_id=user_id, source="sprint_claim")
        await _fresh_start_from_pool(db, claimed, new_owner_id=user_id, actor_id=user_id)
    return items, limit


async def transfer_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    current_user_id: uuid.UUID,
    current_user_role: str,
    lead_id: uuid.UUID,
    to_user_id: uuid.UUID,
    comment: str | None,
    *,
    keep_as_participant: bool = True,
) -> Lead:
    """Передать лид другому. По умолчанию прежний ответственный остаётся
    участником — видит карточку и дальше (решение 30.11.2026: «если
    передал, не должен терять лид»)."""
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)

    # Ownership check: must be assigned to current user OR current user is admin/head
    is_privileged = current_user_role in ("admin", "head")
    if lead.assigned_to != current_user_id and not is_privileged:
        raise LeadNotOwnedByUser(lead_id)

    # Validate target user is in the same workspace
    target_result = await db.execute(
        select(User).where(
            User.id == to_user_id, User.workspace_id == workspace_id, User.deactivated_at.is_(None)
        )
    )
    target = target_result.scalar_one_or_none()
    if target is None:
        raise TransferTargetInvalid(to_user_id)

    transferred = await repo.transfer_lead(db, lead, to_user_id, comment=comment)
    # Прежнего владельца берём из строки, прочитанной под блокировкой: при
    # двух одновременных передачах значение до блокировки уже устарело
    # (BUG-35).
    old_assigned_to = transferred.transferred_from

    if old_assigned_to and old_assigned_to != to_user_id:
        if keep_as_participant:
            from app.leads.participants import ensure_participant

            await ensure_participant(
                db, lead=transferred, user_id=old_assigned_to, added_by=current_user_id
            )
        else:
            # «Не оставлять участником» — значит убрать и прежнюю строку
            # участника, иначе доступ к карточке сохранялся незаметно.
            from sqlalchemy import delete

            from app.leads.models import LeadParticipant

            await db.execute(
                delete(LeadParticipant).where(
                    LeadParticipant.lead_id == transferred.id,
                    LeadParticipant.user_id == old_assigned_to,
                )
            )

    # Новый ответственный получает лид с понятным следующим шагом
    # (решение 21.12.2026, см. app/leads/handover.py) и строку в ленте.
    from app.leads import handover

    if old_assigned_to is not None:
        await handover.fresh_start(
            db, transferred, old_owner_id=old_assigned_to,
            new_owner_id=to_user_id, actor_id=current_user_id,
        )
    else:
        await _fresh_start_from_pool(
            db, transferred, new_owner_id=to_user_id, actor_id=current_user_id
        )
    await _log_lead_transferred(
        db, lead_id=transferred.id, actor_id=current_user_id,
        from_user_id=old_assigned_to, to_user=target, comment=comment,
    )

    # Notify the new owner. Same transaction as the transfer — rolls back together.
    from app.notifications.services import safe_notify

    company = transferred.company_name or "—"
    body = comment or "Лид передан вам"
    await safe_notify(
        db,
        workspace_id=workspace_id,
        user_id=to_user_id,
        kind="lead_transferred",
        title=f"Передан лид: {company}",
        body=body,
        lead_id=transferred.id,
    )

    # Audit: lead.transfer
    from app.audit.audit import log as audit_log

    await audit_log(
        db,
        action="lead.transfer",
        workspace_id=workspace_id,
        user_id=current_user_id,
        entity_type="lead",
        entity_id=transferred.id,
        delta={
            "from": str(old_assigned_to) if old_assigned_to else None,
            "to": str(to_user_id),
        },
    )
    return transferred


async def assign_leads(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    to_user_id: uuid.UUID,
    *,
    mode: str,
    only_pool: bool,
    lead_ids: list[uuid.UUID],
    selection: "LeadSelection",
    limit: int | None,
    comment: str | None,
) -> tuple[list[Lead], int, int]:
    """Руководитель выдаёт лиды менеджеру. Returns (assigned, requested, skipped).

    Роль проверяется в роутере (admin/head). Здесь — только то, что
    относится к данным: получатель обязан быть в этом же рабочем
    пространстве. Режим выбирает `mode`, а не пустота `lead_ids` —
    так «список id» с пустым списком не может случайно уехать в режим
    фильтра.

    Одно уведомление на всю пачку, а не N штук: менеджеру важен факт
    «вам выдали 20 карточек», а не двадцать одинаковых строк. Себе
    выдачу руководитель уведомлением не помечает — как и в задачах.
    Вызывающий коммитит.
    """
    target = (
        await db.execute(
            select(User).where(
                User.id == to_user_id, User.workspace_id == workspace_id,
                User.deactivated_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise TransferTargetInvalid(to_user_id)

    prev_owner: dict[uuid.UUID, uuid.UUID | None] = {}
    if mode == "ids" and lead_ids:
        rows = await db.execute(
            select(Lead.id, Lead.assigned_to).where(
                Lead.id.in_(lead_ids), Lead.workspace_id == workspace_id
            )
        )
        prev_owner = {row.id: row.assigned_to for row in rows}

    if mode == "ids":
        assigned, skipped = await repo.assign_leads_by_ids(
            db, workspace_id, lead_ids, to_user_id, only_pool=only_pool
        )
        requested = len(lead_ids)
        source = "head_assign"
    else:
        if limit is None:
            workspace = (
                await db.execute(select(Workspace).where(Workspace.id == workspace_id))
            ).scalar_one_or_none()
            if workspace is None:
                raise ValueError(f"Workspace {workspace_id} not found")
            limit = workspace.sprint_capacity_per_week
        assigned = await repo.assign_pool_by_filter(
            db, workspace_id, to_user_id, selection, limit=limit
        )
        requested = limit
        skipped = requested - len(assigned)
        source = "head_assign_filter"

    if not assigned:
        return [], requested, skipped

    from app.leads import handover

    for lead in assigned:
        _log_lead_assigned(db, lead_id=lead.id, user_id=to_user_id, source=source)
        previous = prev_owner.get(lead.id)
        if previous is not None:
            await handover.fresh_start(
                db, lead, old_owner_id=previous,
                new_owner_id=to_user_id, actor_id=actor_user_id,
            )
        else:
            await _fresh_start_from_pool(
                db, lead, new_owner_id=to_user_id, actor_id=actor_user_id
            )

    count = len(assigned)

    # Себе выдачу не уведомляем — как и в задачах, автор и получатель
    # действия совпадают, писать не о чем.
    if to_user_id != actor_user_id:
        from app.notifications.services import safe_notify

        await safe_notify(
            db,
            workspace_id=workspace_id,
            user_id=to_user_id,
            kind="leads_assigned",
            title=f"Вам выдано карточек: {count}",
            body=comment or "Руководитель выдал вам лиды из базы",
            lead_id=assigned[0].id if count == 1 else None,
        )

    from app.audit.audit import log as audit_log

    await audit_log(
        db,
        action="lead.assign_batch",
        workspace_id=workspace_id,
        user_id=actor_user_id,
        entity_type="lead",
        entity_id=assigned[0].id,
        delta={
            "to": str(to_user_id),
            "count": count,
            "mode": "explicit" if mode == "ids" else "filter",
            "lead_ids": [str(lead.id) for lead in assigned[:50]],
        },
    )
    return assigned, requested, skipped


async def move_lead_stage(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    lead_id: uuid.UUID,
    to_stage_id: uuid.UUID,
    gate_skipped: bool = False,
    skip_reason: str | None = None,
    lost_reason: str | None = None,
) -> Lead:
    """Move a lead to a new stage.

    Note: re-moving a won/lost lead is intentionally allowed — managers
    sometimes need to undo a mistakenly closed deal. won_at/lost_at/lost_reason
    are kept in sync with the current terminal state — reopening (or switching
    terminal kind) clears the stale ones (see `set_won_lost_timestamps`).
    """
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)

    # Workspace isolation: only allow stages whose pipeline belongs to this workspace.
    # Defends against cross-workspace stage moves when lead.pipeline_id is NULL
    # (which short-circuits the in-engine check_pipeline_match).
    from app.pipelines.models import Pipeline

    stage_result = await db.execute(
        select(Stage)
        .join(Pipeline, Stage.pipeline_id == Pipeline.id)
        .where(Stage.id == to_stage_id, Pipeline.workspace_id == workspace_id)
    )
    to_stage = stage_result.scalar_one_or_none()
    if to_stage is None:
        raise StageNotFound(to_stage_id)

    # A close-as-lost must carry a reason (mirrors the skip_reason guard in
    # stage_change). Internal callers (automation) go through the engine
    # directly and bypass this wrapper, so they are unaffected.
    if to_stage.is_lost and not (lost_reason and lost_reason.strip()):
        raise ValueError("lost_reason is required when closing a deal as lost")
    if lost_reason is not None:
        lead.lost_reason = lost_reason

    from_stage_id = lead.stage_id
    moved = await automation_move_stage(
        db, lead, to_stage, user_id,
        gate_skipped=gate_skipped, skip_reason=skip_reason,
    )

    # Audit: lead.move_stage (only on successful transition — exceptions
    # bubble out before this point and the row was never touched)
    from app.audit.audit import log as audit_log

    await audit_log(
        db,
        action="lead.move_stage",
        workspace_id=workspace_id,
        user_id=user_id,
        entity_type="lead",
        entity_id=moved.id,
        delta={
            "from_stage": str(from_stage_id) if from_stage_id else None,
            "to_stage": str(to_stage_id),
        },
    )
    return moved


async def set_primary_contact(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    contact_id: uuid.UUID | None,
) -> Lead:
    """Singled-out «основной ЛПР» on a lead. Pass None to clear.

    `contact_id` (when set) must point to a Contact attached to this
    very lead — cross-lead reuse is rejected so a manager can't
    accidentally promote someone else's contact via UUID forgery.
    """
    from app.contacts.models import Contact

    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)

    if contact_id is not None:
        result = await db.execute(
            select(Contact).where(
                Contact.id == contact_id,
                Contact.lead_id == lead_id,
            )
        )
        if result.scalar_one_or_none() is None:
            raise PrimaryContactInvalid(contact_id)

    lead.primary_contact_id = contact_id
    await db.commit()
    # Re-fetch so the response carries the joined primary_contact_name
    # and the open-counts subqueries.
    refreshed = await repo.get_by_id(db, lead_id, workspace_id)
    assert refreshed is not None
    return refreshed


# ---------------------------------------------------------------------------
# Lead Card v2 — deal-value strip + manual scoring (Sprint Lead Card v2)
# ---------------------------------------------------------------------------


async def patch_deal_fields(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    fields_set: set[str],
    commercial_model: object,
    deal_amount: object,
    deal_quantity: object,
    deal_equipment: object,
    deal_brand: object = None,
    expected_close_month: date | None = None,
    deal_items: list | None = None,
) -> Lead:
    """Partial update of deal commercial model, amount, quantity, equipment and brand.

    Only columns whose key is in `fields_set` get touched — that's how
    we tell «explicitly set to null» (clear the value) apart from
    «not in payload» (leave as is). Pydantic gives the set via
    `body.model_fields_set`.
    """
    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)

    if "commercial_model" in fields_set:
        lead.commercial_model = commercial_model  # type: ignore[assignment]
    if "deal_amount" in fields_set:
        # Когда у позиций есть суммы, общая — их сложение. Ручная правка
        # без новых позиций разошлась бы с ними, поэтому отказываем.
        if "deal_items" not in fields_set and items_total(lead.deal_items):
            raise DealAmountFromItems(lead_id)
        lead.deal_amount = deal_amount  # type: ignore[assignment]
    if "expected_close_month" in fields_set:
        # Всегда 1-е число месяца; null очищает.
        lead.expected_close_month = (  # type: ignore[assignment]
            expected_close_month.replace(day=1) if expected_close_month else None
        )
    if "deal_items" in fields_set:
        set_deal_items(lead, deal_items)
    elif fields_set & {"deal_quantity", "deal_equipment"}:
        # Старый клиент правит одну пару полей: это одна позиция. При
        # нескольких позициях пара неоднозначна — отказываем, не теряя их.
        current = lead.deal_items or []
        if len(current) > 1:
            raise DealItemsAmbiguous(lead_id)
        first = current[0] if current else {}
        equipment = (
            deal_equipment if "deal_equipment" in fields_set else first.get("equipment")
        )
        quantity = (
            deal_quantity if "deal_quantity" in fields_set else first.get("quantity")
        )
        set_deal_items(
            lead, items_from_legacy(equipment, quantity, first.get("amount"))  # type: ignore[arg-type]
        )
    if "deal_brand" in fields_set:
        lead.deal_brand = deal_brand  # type: ignore[assignment]

    await db.commit()
    refreshed = await repo.get_by_id(db, lead_id, workspace_id)
    assert refreshed is not None
    return refreshed


async def _load_criteria(
    db: AsyncSession, workspace_id: uuid.UUID
):
    """Fetch the workspace's `scoring_criteria` rows as a list of
    `CriterionDef` for the scoring math module. Order by `weight DESC`
    so the score-breakdown popup ranks heavy criteria first."""
    from sqlalchemy import select
    from app.auth.models import ScoringCriteria
    from app.leads.scoring import CriterionDef

    result = await db.execute(
        select(ScoringCriteria)
        .where(ScoringCriteria.workspace_id == workspace_id)
        .order_by(ScoringCriteria.weight.desc(), ScoringCriteria.criterion_key.asc())
    )
    rows = list(result.scalars().all())
    return rows, [
        CriterionDef(
            key=r.criterion_key,
            label=r.label,
            weight=r.weight,
            max_value=r.max_value,
        )
        for r in rows
    ]


async def patch_score_details(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
    patch: dict,
) -> Lead:
    """Merge a partial score-details patch into `leads.score_details_json`,
    recompute `leads.score` + `leads.priority` from the new dict, and
    return the lead.

    Validation lives in `scoring.clean_values` — unknown criterion keys
    are dropped, out-of-range values raise ValueError → the router
    surfaces 400.
    """
    from app.leads.scoring import (
        clean_values,
        compute_total,
        priority_from_score,
    )

    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)

    _, criteria_defs = await _load_criteria(db, workspace_id)

    cleaned = clean_values(criteria_defs, patch)

    merged = dict(lead.score_details_json or {})
    merged.update(cleaned)
    lead.score_details_json = merged

    total = compute_total(criteria_defs, merged)
    lead.score = total
    lead.priority = priority_from_score(total)

    await db.commit()
    refreshed = await repo.get_by_id(db, lead_id, workspace_id)
    assert refreshed is not None
    return refreshed


async def get_score_breakdown(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> dict:
    """Read-side join: workspace `scoring_criteria` × lead's
    `score_details_json`. Returns the shape `ScoreBreakdownOut`
    expects — total + max + priority/label + per-criterion list."""
    from app.leads.scoring import compute_total, priority_label as _label

    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)

    rows, defs = await _load_criteria(db, workspace_id)
    values = dict(lead.score_details_json or {})

    total = compute_total(defs, values)
    max_total = sum(c.weight for c in defs)
    priority = lead.priority

    criteria = []
    for c in defs:
        v = values.get(c.key, 0)
        try:
            v = int(v)
        except (TypeError, ValueError):
            v = 0
        v = max(0, min(c.max_value, v))
        contribution = (v / c.max_value) * c.weight if c.max_value > 0 else 0.0
        criteria.append(
            {
                "key": c.key,
                "label": c.label,
                "weight": c.weight,
                "max_value": c.max_value,
                "current_value": v,
                "contribution": round(contribution, 2),
            }
        )

    return {
        "total": total,
        "max": max_total,
        "priority": priority,
        "priority_label": _label(priority),
        "criteria": criteria,
    }


async def get_stage_durations(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> list[dict]:
    """For every stage in this lead's pipeline (or the workspace's
    default pipeline if the lead is detached), return:

      stage_id, stage_name, position, days (int|None), status

    `days` is computed from `lead_stage_history` rows:
      - stage closed (exited_at set)   → ceil(duration_sec / 86400)
      - current stage (exited_at NULL) → ceil((now - entered_at) / day)
      - never visited                  → None

    `status`:
      - "done"     row has exited_at
      - "current"  row has no exited_at AND stage_id == lead.stage_id
      - "pending"  no history row OR row exists with no exited_at but
                   the lead has since moved away (shouldn't happen in
                   practice, but the guard keeps the response sane).
    """
    import math
    from datetime import datetime, timezone
    from sqlalchemy import select
    from app.leads.models import LeadStageHistory
    from app.pipelines.models import Pipeline, Stage
    from app.pipelines import repositories as pipelines_repo

    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None:
        raise LeadNotFound(lead_id)

    pipeline_id = lead.pipeline_id
    if pipeline_id is None:
        pipeline_id = await pipelines_repo.get_default_pipeline_id(
            db, workspace_id=workspace_id
        )
    if pipeline_id is None:
        return []

    stages_result = await db.execute(
        select(Stage)
        .where(Stage.pipeline_id == pipeline_id)
        .order_by(Stage.position.asc())
    )
    stages = list(stages_result.scalars().all())

    history_result = await db.execute(
        select(LeadStageHistory)
        .where(LeadStageHistory.lead_id == lead_id)
        .order_by(LeadStageHistory.entered_at.asc())
    )
    history = list(history_result.scalars().all())

    # Sum closed durations and pick out an open row per stage_id.
    sum_done: dict[uuid.UUID, int] = {}
    open_row: dict[uuid.UUID, LeadStageHistory] = {}
    for row in history:
        if row.exited_at is None:
            open_row[row.stage_id] = row
        else:
            if row.duration_sec is not None:
                sum_done[row.stage_id] = sum_done.get(row.stage_id, 0) + int(row.duration_sec)

    now = datetime.now(timezone.utc)
    out: list[dict] = []
    for s in stages:
        is_current = (
            s.id in open_row
            and lead.stage_id is not None
            and s.id == lead.stage_id
        )
        days: int | None
        status: str
        if is_current:
            elapsed = (now - open_row[s.id].entered_at).total_seconds()
            days = max(0, int(math.ceil(elapsed / 86400)))
            status = "current"
        elif s.id in sum_done:
            days = max(0, int(math.ceil(sum_done[s.id] / 86400)))
            status = "done"
        else:
            days = None
            status = "pending"
        out.append(
            {
                "stage_id": s.id,
                "stage_name": s.name,
                "position": s.position,
                "days": days,
                "status": status,
            }
        )
    return out


class PipelineNotFound(Exception):
    """Целевая воронка не найдена в этом рабочем пространстве."""

    def __init__(self, pipeline_id: uuid.UUID) -> None:
        self.pipeline_id = pipeline_id
        super().__init__(f"Pipeline {pipeline_id} not found")


async def change_pipeline(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    lead_id: uuid.UUID,
    pipeline_id: uuid.UUID,
    stage_id: uuid.UUID | None = None,
) -> Lead:
    """Перенести лида в другую воронку.

    Если `stage_id` не указан, лид встаёт на первый рабочий этап целевой
    воронки. Перенос внутри той же воронки и перенос на этап отказа здесь
    запрещены: у них свой путь с гейтами и причиной отказа (BUG-22).
    `lead.pipeline_id` выставляется ДО вызова движка переходов: гейт
    `check_pipeline_match` сверяет воронку лида с воронкой целевого этапа и иначе
    отклонит переход.
    """
    from app.audit.audit import log as audit_log
    from app.pipelines import repositories as pipelines_repo

    lead = await repo.get_by_id(db, lead_id, workspace_id)
    if lead is None or lead.deleted_at is not None:
        raise LeadNotFound(lead_id)

    pipeline = await pipelines_repo.get_by_id(
        db, pipeline_id=pipeline_id, workspace_id=workspace_id
    )
    if pipeline is None:
        raise PipelineNotFound(pipeline_id)

    if stage_id is not None:
        belongs = await pipelines_repo.stage_belongs_to_pipeline(
            db, stage_id=stage_id, pipeline_id=pipeline_id
        )
        if not belongs:
            raise StageNotFound(stage_id)
        result = await db.execute(select(Stage).where(Stage.id == stage_id))
        to_stage = result.scalar_one_or_none()
        if to_stage is None:
            raise StageNotFound(stage_id)
    else:
        # Первый рабочий этап по порядку, а не «этап с position == 0»:
        # после перестановки этапов нулевой позиции могло не быть вовсе.
        result = await db.execute(
            select(Stage)
            .where(
                Stage.pipeline_id == pipeline_id,
                Stage.is_won.is_(False),
                Stage.is_lost.is_(False),
            )
            .order_by(Stage.position.asc())
            .limit(1)
        )
        to_stage = result.scalar_one_or_none()
        if to_stage is None:
            raise StageNotFound(pipeline_id)

    # No-op: не пишем историю, если лид уже там, куда его переносят.
    if lead.pipeline_id == pipeline_id and lead.stage_id == to_stage.id:
        return lead

    # Ниже переход идёт с gate_skipped=True. Внутри той же воронки это был
    # бы обход гейтов, а на этап отказа — закрытие сделки без причины.
    if lead.pipeline_id == pipeline_id:
        raise ValueError(
            "Для смены этапа в той же воронке используйте перенос по этапам"
        )
    if to_stage.is_lost:
        raise ValueError(
            "Перенос в другую воронку не закрывает сделку: отказ оформляется "
            "отдельно, с причиной"
        )

    from_pipeline_id = lead.pipeline_id
    from_stage_id = lead.stage_id

    # Сначала меняем воронку у лида: гейт check_pipeline_match в движке переходов
    # сверяет pipeline_id лида с pipeline_id целевого этапа и иначе отклонит переход.
    lead.pipeline_id = pipeline_id
    await db.flush()

    # gate_skipped=True: административный перенос не должен блокироваться гейтами
    # СТАРОЙ воронки (обязательные поля, права на этап и т.п.) — иначе лид навсегда
    # застрянет в исходной воронке.
    moved = await automation_move_stage(
        db,
        lead,
        to_stage,
        user_id,
        gate_skipped=True,
        skip_reason="смена воронки",
    )

    await audit_log(
        db,
        action="lead.change_pipeline",
        workspace_id=workspace_id,
        user_id=user_id,
        entity_type="lead",
        entity_id=lead.id,
        delta={
            "from_pipeline": str(from_pipeline_id) if from_pipeline_id is not None else None,
            "to_pipeline": str(pipeline_id),
            "from_stage": str(from_stage_id) if from_stage_id is not None else None,
            "to_stage": str(to_stage.id),
        },
    )

    return moved
