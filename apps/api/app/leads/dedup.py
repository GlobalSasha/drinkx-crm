"""Lead duplicate detection — Odoo `_compute_potential_lead_duplicates` pattern.

Non-destructive: surfaces likely duplicates of a lead so a manager can decide
to merge them (the merge itself is a separate, human-triggered action). Matches
on three OR-combined keys, all derived/normalized:

  • email_domain_criterion  — same corporate email domain (free-mail excluded)
  • phone_e164              — same E.164 phone
  • company_id              — same linked company

A "duplicate bomb" guard mirrors Odoo's SEARCH_RESULT_LIMIT: if a key matches a
whole crowd (≥ limit rows), it is not a useful signal, so we suppress rather
than flood the manager with false positives. Archived and trashed (soft-deleted) leads are
excluded — we only suggest merging into live leads.
"""
from __future__ import annotations

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.models import User
from app.leads.deal_items import set_deal_items
from app.leads.models import Lead

# Odoo SEARCH_RESULT_LIMIT.
DUP_LIMIT = 21


async def find_duplicates(db: AsyncSession, lead: Lead, *, limit: int = DUP_LIMIT) -> list[Lead]:
    """Return live leads in the same workspace that look like duplicates of `lead`."""
    keys = []
    if lead.email_domain_criterion:
        keys.append(Lead.email_domain_criterion == lead.email_domain_criterion)
    if lead.phone_e164:
        keys.append(Lead.phone_e164 == lead.phone_e164)
    if lead.company_id:
        keys.append(Lead.company_id == lead.company_id)
    if not keys:
        return []

    stmt = (
        select(Lead)
        .where(
            Lead.workspace_id == lead.workspace_id,
            Lead.id != lead.id,
            Lead.archived_at.is_(None),
            Lead.deleted_at.is_(None),
            or_(*keys),
        )
        .order_by(Lead.created_at.asc())
        .limit(limit)
    )
    rows = list((await db.execute(stmt)).scalars().all())
    # Dupe-bomb guard: a key that matches the whole crowd is noise, not a match.
    if len(rows) >= limit:
        return []
    return rows


# ── merge ──────────────────────────────────────────────────────────
# Scalar lead fields filled onto the master from duplicates when the master's
# own value is empty (first non-empty wins). Setting email/phone re-derives the
# normalized dedup keys via the model @validates hooks.
# `deal_amount` здесь нет намеренно: сумма без `commercial_model` меняет
# смысл (аренда в месяц становилась разовой продажей), поэтому пара
# копируется вместе, ниже (BUG-33).
_MERGE_FILL_FIELDS = (
    "email", "phone", "website", "inn", "city", "country", "address", "segment",
    "deal_type", "deal_brand", "expected_close_month",
    "next_step", "blocker",
)

# Таблицы со ссылкой на leads.id, которые слияние сознательно НЕ переносит:
# это журнал самого дубля, а не данные клиента. Новая таблица со ссылкой на
# лид должна попасть либо сюда, либо в перенос — за этим следит тест
# test_bug_033_lifecycle_integrity.py.
MERGE_KEEPS_ON_DUPLICATE = frozenset({
    "leads",                 # merged_into_id — сама ссылка «влит в»
    "lead_stage_history",    # путь дубля по этапам, не основного лида
    "daily_plan_items",      # снимки прошлых планов дня
    "automation_runs",       # журнал срабатываний автоматизаций
    "automation_step_runs",
    "notifications",         # уже показанные уведомления
    "lead_duplicate_dismissals",  # «разные клиенты» — про эти два лида
})


class MergeError(Exception):
    """Raised when a merge request is invalid (no master / no valid duplicates)."""


class MergeForbidden(Exception):
    """Среди дублей есть лид, которым вызывающий не вправе распоряжаться."""


