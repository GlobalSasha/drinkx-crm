"""Convert a public form submission into a Lead + optional Activity.

The form's `fields_json` is just configuration — what actually arrives
in the submission is whatever the manager wired into the embed. We map
common keys (RU + EN) to canonical Lead fields; everything else stays
in `FormSubmission.raw_payload` for forensic reference.

ADR-007 compliance: the form *captures* a lead but never assigns it
to a manager, never advances stage, never triggers AI auto-actions.
The new lead lands in pool — manager picks it up via the existing
claim-from-pool flow.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import Activity
from app.common.email import normalize_email
from app.common.phone import to_e164
from app.contacts.models import Contact
from app.forms.models import WebForm
from app.leads.models import Lead

log = structlog.get_logger()


# Lowercase form-key → canonical Lead field. Lookup is case-insensitive
# and normalises whitespace + underscores → hyphens so "Company Name",
# "company_name", "company-name" all hit `company_name`.
FORM_FIELD_TO_LEAD: dict[str, str] = {
    # Company name
    "company_name":  "company_name",
    "company name":  "company_name",
    "company":       "company_name",
    "название":      "company_name",
    "название компании": "company_name",
    "наименование":  "company_name",
    "name":          "company_name",
    # Email
    "email":         "email",
    "e-mail":        "email",
    "почта":         "email",
    # Phone
    "phone":         "phone",
    "телефон":       "phone",
    "тел":           "phone",
    "mobile":        "phone",
    # Website
    "website":       "website",
    "сайт":          "website",
    "url":           "website",
    # City
    "city":          "city",
    "город":         "city",
    # Country / address — own columns, not squeezed into city
    "country":       "country",
    "страна":        "country",
    "address":       "address",
    "адрес":         "address",
    # INN
    "inn":           "inn",
    "инн":           "inn",
    # Notes — surfaced as a comment Activity, not a Lead column
    "comment":       "notes",
    "comments":      "notes",
    "message":       "notes",
    "комментарий":   "notes",
    "сообщение":     "notes",
    "вопрос":        "notes",
}


def _normalize_key(k: str) -> str:
    return (k or "").strip().lower().replace("_", " ").replace("-", " ").strip()


# Person-name keys (clean fields). Bare "name" stays mapped to company_name,
# so it is intentionally excluded here.
PERSON_NAME_KEYS: tuple[str, ...] = (
    "имя", "фио", "ф.и.о.", "контактное лицо", "ваше имя",
    "как вас зовут", "contact name", "contact_name", "контакт",
)
# Free-text message keys, priority order.
QUESTION_KEYS: tuple[str, ...] = (
    "вопрос", "question", "сообщение", "message",
    "комментарий", "comment", "comments",
)
# Normalized blob labels that count as the free-text message.
_MESSAGE_LABELS = {"сообщение", "вопрос", "message", "comment", "comments", "комментарий"}
# Normalized blob labels excluded from the structured-fields summary.
_SUMMARY_EXCLUDE = _MESSAGE_LABELS | {
    "имя", "фио", "ф.и.о.", "контактное лицо", "ваше имя", "name", "контакт",
    "источник", "source", "email", "e-mail", "почта",
    "телефон", "phone", "тел", "mobile",
}


def _clean(text: str) -> str:
    """Collapse all runs of whitespace (incl. newlines) to single spaces."""
    return " ".join(str(text).split())


def _lookup(payload: Any, keys: tuple[str, ...]) -> str | None:
    """First non-empty value whose normalized key matches one of `keys`.
    Preserves the value's internal whitespace (callers collapse if needed)."""
    if not isinstance(payload, dict):
        return None
    norm_map = {_normalize_key(str(k)): v for k, v in payload.items()}
    for key in keys:
        v = norm_map.get(_normalize_key(key))
        if v not in (None, ""):
            return str(v).strip()
    return None


def _parse_labeled_block(text: str | None) -> list[tuple[str, str]]:
    """Split a newline-separated `Label: value` blob into ordered
    (label, value) pairs. Accepts ASCII ':' and full-width '：'. Returns
    [] when the text is not such a block."""
    pairs: list[tuple[str, str]] = []
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        positions = [line.find(c) for c in (":", "：") if line.find(c) > 0]
        if not positions:
            continue
        idx = min(positions)
        label = line[:idx].strip()
        value = line[idx + 1:].strip()
        if label and value:
            pairs.append((label, value))
    return pairs


