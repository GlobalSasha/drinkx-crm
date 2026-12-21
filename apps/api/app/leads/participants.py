"""Участники лида: добавить, убрать, показать.

Добавляет и убирает участника ответственный за лид, руководитель или админ.
Сам участник может только выйти. Каждое изменение пишется в ленту лида
строкой «Добавлен участник: Антон», добавленному приходит
уведомление в колокольчик. Правила доступа — в `app/leads/access.py`.
"""
from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.leads.access import may_manage_lead
from app.leads.models import Lead, LeadParticipant


class ParticipantForbidden(Exception):
    pass


class ParticipantInvalid(Exception):
    pass


async def list_participants(db: AsyncSession, lead: Lead) -> list[dict]:
    """Участники, кроме нынешнего ответственного: если лид передали
    участнику, его строка остаётся в таблице, но показывать её незачем."""
    rows = (
        await db.execute(
            select(LeadParticipant.user_id, User.name, LeadParticipant.created_at)
            .join(User, User.id == LeadParticipant.user_id)
            .where(LeadParticipant.lead_id == lead.id)
            .order_by(LeadParticipant.created_at)
        )
    ).all()
    return [
        {"user_id": r.user_id, "name": r.name, "added_at": r.created_at}
        for r in rows
        if r.user_id != lead.assigned_to
    ]


def _log(db: AsyncSession, *, lead_id: uuid.UUID, actor: User, text: str) -> None:
    from app.activity.models import Activity, ActivityType

    db.add(
        Activity(
            lead_id=lead_id,
            user_id=actor.id,
            type=ActivityType.system.value,
            body=text,
            payload_json={"source": "participants"},
        )
    )


async def ensure_participant(
    db: AsyncSession, *, lead: Lead, user_id: uuid.UUID, added_by: uuid.UUID | None
) -> bool:
    """Добавить строку, если её нет. True — если добавили.

    Одним INSERT … ON CONFLICT DO NOTHING: при «проверил — вставил» два
    одновременных добавления упирались в уникальный индекс и отвечали 500
    (BUG-35).
    """
    inserted = (
        await db.execute(
            pg_insert(LeadParticipant)
            .values(
                id=uuid.uuid4(), lead_id=lead.id, user_id=user_id, added_by=added_by
            )
            .on_conflict_do_nothing(index_elements=["lead_id", "user_id"])
            .returning(LeadParticipant.id)
        )
    ).scalar_one_or_none()
    return inserted is not None


async def add_participant(
    db: AsyncSession, *, lead: Lead, actor: User, user_id: uuid.UUID
) -> None:
    if not may_manage_lead(actor, lead):
        raise ParticipantForbidden()
    target = (
        await db.execute(
            select(User).where(
                User.id == user_id, User.workspace_id == lead.workspace_id, User.deactivated_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if target is None or user_id == lead.assigned_to:
        raise ParticipantInvalid()
    if not await ensure_participant(db, lead=lead, user_id=user_id, added_by=actor.id):
        return

    _log(db, lead_id=lead.id, actor=actor, text=f"Добавлен участник: {target.name}")
    from app.notifications.services import safe_notify

    if user_id != actor.id:
        await safe_notify(
            db,
            workspace_id=lead.workspace_id,
            user_id=user_id,
            kind="lead_participant",
            title=f"Вас добавили в лид: {lead.company_name or '—'}",
            body=f"Добавил(а): {actor.name}. Вы видите карточку и ведёте свои задачи, "
            "ответственный за лид не меняется.",
            lead_id=lead.id,
        )


async def remove_participant(
    db: AsyncSession, *, lead: Lead, actor: User, user_id: uuid.UUID
) -> None:
    leaving = user_id == actor.id
    if not (leaving or may_manage_lead(actor, lead)):
        raise ParticipantForbidden()
    target = (await db.execute(select(User.name).where(User.id == user_id))).scalar_one_or_none()
    result = await db.execute(
        delete(LeadParticipant).where(
            LeadParticipant.lead_id == lead.id, LeadParticipant.user_id == user_id
        )
    )
    if not result.rowcount:
        return
    _log(db, lead_id=lead.id, actor=actor, text=f"Больше не участник: {target or '—'}")