async def merge_leads(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    master_id: uuid.UUID,
    duplicate_ids: list[uuid.UUID],
    user_id: uuid.UUID | None = None,
    actor: User | None = None,
) -> Lead:
    """Merge duplicate leads into `master_id` — Odoo `_merge_opportunity` pattern.

    Soft + reversible: history (activities, contacts, follow-ups) is re-pointed
    to the master; the master's empty scalar fields are filled from the dups;
    tags are unioned; each duplicate is archived with `merged_into_id` set (not
    deleted). Human-triggered — the caller picks the master.
    """
    from datetime import datetime, timezone

    from sqlalchemy import delete, func, update
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from app.activity.models import Activity
    from app.contacts.models import Contact
    from app.custom_attributes.models import LeadCustomValue
    from app.enrichment.models import EnrichmentRun
    from app.followups.models import Followup
    from app.forms.models import FormSubmission
    from app.inbox.models import InboxMessage
    from app.insights.models import BudgetSuggestion, CommentInsight
    from app.leads.models import LeadParticipant
    from app.notes.models import LeadNote
    from app.pipelines.models import Stage
    from app.projects.models import Project
    from app.projects.rules import OPEN_STATUSES
    from app.quote.models import Quote

    wanted = [d for d in duplicate_ids if d != master_id]
    # Все участвующие строки блокируем разом и в порядке id. Без этого два
    # встречных слияния (A→B и B→A) проходили оба и архивировали друг друга,
    # а данные терялись (BUG-33). populate_existing — чтобы под блокировкой
    # читались свежие значения, а не уже лежащие в сессии.
    locked = {
        lead.id: lead
        for lead in (
            await db.execute(
                select(Lead)
                .where(
                    Lead.id.in_({master_id, *wanted}),
                    Lead.workspace_id == workspace_id,
                )
                .order_by(Lead.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalars()
    }
    master = locked.get(master_id)
    if master is None:
        raise MergeError("master lead not found in workspace")
    if master.deleted_at is not None:
        raise MergeError("master lead is in trash — restore it before merging")
    if master.archived_at is not None or master.merged_into_id is not None:
        raise MergeError("master lead is itself merged into another lead")

    dups = [
        locked[d]
        for d in dict.fromkeys(wanted)
        if d in locked
        and locked[d].merged_into_id is None
        and locked[d].deleted_at is None
    ]
    dups.sort(key=lambda d: d.created_at)
    if not dups:
        raise MergeError("Этот лид уже объединён с другим или лежит в корзине")
    # Страж роутера проверил только основной лид из пути. Дубли приходят в
    # теле запроса, и без этой проверки менеджер вливал в свою карточку
    # чужие лиды — с контактами и перепиской (BUG-03). Ничей лид из общей
    # базы влить можно: это копия того же клиента, коллег она не раскрывает
    # (решение владельца 21.12.2026).
    if actor is not None and actor.role not in ("admin", "head"):
        from app.leads.access import may_manage_lead

        if not all(may_manage_lead(actor, d) or d.assigned_to is None for d in dups):
            raise MergeForbidden("duplicate lead is not yours to merge")

    real_dup_ids = [d.id for d in dups]

    # У лида не больше одного незавершённого проекта, у закрытого — ни одного.
    # Проверяем до первых изменений; завершённые проекты переезжают свободно.
    open_projects = await db.scalar(
        select(func.count())
        .select_from(Project)
        .where(
            Project.lead_id.in_([master_id, *real_dup_ids]),
            Project.status.in_(OPEN_STATUSES),
        )
    )
    if open_projects > 1:
        raise MergeError("Сначала завершите один из двух проектов")
    if open_projects and master.stage_id is not None:
        stage = await db.get_one(Stage, master.stage_id)
        if stage.is_won or stage.is_lost:
            raise MergeError("Сделайте основным открытый лид")

    # 1. Fill empty master scalar fields from the duplicates (first non-empty).
    for field in _MERGE_FILL_FIELDS:
        if getattr(master, field, None):
            continue
        for d in dups:
            val = getattr(d, field, None)
            if val:
                setattr(master, field, val)
                break

    # Сумма и модель (продажа / аренда) — только парой и от одного дубля.
    if not master.deal_amount:
        for d in dups:
            if d.deal_amount:
                master.deal_amount = d.deal_amount
                master.commercial_model = d.commercial_model
                break

    # Позиции поставки берём целиком у первого, у кого они есть, —
    # смешивать оборудование одного дубля с количеством другого нельзя.
    if not master.deal_items:
        for d in dups:
            if d.deal_items:
                set_deal_items(master, d.deal_items)
                break

    # Папка на Диске: своя главнее, иначе — от первого дубля, у которого она
    # есть. Вторую папку не теряем молча: её назовёт запись в ленте.
    if not master.drive_folder_id:
        for d in dups:
            if d.drive_folder_id:
                master.drive_folder_id = d.drive_folder_id
                master.drive_linked_at = d.drive_linked_at
                master.drive_linked_by = d.drive_linked_by
                break
    other_folders = list(dict.fromkeys(
        d.drive_folder_id
        for d in dups
        if d.drive_folder_id and d.drive_folder_id != master.drive_folder_id
    ))

    # 2. Union tags.
    merged_tags = list(master.tags_json or [])
    for d in dups:
        for tag in d.tags_json or []:
            if tag not in merged_tags:
                merged_tags.append(tag)
    master.tags_json = merged_tags

    now = datetime.now(timezone.utc)

    # 3. Re-point everything that belongs to the client to the master.
    # Раньше переезжали только лента, контакты и напоминания, а КП, заметки,
    # переписка, заявки с сайта и остальное оставались на архивном дубле,
    # где их никто не видит (BUG-33).
    # Подсказка по бюджету в ожидании — одна на лид: оставляем ту, что уже
    # есть у основного лида, иначе самую свежую; остальные закрываем, чтобы
    # руководитель не увидел две на одной карточке.
    pending = list(
        (
            await db.execute(
                select(BudgetSuggestion)
                .where(
                    BudgetSuggestion.lead_id.in_([master_id, *real_dup_ids]),
                    BudgetSuggestion.status == "pending",
                )
                .order_by(
                    (BudgetSuggestion.lead_id == master_id).desc(),
                    BudgetSuggestion.created_at.desc(),
                )
            )
        ).scalars()
    )
    for extra in pending[1:]:
        extra.status = "dismissed"
        extra.decided_at = now
    await db.flush()

    for model in (
        Activity, Contact, Followup, Quote, LeadNote, InboxMessage, FormSubmission,
        EnrichmentRun, CommentInsight, BudgetSuggestion, Project,
    ):
        await db.execute(
            update(model).where(model.lead_id.in_(real_dup_ids)).values(lead_id=master_id)
        )

    # Участники: у пары (лид, человек) уникальный индекс, поэтому не UPDATE,
    # а «добавить недостающих» и убрать строки дублей. Ответственный за
    # основной лид участником не становится.
    dup_participants = (
        await db.execute(
            select(LeadParticipant.user_id, LeadParticipant.added_by).where(
                LeadParticipant.lead_id.in_(real_dup_ids)
            )
        )
    ).all()
    rows = {
        p.user_id: p.added_by
        for p in dup_participants
        if p.user_id != master.assigned_to
    }
    if rows:
        await db.execute(
            pg_insert(LeadParticipant)
            .values([
                {"id": uuid.uuid4(), "lead_id": master_id, "user_id": u, "added_by": by}
                for u, by in rows.items()
            ])
            .on_conflict_do_nothing(index_elements=["lead_id", "user_id"])
        )
    await db.execute(
        delete(LeadParticipant).where(LeadParticipant.lead_id.in_(real_dup_ids))
    )

    # Свои поля: значение основного лида главнее. Переносим только те поля,
    # которых у него нет (по одному на поле — от самого раннего дубля),
    # остальные значения дублей удаляем.
    taken = set(
        (
            await db.execute(
                select(LeadCustomValue.definition_id).where(
                    LeadCustomValue.lead_id == master_id
                )
            )
        ).scalars()
    )
    order = {d.id: i for i, d in enumerate(dups)}
    dup_values = sorted(
        (
            await db.execute(
                select(LeadCustomValue).where(LeadCustomValue.lead_id.in_(real_dup_ids))
            )
        ).scalars(),
        key=lambda v: order[v.lead_id],
    )
    for value in dup_values:
        if value.definition_id in taken:
            await db.delete(value)
        else:
            taken.add(value.definition_id)
            value.lead_id = master_id
    await db.flush()

    # 4. Archive the duplicates, pointing them at the survivor (reversible).
    for d in dups:
        d.archived_at = now
        d.merged_into_id = master_id

    # 5. Audit trail on the master.
    db.add(
        Activity(
            lead_id=master_id,
            user_id=user_id,
            type="system",
            body=f"Объединены дубли: {len(dups)} лид(ов) → этот лид",
            payload_json={"merged_lead_ids": [str(i) for i in real_dup_ids]},
        )
    )
    if other_folders:
        from app.drive.services import folder_name

        for folder_id in other_folders:
            db.add(
                Activity(
                    lead_id=master_id,
                    user_id=user_id,
                    type="system",
                    body="У дубля была другая папка на Google Диске"
                    f"{await folder_name(db, folder_id)}. "
                    "Она осталась на Диске, к этому лиду не привязана",
                    payload_json={"source": "drive", "folder_id": folder_id},
                )
            )

    await db.flush()
    # `updated_at` (onupdate=func.now()) протухает на flush, а роутер отдаёт
    # этот же объект в LeadOut уже после commit — без refresh сериализация
    # уходит в ленивую догрузку вне транзакции (ARCH-DELTA-004).
    await db.refresh(master)
    return master