def extract_person_name(payload: Any, *, limit: int = 120) -> str | None:
    """Contact person's name: a clean person-name field, else the `Имя:`/
    `ФИО:` line inside the message blob, else None."""
    v = _lookup(payload, PERSON_NAME_KEYS)
    if v:
        return _clean(v)[:limit]
    pairs = _parse_labeled_block(_lookup(payload, QUESTION_KEYS))
    name = next(
        (val for lbl, val in pairs if _normalize_key(lbl) in PERSON_NAME_KEYS),
        None,
    )
    return _clean(name)[:limit] if name else None


def extract_question(payload: Any, *, limit: int = 200) -> str | None:
    """The visitor's free-text message, or None when there is none
    (e.g. landing forms carrying only structured fields)."""
    raw = _lookup(payload, QUESTION_KEYS)
    if not raw:
        return None
    pairs = _parse_labeled_block(raw)
    if len(pairs) >= 2:  # a real Label:value blob, not a one-line message
        msg = next((val for lbl, val in pairs if _normalize_key(lbl) in _MESSAGE_LABELS), None)
        return _clean(msg)[:limit] if msg else None
    return _clean(raw)[:limit]


def extract_summary(payload: Any, *, limit: int = 200) -> str:
    """One-line recap of a structured blob (used when there is no
    free-text question): `Label: value · Label: value`, contact fields
    and noise excluded. Empty when the payload is not a blob."""
    pairs = _parse_labeled_block(_lookup(payload, QUESTION_KEYS))
    if len(pairs) < 2:
        return ""
    kept = [f"{lbl}: {val}" for lbl, val in pairs if _normalize_key(lbl) not in _SUMMARY_EXCLUDE]
    return _clean(" · ".join(kept))[:limit]


def _project_payload(payload: dict[str, Any]) -> dict[str, str]:
    """Walk the raw payload, return {canonical_field: stringified_value}.
    Only collects values for known canonical fields; everything else
    survives in raw_payload on FormSubmission for the manager to inspect."""
    out: dict[str, str] = {}
    if not isinstance(payload, dict):
        return out
    for raw_key, raw_val in payload.items():
        if raw_val is None or raw_val == "":
            continue
        norm = _normalize_key(str(raw_key))
        # Try direct lookup (with both space-normalised and original key)
        target = FORM_FIELD_TO_LEAD.get(norm) or FORM_FIELD_TO_LEAD.get(
            norm.replace(" ", "_")
        )
        if not target:
            continue
        # Don't overwrite an earlier-seen value for the same target
        if target in out:
            continue
        if isinstance(raw_val, (list, tuple)):
            raw_val = ", ".join(str(v) for v in raw_val if v)
        out[target] = str(raw_val).strip()
    return out


# Длины колонок `leads` (app/leads/models.py).
_LEAD_COL_MAX = {"email": 254, "phone": 30, "website": 512, "city": 120, "inn": 20}


