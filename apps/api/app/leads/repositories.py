"""Leads data-access layer — SQLAlchemy 2.0 async."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import and_, cast, func, nullslast, or_, select, text, true, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.activity.models import Activity
from app.contacts.models import Contact
from app.followups.models import Followup
from app.leads.models import Lead

if TYPE_CHECKING:  # pragma: no cover - импорт только для аннотаций
    from app.leads.selection import LeadSelection

log = structlog.get_logger()


# Reminder kinds that count as «задача» (manual work) vs «followup»
# (automated touch). Pre-flight decision — see Sprint spec.
_TASK_KINDS = ("manager",)
_FOLLOWUP_KINDS = ("auto_email", "ai_hint")

# Фасеты, которые считаются обычной группировкой по колонке. Tier и теги
# считаются отдельно: первый — вычисляемый, вторые лежат массивом.
_FACET_COLUMNS = {
    "cities": Lead.city,
    "countries": Lead.country,
    "segments": Lead.segment,
    "priorities": Lead.priority,
    "deal_types": Lead.deal_type,
    "deal_brands": Lead.deal_brand,
    "sources": Lead.source,
}


def _ai_confidence_column():
    """`ai_data["auto_create_confidence"]` отдельным числом.

    Списки не тянут `ai_data` целиком (он бывает и 50 КБ на лид, см. defer()
    ниже), а бейджу «AI создал · N%» нужно ровно одно число из него. Берём
    его в SQL — так ai_data остаётся deferred, а ответ не растёт.
    """
    return Lead.ai_data["auto_create_confidence"].as_float()


def parse_form_slug_from_source(source: str | None) -> str | None:
    """Extract the form slug from `lead.source` if it carries one.

    `lead_factory.create_lead_from_submission` writes
    `source = f"form:{slug}"` for form-originated leads. Returns the
    slug (no prefix) or None for non-form / malformed sources.
    """
    if not source:
        return None
    prefix = "form:"
    if not source.startswith(prefix):
        return None
    slug = source[len(prefix):].strip()
    return slug or None


async def resolve_form_for_source(
    db: AsyncSession, source: str | None
) -> tuple[uuid.UUID, str] | None:
    """Look up the WebForm by slug parsed from `source`. Returns
    (form_id, form_name) or None when the source is not a form or the
    form has been deleted (FK SET NULL on the foreign key path)."""
    slug = parse_form_slug_from_source(source)
    if slug is None:
        return None

    from app.forms.models import WebForm

    result = await db.execute(
        select(WebForm.id, WebForm.name).where(WebForm.slug == slug).limit(1)
    )
    row = result.first()
    if row is None:
        return None
    return (row[0], row[1])


async def latest_form_utm_for_lead(
    db: AsyncSession, lead_id: uuid.UUID
) -> dict | None:
    """Return the UTM dict from the most recent `form_submission`
    Activity for the lead, or None when no such Activity exists."""
    from app.activity.models import Activity

    result = await db.execute(
        select(Activity.payload_json)
        .where(Activity.lead_id == lead_id, Activity.type == "form_submission")
        .order_by(Activity.created_at.desc())
        .limit(1)
    )
    payload = result.scalar_one_or_none()
    if not payload:
        return None
    utm = payload.get("utm") if isinstance(payload, dict) else None
    if not utm or not isinstance(utm, dict):
        return None
    return dict(utm)


def _open_count_subquery(reminder_kinds: tuple[str, ...]):
    """Return a correlated SELECT COUNT(*) of Followup rows for a lead
    whose status != 'done' and reminder_kind is in the given set.
    Wrapping as a scalar subquery in the SELECT list — one round-trip,
    no N+1."""
    return (
        select(func.count(Followup.id))
        .where(Followup.lead_id == Lead.id)
        .where(Followup.status != "done")
        .where(Followup.reminder_kind.in_(reminder_kinds))
        .correlate(Lead)
        .scalar_subquery()
    )


def _open_task_filter():
    """Open, non-archived manager task on the outer lead (activities)."""
    return (
        Activity.lead_id == Lead.id,
        Activity.type == "task",
        Activity.task_done.is_(False),
        Activity.archived_at.is_(None),
    )


def _next_task_due_subquery():
    """Earliest due date among the lead's open tasks — «Мои лиды» on a
    phone sorts by it (overdue first). Tasks without a due date are
    ignored here; `_has_open_task_subquery` tells them apart from «нет задачи»."""
    return (
        select(func.min(Activity.task_due_at))
        .where(*_open_task_filter())
        .correlate(Lead)
        .scalar_subquery()
    )


def _has_open_task_subquery():
    return select(Activity.id).where(*_open_task_filter()).correlate(Lead).exists()


async def _resolve_forms_batch(
    db: AsyncSession, slugs: list[str]
) -> dict[str, tuple[uuid.UUID, str]]:
    """One SELECT to resolve a list of form slugs → {slug: (form_id, form_name)}.

    Used by the list path so the whole page costs one query instead of N.
    """
    if not slugs:
        return {}

    from app.forms.models import WebForm

    result = await db.execute(
        select(WebForm.slug, WebForm.id, WebForm.name).where(
            WebForm.slug.in_(slugs)
        )
    )
    return {row[0]: (row[1], row[2]) for row in result.all()}


async def _latest_utms_batch(
    db: AsyncSession, lead_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict]:
    """One SELECT DISTINCT ON (lead_id) to get the latest form_submission
    UTM payload for each lead. Returns {lead_id: utm_dict}.

    Used by the list path so the whole page costs one query instead of N.
    """
    if not lead_ids:
        return {}

    from app.activity.models import Activity

    result = await db.execute(
        select(Activity.lead_id, Activity.payload_json)
        .where(
            Activity.lead_id.in_(lead_ids),
            Activity.type == "form_submission",
        )
        .distinct(Activity.lead_id)
        .order_by(Activity.lead_id, Activity.created_at.desc())
    )
    utms: dict[uuid.UUID, dict] = {}
    for lead_id, payload in result.all():
        if not payload or not isinstance(payload, dict):
            continue
        utm = payload.get("utm")
        if utm and isinstance(utm, dict):
            utms[lead_id] = dict(utm)
    return utms


async def _populate_extras(
    rows: list,
    *,
    db: AsyncSession | None = None,
) -> list[Lead]:
    """Walk the (Lead, primary_contact_name, open_tasks, open_followups)
    tuples and attach the joined values to the Lead instance so the
    Pydantic schema can read them as if they were ORM columns.

    Sprint 3.6: also resolves `source_form_id`/`source_form_name` via
    a batched WebForm query and `latest_utm` via a single batched
    form_submission Activity query. Both are best-effort — if the form
    was deleted or the Activity row is missing, the fields stay None. A
    transient DB error is caught and logged rather than surfacing a 500.
    """
    leads: list[Lead] = []
    for row in rows:
        lead, contact_name, open_tasks, open_followups = row[0], row[1], row[2], row[3]
        lead.primary_contact_name = contact_name  # type: ignore[attr-defined]
        lead.open_tasks_count = open_tasks  # type: ignore[attr-defined]
        lead.open_followups_count = open_followups  # type: ignore[attr-defined]
        # Пятая колонка есть только у списков (см. `_ai_confidence_column`).
        # Карточка лида отдаёт `ai_data` целиком и в ней не нуждается.
        lead.ai_confidence = row[4] if len(row) > 4 else None  # type: ignore[attr-defined]
        # Только у `list_leads` (воронка / «Мои лиды»): ближайшая открытая
        # задача и телефон основного контакта для кнопки «Позвонить».
        extra = getattr(row, "_mapping", {})
        lead.next_task_due_at = extra.get("next_task_due_at")  # type: ignore[attr-defined]
        lead.has_open_task = bool(extra.get("has_open_task"))  # type: ignore[attr-defined]
        lead.primary_contact_phone = extra.get("primary_contact_phone")  # type: ignore[attr-defined]
        # Defaults so Pydantic doesn't complain even if `db` is None.
        lead.source_form_id = None  # type: ignore[attr-defined]
        lead.source_form_name = None  # type: ignore[attr-defined]
        lead.latest_utm = None  # type: ignore[attr-defined]
        leads.append(lead)

    if db is not None:
        try:
            # ── Batch 1: resolve form slugs → (form_id, form_name) ──────────
            slug_to_lead: dict[str, list[Lead]] = {}
            for lead in leads:
                slug = parse_form_slug_from_source(lead.source)
                if slug is not None:
                    slug_to_lead.setdefault(slug, []).append(lead)

            if slug_to_lead:
                form_map = await _resolve_forms_batch(db, list(slug_to_lead.keys()))
                for slug, form_leads in slug_to_lead.items():
                    if slug in form_map:
                        form_id, form_name = form_map[slug]
                        for lead in form_leads:
                            lead.source_form_id = form_id  # type: ignore[attr-defined]
                            lead.source_form_name = form_name  # type: ignore[attr-defined]

            # ── Batch 2: fetch latest UTMs for form-sourced leads ────────────
            form_lead_ids = [
                lead.id for lead in leads if lead.source_form_id is not None
            ]
            if form_lead_ids:
                utm_map = await _latest_utms_batch(db, form_lead_ids)
                for lead in leads:
                    if lead.id in utm_map:
                        lead.latest_utm = utm_map[lead.id]  # type: ignore[attr-defined]
        except Exception:
            log.warning(
                "leads.enrich.error",
                lead_count=len(leads),
                exc_info=True,
            )
            # Fields remain at None defaults — don't crash the list response.

    return leads


async def get_by_id(db: AsyncSession, lead_id: uuid.UUID, workspace_id: uuid.UUID) -> Lead | None:
    """Fetch a single lead with primary-contact name + open work counts.

    The Lead Card needs the same 4 extra fields the list view does
    (`primary_contact_name`, `open_tasks_count`, `open_followups_count`,
    plus the resolved `primary_contact_id` from the row). We attach
    them onto the ORM instance so Pydantic `from_attributes=True`
    serializes them transparently."""
    stmt = (
        select(
            Lead,
            Contact.name.label("primary_contact_name"),
            _open_count_subquery(_TASK_KINDS).label("open_tasks_count"),
            _open_count_subquery(_FOLLOWUP_KINDS).label("open_followups_count"),
        )
        .select_from(Lead)
        .outerjoin(Contact, Contact.id == Lead.primary_contact_id)
        .where(Lead.id == lead_id, Lead.workspace_id == workspace_id)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        return None
    populated = await _populate_extras([row], db=db)
    return populated[0]


async def _slug_for_form_id(
    db: AsyncSession,
    form_id: uuid.UUID,
    workspace_id: uuid.UUID,
) -> str | None:
    """Lookup the slug for a given form_id, scoped to a workspace. Returns
    None when the form has been deleted OR belongs to a different workspace
    (the filter then short-circuits to empty)."""
    from app.forms.models import WebForm

    result = await db.execute(
        select(WebForm.slug)
        .where(WebForm.id == form_id, WebForm.workspace_id == workspace_id)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def list_leads(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    stage_id: uuid.UUID | None = None,
    pipeline_id: uuid.UUID | None = None,
    segment: str | None = None,
    city: str | None = None,
    priority: str | None = None,
    deal_type: str | None = None,
    assigned_to: uuid.UUID | None = None,
    with_participating: bool = False,
    participant_of: uuid.UUID | None = None,
    q: str | None = None,
    form_id: uuid.UUID | None = None,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[Lead], int]:
    """Return (rows, total) — only assignment_status='assigned' leads.

    `with_participating`: к лидам `assigned_to` добавить те, где он
    участник (`lead_participants`) — так человек видит у себя и чужие
    лиды, куда его позвали.

    `participant_of`: только лиды, где этот человек участник, а не
    ответственный — пункт «Я участник» на доске.

    Sprint 2.3 G2: pipeline_id filter scopes the result set to one
    voronka. The /pipeline switcher passes the user-selected pipeline
    id; /today and /leads-pool intentionally don't filter and keep
    aggregating across all of the user's pipelines.
    """
    base = select(Lead).where(
        Lead.workspace_id == workspace_id,
        Lead.assignment_status == "assigned",
        Lead.deleted_at.is_(None),
        # Влитый дубль остаётся в базе с archived_at — в работе его нет.
        Lead.archived_at.is_(None),
    )
    if form_id is not None:
        slug = await _slug_for_form_id(db, form_id, workspace_id)
        if slug is None:
            return [], 0  # unknown / deleted form → nothing matches
        base = base.where(Lead.source == f"form:{slug}")
    if stage_id is not None:
        base = base.where(Lead.stage_id == stage_id)
    if pipeline_id is not None:
        base = base.where(Lead.pipeline_id == pipeline_id)
    if segment is not None:
        base = base.where(Lead.segment == segment)
    if city is not None:
        base = base.where(Lead.city == city)
    if priority is not None:
        base = base.where(Lead.priority == priority)
    if deal_type is not None:
        base = base.where(Lead.deal_type == deal_type)
    if assigned_to is not None and with_participating:
        from app.leads.models import LeadParticipant

        base = base.where(
            or_(
                Lead.assigned_to == assigned_to,
                Lead.id.in_(
                    select(LeadParticipant.lead_id).where(
                        LeadParticipant.user_id == assigned_to
                    )
                ),
            )
        )
    elif assigned_to is not None:
        base = base.where(Lead.assigned_to == assigned_to)
    if participant_of is not None:
        from app.leads.models import LeadParticipant

        base = base.where(
            Lead.assigned_to.is_distinct_from(participant_of),
            Lead.id.in_(
                select(LeadParticipant.lead_id).where(
                    LeadParticipant.user_id == participant_of
                )
            ),
        )
    if q is not None:
        base = base.where(Lead.company_name.ilike(f"%{q}%"))

    count_result = await db.execute(select(func.count()).select_from(base.subquery()))
    total: int = count_result.scalar_one()

    # Add primary contact name + open-task/followup counts to each row
    # via LEFT JOIN + correlated scalar subqueries. One round-trip, no
    # N+1 across the page. `defer()` skips heavy JSONB columns that
    # the list response doesn't include (ai_data, agent_state).
    list_stmt = (
        base.add_columns(
            Contact.name.label("primary_contact_name"),
            _open_count_subquery(_TASK_KINDS).label("open_tasks_count"),
            _open_count_subquery(_FOLLOWUP_KINDS).label("open_followups_count"),
            _ai_confidence_column().label("ai_confidence"),
            _next_task_due_subquery().label("next_task_due_at"),
            _has_open_task_subquery().label("has_open_task"),
            Contact.phone.label("primary_contact_phone"),
        )
        .outerjoin(Contact, Contact.id == Lead.primary_contact_id)
        .options(defer(Lead.ai_data), defer(Lead.agent_state))
        # id — для одинакового created_at (импорт пачкой): без него порядок
        # между страницами плавает, и доска воронки теряла бы лидов.
        .order_by(Lead.created_at.desc(), Lead.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows_result = await db.execute(list_stmt)
    return await _populate_extras(list(rows_result.all()), db=db), total


async def list_pool(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    selection: "LeadSelection",
    *,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[Lead], int]:
    """Страница базы лидов по каноническому описанию выборки (аудит G6).

    Отбор целиком в базе. До G6 сюда доходили только город, сегмент,
    fit_min, форма и needs_review — по одному значению, — а приоритет,
    tier, тип сделки, источник, теги, наличие почты с телефоном и
    текстовый поиск применял браузер к первым 500 строкам. Карточка
    за этой границей не находилась ничем.
    """
    from app.leads.selection import NoMatches, order_by, selection_conditions

    try:
        conds = await selection_conditions(db, selection, workspace_id)
    except NoMatches:
        return [], 0

    base = select(Lead).where(*conds)

    count_result = await db.execute(select(func.count()).select_from(base.subquery()))
    total: int = count_result.scalar_one()

    list_stmt = (
        base.add_columns(
            Contact.name.label("primary_contact_name"),
            _open_count_subquery(_TASK_KINDS).label("open_tasks_count"),
            _open_count_subquery(_FOLLOWUP_KINDS).label("open_followups_count"),
            _ai_confidence_column().label("ai_confidence"),
        )
        .outerjoin(Contact, Contact.id == Lead.primary_contact_id)
        .options(defer(Lead.ai_data), defer(Lead.agent_state))
        .order_by(*order_by())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows_result = await db.execute(list_stmt)
    return await _populate_extras(list(rows_result.all()), db=db), total


async def list_selection_ids(
    db: AsyncSession, workspace_id: uuid.UUID, selection: "LeadSelection"
) -> list[uuid.UUID]:
    """Все идентификаторы выборки, в порядке списка и без страниц.

    Нужен там, где ответ обязан совпасть со списком целиком: проверки
    «экспорт = то, что на экране» сравнивают именно идентификаторы.
    """
    from app.leads.selection import NoMatches, order_by, selection_conditions

    try:
        conds = await selection_conditions(db, selection, workspace_id)
    except NoMatches:
        return []
    rows = await db.execute(select(Lead.id).where(*conds).order_by(*order_by()))
    return [row[0] for row in rows.all()]


async def pool_facets(
    db: AsyncSession, workspace_id: uuid.UUID, selection: "LeadSelection"
) -> dict[str, list[dict]]:
    """Значения фасетов и их размеры по всей выборке на сервере.

    Считается по `selection.scope_only()` — по форме и needs_review, но без
    остальных фильтров. Это семантика, которая была в интерфейсе: число
    рядом с «Кофейни и кафе» говорит, сколько таких карточек в пуле, а не
    сколько их осталось после уже выбранных фасетов. Иначе каждый
    невыбранный фасет показывал бы ноль.

    Семь группировок плюс одна по тегам — фиксированное число запросов,
    а не по запросу на значение.
    """
    from app.leads.selection import NoMatches, selection_conditions, tier_case

    scope = selection.scope_only()
    try:
        conds = await selection_conditions(db, scope, workspace_id)
    except NoMatches:
        return {k: [] for k in _FACET_COLUMNS} | {"tiers": [], "tags": []}

    out: dict[str, list[dict]] = {}
    for key, column in _FACET_COLUMNS.items():
        rows = await db.execute(
            select(column, func.count())
            .where(*conds, column.isnot(None), column != "")
            .group_by(column)
            .order_by(column)
        )
        out[key] = [{"value": value, "count": count} for value, count in rows.all()]

    tier_expr = tier_case()
    tier_rows = await db.execute(
        select(tier_expr.label("tier"), func.count())
        .where(*conds)
        .group_by(tier_expr)
        .order_by(tier_expr)
    )
    out["tiers"] = [{"value": v, "count": c} for v, c in tier_rows.all()]

    # Теги лежат массивом в JSON-колонке: раскладываем её элементами и
    # группируем — одним запросом, а не по запросу на тег.
    # LATERAL: функция раскладывает массив КАЖДОЙ строки, поэтому она
    # обязана стоять в FROM после `leads` и видеть их колонки. Без явного
    # join SQLAlchemy ставит её первой и получается декартово произведение
    # (а Postgres — «missing FROM-clause entry for table leads»).
    # render_derived: без него алиас получает только имя, а колонка
    # набора остаётся безымянной — `AS t(tag)` вместо `AS t`.
    tags_lateral = (
        func.jsonb_array_elements_text(cast(Lead.tags_json, JSONB))
        .table_valued("tag")
        .render_derived(name="lead_tag", with_types=False)
        .lateral()
    )
    tag_rows = await db.execute(
        select(tags_lateral.c.tag, func.count())
        .select_from(Lead)
        .join(tags_lateral, true())
        .where(*conds)
        .group_by(tags_lateral.c.tag)
        .order_by(tags_lateral.c.tag)
    )
    out["tags"] = [{"value": v, "count": c} for v, c in tag_rows.all()]
    return out


async def get_pool_leads_needing_enrichment(
    db: AsyncSession, limit: int = 20
) -> list[Lead]:
    """Sprint 3.9 G4 — pool leads with no succeeded EnrichmentRun in the
    last 30 days. Imported leads (zero runs) are selected first. Drives
    the monthly-per-lead auto-enrich beat."""
    import datetime as _dt

    from app.enrichment.models import EnrichmentRun

    cutoff = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(days=30)
    recent_run_exists = (
        select(EnrichmentRun.id)
        .where(
            EnrichmentRun.lead_id == Lead.id,
            EnrichmentRun.status == "succeeded",
            EnrichmentRun.finished_at >= cutoff,
        )
        .exists()
    )
    stmt = (
        select(Lead)
        .where(
            Lead.assignment_status == "pool",
            Lead.archived_at.is_(None),
            Lead.deleted_at.is_(None),
            ~recent_run_exists,
        )
        .order_by(Lead.created_at.asc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def create_lead(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    payload: dict[str, Any],
    *,
    assigned_to: uuid.UUID | None = None,
    assignment_status: str = "assigned",
) -> Lead:
    now = datetime.now(timezone.utc)
    lead = Lead(
        workspace_id=workspace_id,
        assignment_status=assignment_status,
        assigned_to=assigned_to,
        assigned_at=now if assigned_to else None,
        **payload,
    )
    db.add(lead)
    await db.flush()
    await db.refresh(lead)
    return lead


async def update_lead(db: AsyncSession, lead: Lead, patch_dict: dict[str, Any]) -> Lead:
    for field, value in patch_dict.items():
        setattr(lead, field, value)
    await db.flush()
    await db.refresh(lead)
    return lead


async def destroy_lead(db: AsyncSession, lead: Lead) -> None:
    """Permanent, irreversible hard delete. Gated to admin/head at the
    router layer — see `soft_delete_lead` for the everyday Trash path."""
    await db.delete(lead)
    await db.flush()


async def soft_delete_lead(db: AsyncSession, lead: Lead, user_id: uuid.UUID) -> None:
    """Move a lead to Trash: sets deleted_at/deleted_by, no data loss."""
    lead.deleted_at = datetime.now(timezone.utc)
    lead.deleted_by = user_id
    await db.flush()


async def restore_lead(db: AsyncSession, lead: Lead) -> None:
    """Clear deleted_at/deleted_by, returning the lead to active lists."""
    lead.deleted_at = None
    lead.deleted_by = None
    await db.flush()
    # Роутер отдаёт этот же объект в LeadOut уже после commit —
    # без refresh `updated_at` протух бы на flush (ARCH-DELTA-004).
    await db.refresh(lead)


async def list_trash(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    page: int = 1,
    page_size: int = 50,
    assigned_to: uuid.UUID | None = None,
    q: str | None = None,
) -> tuple[list[Lead], int]:
    """Return (rows, total) of soft-deleted leads only, most recently
    deleted first. `assigned_to` narrows the view to one owner — a manager
    only sees his own deleted leads. `q` matches like the lead base search."""
    from app.leads.selection import _text_condition

    base = select(Lead).where(
        Lead.workspace_id == workspace_id,
        Lead.deleted_at.isnot(None),
    )
    if assigned_to is not None:
        base = base.where(Lead.assigned_to == assigned_to)
    if q and q.strip():
        base = base.where(_text_condition(q.strip()))

    count_result = await db.execute(select(func.count()).select_from(base.subquery()))
    total: int = count_result.scalar_one()

    list_stmt = (
        base.add_columns(
            Contact.name.label("primary_contact_name"),
            _open_count_subquery(_TASK_KINDS).label("open_tasks_count"),
            _open_count_subquery(_FOLLOWUP_KINDS).label("open_followups_count"),
            _ai_confidence_column().label("ai_confidence"),
        )
        .outerjoin(Contact, Contact.id == Lead.primary_contact_id)
        .options(defer(Lead.ai_data), defer(Lead.agent_state))
        .order_by(Lead.deleted_at.desc(), Lead.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    rows_result = await db.execute(list_stmt)
    return await _populate_extras(list(rows_result.all()), db=db), total


async def claim_lead(
    db: AsyncSession,
    lead_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Lead | None:
    """Race-safe atomic UPDATE — returns None if already claimed."""
    stmt = (
        update(Lead)
        .where(
            Lead.id == lead_id,
            Lead.workspace_id == workspace_id,
            Lead.assignment_status == "pool",
            Lead.assigned_to.is_(None),
            Lead.deleted_at.is_(None),
            Lead.archived_at.is_(None),
        )
        .values(
            assigned_to=user_id,
            assigned_at=func.now(),
            assignment_status="assigned",
        )
        .returning(Lead)
    )
    result = await db.execute(stmt)
    await db.flush()
    return result.scalar_one_or_none()


async def unclaim_lead(
    db: AsyncSession,
    lead_id: uuid.UUID,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
) -> Lead | None:
    """Atomic UPDATE that returns a lead to the pool. Returns None if the
    lead isn't assigned to `user_id` (so callers can surface a 403/404).
    """
    stmt = (
        update(Lead)
        .where(
            Lead.id == lead_id,
            Lead.workspace_id == workspace_id,
            Lead.assigned_to == user_id,
            Lead.assignment_status == "assigned",
        )
        .values(
            assigned_to=None,
            assigned_at=None,
            assignment_status="pool",
        )
        .returning(Lead)
    )
    result = await db.execute(stmt)
    await db.flush()
    return result.scalar_one_or_none()


async def claim_sprint(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    cities: list[str],
    segment: str | None = None,
    limit: int = 20,
) -> list[Lead]:
    """Race-safe N-claim using FOR UPDATE SKIP LOCKED."""
    # Step 1: select candidate IDs (SKIP LOCKED avoids blocking concurrent sprints)
    # Только живые свободные карточки: без этих условий спринт выдавал
    # менеджеру лиды из корзины и влитые дубли (BUG-31, BUG-32).
    where_parts = [
        "workspace_id = :workspace_id",
        "assignment_status = 'pool'",
        "assigned_to IS NULL",
        "deleted_at IS NULL",
        "archived_at IS NULL",
    ]
    params: dict[str, Any] = {"workspace_id": workspace_id, "limit": limit}

    if cities:
        where_parts.append("city = ANY(:cities)")
        params["cities"] = cities

    if segment is not None:
        where_parts.append("segment = :segment")
        params["segment"] = segment

    where_clause = " AND ".join(where_parts)
    sql = text(
        f"SELECT id FROM leads WHERE {where_clause} "
        "ORDER BY fit_score DESC NULLS LAST, created_at ASC "
        "LIMIT :limit FOR UPDATE SKIP LOCKED"
    )
    id_result = await db.execute(sql, params)
    candidate_ids = [row[0] for row in id_result.fetchall()]

    # Step 2: claim each candidate individually (only if still pool)
    claimed: list[Lead] = []
    for lead_id in candidate_ids:
        stmt = (
            update(Lead)
            .where(Lead.id == lead_id, Lead.assignment_status == "pool")
            .values(
                assigned_to=user_id,
                assigned_at=func.now(),
                assignment_status="assigned",
            )
            .returning(Lead)
        )
        result = await db.execute(stmt)
        lead = result.scalar_one_or_none()
        if lead is not None:
            claimed.append(lead)

    await db.flush()
    return claimed


async def assign_leads_by_ids(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    lead_ids: list[uuid.UUID],
    to_user_id: uuid.UUID,
    *,
    only_pool: bool = True,
) -> tuple[list[Lead], int]:
    """Выдать конкретные карточки менеджеру. Returns (assigned, skipped).

    Уже принадлежащие цели карточки пропускаем (идемпотентность),
    удалённые — тоже.

    При `only_pool=True` (по умолчанию) карточки не из пула тоже
    пропускаем — режим «список id» из пула не должен молча вырывать
    карточку у другого менеджера. При `only_pool=False` (явный
    перехват) занятую чужую карточку забираем, сохраняя прежнего
    владельца в `transferred_from` — та же семантика, что у
    transfer_lead, чтобы история передач не рвалась.

    Блокируем строки FOR UPDATE в порядке возрастания id: два
    одновременных назначения на пересекающихся наборах сериализуются
    без взаимной блокировки.
    """
    if not lead_ids:
        return [], 0

    locked = await db.execute(
        select(Lead)
        .where(
            Lead.id.in_(lead_ids),
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
            Lead.archived_at.is_(None),
        )
        .order_by(Lead.id)
        .with_for_update()
    )
    rows = list(locked.scalars().all())

    now = datetime.now(timezone.utc)
    assigned: list[Lead] = []
    for lead in rows:
        if lead.assigned_to == to_user_id:
            continue
        if only_pool and lead.assignment_status != "pool":
            continue
        if lead.assigned_to is not None:
            lead.transferred_from = lead.assigned_to
            lead.transferred_at = now
        lead.assigned_to = to_user_id
        lead.assigned_at = now
        lead.assignment_status = "assigned"
        assigned.append(lead)

    await db.flush()
    if assigned:
        # После flush `updated_at` протухает (`onupdate=func.now()`), и
        # ленивая догрузка в async уже невозможна — ответ роутера падал на
        # сериализации с MissingGreenlet. Перечитываем выданные строки одним
        # SELECT, как это делает выдача по фильтру.
        await db.execute(
            select(Lead)
            .where(Lead.id.in_([lead.id for lead in assigned]))
            .execution_options(populate_existing=True)
        )
    return assigned, len(lead_ids) - len(assigned)


async def assign_pool_by_filter(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    to_user_id: uuid.UUID,
    selection: "LeadSelection",
    *,
    limit: int,
) -> list[Lead]:
    """Выдать до `limit` карточек ИЗ ПУЛА по той же выборке, что на экране.

    Фильтр приходит каноническим описанием (аудит G6). До этого здесь жил
    свой набор из трёх условий — города, сегмент, fit_min, — поэтому
    действие с названием «по фильтру» работало не по тому фильтру, который
    видел человек.

    Порядок и защита от гонки прежние: кандидаты выбираются
    `FOR UPDATE SKIP LOCKED`, затем каждый обновляется адресно с повторной
    проверкой `assignment_status = 'pool'`, так что параллельное «взять в
    работу» не перезаписывается. Сырой SQL заменён на тот же построитель
    условий — один источник правды, без потери SKIP LOCKED.
    """
    from app.leads.selection import NoMatches, order_by, selection_conditions

    # Выдача всегда идёт из пула, чем бы ни было заполнено описание.
    selection = selection.with_(assignment_status="pool")
    try:
        conds = await selection_conditions(db, selection, workspace_id)
    except NoMatches:
        return []

    candidate_stmt = (
        select(Lead.id)
        .where(*conds)
        .order_by(*order_by())
        .limit(limit)
        .with_for_update(skip_locked=True, of=Lead)
    )
    candidate_ids = [row[0] for row in (await db.execute(candidate_stmt)).fetchall()]

    assigned: list[Lead] = []
    for lead_id in candidate_ids:
        stmt = (
            update(Lead)
            .where(Lead.id == lead_id, Lead.assignment_status == "pool")
            .values(
                assigned_to=to_user_id,
                assigned_at=func.now(),
                assignment_status="assigned",
            )
            .returning(Lead)
        )
        lead = (await db.execute(stmt)).scalar_one_or_none()
        if lead is not None:
            assigned.append(lead)

    await db.flush()
    return assigned


async def transfer_lead(
    db: AsyncSession,
    lead: Lead,
    to_user_id: uuid.UUID,
    comment: str | None = None,  # noqa: ARG001 — stored in activity log (Task 4)
) -> Lead:
    """Transfer ownership, recording the previous assignee.

    Acquires a row-level lock on `leads` before the write so two
    concurrent transfers on the same lead serialize — without this,
    `transferred_from` can be lost (the second writer reads the row
    after the first has already overwritten `assigned_to`)."""
    now = datetime.now(timezone.utc)
    # SELECT … FOR UPDATE the lead row. Lock is released at txn commit.
    locked = await db.execute(
        select(Lead).where(Lead.id == lead.id).with_for_update()
    )
    fresh = locked.scalar_one()
    fresh.transferred_from = fresh.assigned_to
    fresh.transferred_at = now
    fresh.assigned_to = to_user_id
    fresh.assigned_at = now
    fresh.assignment_status = "assigned"
    await db.flush()
    await db.refresh(fresh)
    return fresh