async def _find_existing_lead(
    session: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    email: str | None,
    phone: str | None,
) -> Lead | None:
    """Return a LIVE lead in `workspace_id` whose normalized email or E.164
    phone matches the submission, else None — intake dedup (B3).

    Keys on normalized email / E.164 phone ONLY (never the free-mail-excluded
    corporate domain that `dedup.find_duplicates` uses) so a webform repeat
    from the same person attaches to their existing lead instead of forking a
    duplicate. Oldest live lead wins (deterministic). A deleted lead doesn't
    count: if that client writes again, it is a new lead, otherwise the request
    would land on a card nobody can see.
    """
    from sqlalchemy import or_, select

    norm_email = normalize_email(email)
    e164 = to_e164(phone)
    keys = []
    if norm_email:
        keys.append(Lead.email_normalized == norm_email)
    if e164:
        keys.append(Lead.phone_e164 == e164)
    if not keys:
        return None

    stmt = (
        select(Lead)
        .where(
            Lead.workspace_id == workspace_id,
            Lead.archived_at.is_(None),
            Lead.deleted_at.is_(None),
            or_(*keys),
        )
        .order_by(Lead.created_at.asc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalars().first()


async def _lead_has_contact(
    session: AsyncSession,
    *,
    lead_id: uuid.UUID,
    email: str | None,
    phone: str | None,
) -> bool:
    """Есть ли у лида контакт с тем же email (без учёта регистра) или тем же
    телефоном в E.164."""
    from sqlalchemy import or_, select

    keys = []
    norm_email = normalize_email(email)
    e164 = to_e164(phone)
    if norm_email:
        keys.append(Contact.email_normalized == norm_email)
    if e164:
        keys.append(Contact.phone_e164 == e164)
    if not keys:
        return False
    res = await session.execute(
        select(Contact.id).where(Contact.lead_id == lead_id, or_(*keys)).limit(1)
    )
    return res.scalar_one_or_none() is not None


async def create_lead_from_submission(
    session: AsyncSession,
    *,
    form: WebForm,
    payload: dict[str, Any],
    source_domain: str | None,
    utm: dict[str, str] | None = None,
) -> Lead:
    """Build the Lead + form_submission Activity (+ optional comment
    Activity if the payload included a freeform note) in the caller's
    session. Caller commits.

    Two activities are emitted by design — separating them lets the
    Activity Feed render the manager-facing comment as plain text while
    the form_submission row carries the structured provenance
    (form_name/slug/source_domain/utm) that is searchable and survives
    re-rendering even if the comment is later edited.
    """
    from app.pipelines import repositories as pipelines_repo

    projected = _project_payload(payload)

    # Company name fallback chain: explicit field → source domain →
    # form-name suffix. Never empty, never None.
    company = projected.pop("company_name", "") or (source_domain or "").strip()
    if not company:
        company = f"Заявка с формы {form.name}"
    company = company[:255]

    notes = projected.pop("notes", None)

    # Resolve target placement: form's explicit target wins, else
    # workspace default first stage.
    pipeline_id = form.target_pipeline_id
    stage_id = form.target_stage_id
    if pipeline_id is None or stage_id is None:
        first = await pipelines_repo.get_default_first_stage(
            session, form.workspace_id
        )
        if first is not None:
            fallback_pipeline, fallback_stage = first
            pipeline_id = pipeline_id or fallback_pipeline
            stage_id = stage_id or fallback_stage

    # Intake dedup (B3): a repeat submission from the same person —
    # matched on normalized email OR E.164 phone — attaches to the
    # existing LIVE lead instead of forking a duplicate. Flag it for the
    # manager (needs_review) and skip the owner-routing block below so we
    # don't re-assign / re-task an already-owned lead.
    existing = await _find_existing_lead(
        session,
        workspace_id=form.workspace_id,
        email=projected.get("email"),
        phone=projected.get("phone"),
    )
    if existing is not None:
        existing.needs_review = True
        lead = existing
    else:
        lead_kwargs: dict[str, Any] = {
            "workspace_id": form.workspace_id,
            "pipeline_id": pipeline_id,
            "stage_id": stage_id,
            "company_name": company,
            "assignment_status": "pool",
            "tags_json": [],
            # Source surfaces in the lead-card chip strip — manager sees
            # which form delivered the lead at a glance.
            "source": f"form:{form.slug}"[:60],
        }
        # Copy optional projected fields straight onto the model. Режем по
        # длине своей колонки: общий срез в 300 символов был длиннее телефона
        # (30) и ИНН (20), база отвечала ошибкой, и заявка с сайта терялась
        # (BUG-21).
        for col, max_len in _LEAD_COL_MAX.items():
            v = projected.get(col)
            if v:
                lead_kwargs[col] = v[:max_len]
        if projected.get("country"):
            lead_kwargs["country"] = projected["country"][:80]
        if projected.get("address"):
            lead_kwargs["address"] = projected["address"][:500]

        lead = Lead(**lead_kwargs)
        session.add(lead)
        await session.flush()

    # Web-form contact (ADR-012): a submission carrying an email or phone
    # becomes a first-class Contact + primary ЛПР, so the lead card's
    # «Контакты» tab and one-click call/email work without manual entry.
    #
    # BUG-44: при повторной заявке контакт брался из полей старого лида и
    # добавлялся каждый раз заново. Теперь берём то, что прислали в этой
    # заявке, и пропускаем, если такой контакт у лида уже есть.
    if existing is None:
        contact_email, contact_phone = lead.email, lead.phone
    else:
        contact_email = (projected.get("email") or "")[: _LEAD_COL_MAX["email"]] or None
        contact_phone = (projected.get("phone") or "")[: _LEAD_COL_MAX["phone"]] or None
        if (contact_email or contact_phone) and await _lead_has_contact(
            session, lead_id=lead.id, email=contact_email, phone=contact_phone
        ):
            contact_email = contact_phone = None
    if contact_email or contact_phone:
        contact = Contact(
            workspace_id=lead.workspace_id,
            lead_id=lead.id,
            name=(extract_person_name(payload) or contact_email or contact_phone or "Контакт с формы")[:120],
            email=contact_email,
            phone=contact_phone,
            source="webform",
            confidence="high",
            verified_status="verified",
        )
        session.add(contact)
        await session.flush()
        if lead.primary_contact_id is None:
            lead.primary_contact_id = contact.id

    # UTM attribution (Odoo utm pattern): resolve source/medium/campaign names
    # into per-workspace dictionary rows and stamp their ids onto the lead, so
    # channel analytics become a GROUP BY. New names are auto-created.
    #
    # BUG-44: повторная заявка не перетирает первоначальный источник лида —
    # иначе аналитика каналов приписывала клиента последней рекламе. Метки
    # ставим только новому лиду или лиду, у которого их ещё нет. Сами UTM
    # этой заявки остаются в FormSubmission.utm_json.
    if utm and (
        existing is None
        or (
            existing.utm_source_id is None
            and existing.utm_medium_id is None
            and existing.utm_campaign_id is None
        )
    ):
        from app.utm.services import resolve_utm

        ids = await resolve_utm(session, form.workspace_id, utm)
        lead.utm_source_id = ids["utm_source_id"]
        lead.utm_medium_id = ids["utm_medium_id"]
        lead.utm_campaign_id = ids["utm_campaign_id"]

        # «Метка с сайта»: a brand-new lead whose utm_source matches a lead
        # source's site tag gets that source instead of the generic «Сайт».
        # A dedup hit keeps whatever source the existing lead already has.
        if existing is None:
            from app.lead_sources.services import match_utm_source

            lead.source_id = await match_utm_source(
                session, workspace_id=form.workspace_id, utm_source=utm.get("utm_source")
            )

    # Sprint «Website Leads Intake»: route to the form's fixed owner and
    # drop a "Связаться" task. No owner → lead stays in pool (legacy
    # behaviour). Deterministic, NOT AI — this is system-created routing.
    # Only for brand-new leads: a dedup hit keeps its current owner /
    # stage (B3) — re-assigning + re-tasking an existing lead would be
    # surprising and could yank it from another manager.
    if existing is None and form.default_assignee_id:
        now = datetime.now(timezone.utc)
        lead.assignment_status = "assigned"
        lead.assigned_to = form.default_assignee_id
        lead.assigned_at = now
        try:
            sla_hours = int(form.contact_task_sla_hours or 2)
        except (TypeError, ValueError):
            sla_hours = 2
        session.add(
            Activity(
                lead_id=lead.id,
                user_id=None,
                type="task",
                body="Связаться с заявкой",
                task_due_at=now + timedelta(hours=sla_hours),
            )
        )

    if notes:
        session.add(
            Activity(
                lead_id=lead.id,
                user_id=None,
                type="comment",
                # `body` is the canonical comment text the Activity Feed renders
                # (FeedItemComment reads item.body). Mirror it into payload_json
                # for forensic metadata (source/form_slug). Without body the
                # webform comment showed up as an empty entry in the card.
                body=notes[:5000],
                payload_json={
                    "text": notes[:5000],
                    "source": "webform",
                    "form_slug": form.slug,
                },
            )
        )

    # Always emit a form_submission Activity — the canonical record that
    # this lead arrived via a public form. The Activity Feed renders this
    # with form_name + source_domain + utm chips so the manager sees
    # provenance at a glance without opening the FormSubmission row.
    session.add(
        Activity(
            lead_id=lead.id,
            user_id=None,
            type="form_submission",
            payload_json={
                "form_name": form.name,
                "form_slug": form.slug,
                "source_domain": (source_domain or "")[:300],
                "utm": dict(utm) if utm else {},
            },
        )
    )

    # Sprint 2.5 G1: fan out to the Automation Builder. Wrapped in
    # safe_evaluate_trigger so a misconfigured automation can't roll
    # back the public form-submission transaction (worst case: lead
    # is created but no automation fires; ops sees the warning log).
    from app.automation_builder.services import safe_evaluate_trigger

    await safe_evaluate_trigger(
        session,
        workspace_id=lead.workspace_id,
        trigger="form_submission",
        lead=lead,
        payload={"form_id": str(form.id)},
    )

    return lead


__all__ = ["FORM_FIELD_TO_LEAD", "create_lead_from_submission"]
