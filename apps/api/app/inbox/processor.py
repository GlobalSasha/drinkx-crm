"""Per-message processing — parse Gmail dict → match → store.

Called by `app.inbox.sync` for every Gmail message we pull (history
backfill + every-5-min incremental tick).

Behaviour:
- Dedup against `activities.gmail_message_id` AND `inbox_items.gmail_message_id`.
- Match via `matcher.match_email`. Confidence ≥ 0.8 → write an Activity row
  attached to the matched lead. Lower confidence (or no match) →
  unmatched senders dispatch the auto-create Celery task without writing
  an InboxItem row.
- Per-message try/except: ANY failure returns False without raising.

ADR-019: Activity.user_id records the channel's owner (audit trail).
The lead-card feed never filters by user_id; emails are always lead-scoped.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import Activity
from app.config import get_settings
from app.inbox.email_parser import (
    extract_body,
    headers_to_dict,
    is_sent_message,
    parse_email_address,
    parse_email_list,
    parse_rfc2822,
)
from app.inbox.matcher import match_email
from app.inbox.models import InboxItem

log = structlog.get_logger()

# Skip storing raw payload if it would bloat the row past 50KB.
MAX_RAW_PAYLOAD_BYTES = 50_000


# ---------------------------------------------------------------------------
# Routing — pure decision layer applied before any DB writes.
# ---------------------------------------------------------------------------

EmailRoute = Literal["attach_to_lead", "inbox", "ignore"]


@dataclass(frozen=True)
class RoutingDecision:
    route: EmailRoute
    reason: str


# Senders that are almost always automated (newsletter / notification /
# bounce). Matched as a case-insensitive prefix on the local-part.
_NOREPLY_PREFIXES: tuple[str, ...] = (
    "noreply@",
    "no-reply@",
    "donotreply@",
    "newsletter@",
    "mailer-daemon@",
    "postmaster@",
)

# Substrings in the local-part that mark the address as automated even when
# a prefix doesn't match. Catches `workspace-noreply@google.com`,
# `email-noreply@playstation.com`, `noreply-orders@...`, etc. — Gmail
# screenshots showed AI burning tokens on these.
_NOREPLY_SUBSTRINGS: tuple[str, ...] = (
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
)

# Local-parts that are almost always service / marketing addresses on
# unknown corporate domains: catalog blasts, webinar invites, "наши
# спецпредложения" mailings. Override applies when the sender is a
# known contact / known company — then this is a real touchpoint.
_SERVICE_LOCAL_PARTS: frozenset[str] = frozenset(
    {
        "info", "support", "hello", "hi", "team",
        "marketing", "news", "newsletter", "contact",
        "press", "media", "events", "webinar", "academy",
        "billing", "invoice", "accounts", "finance",
    }
)

# Substrings that, if present in subject or body preview, mark the message
# as bulk/marketing. Case-insensitive match.
_UNSUB_KEYWORDS: tuple[str, ...] = (
    "unsubscribe",
    "отписаться",
    "рассылка",
    "you are receiving this",
)

# Mailbox providers used by individuals. A sender on one of these domains
# only goes to the inbox if the subject/body mentions a Drinkx-related
# keyword — otherwise silent ignore.
_PERSONAL_DOMAINS: frozenset[str] = frozenset(
    {
        "gmail.com",
        "mail.ru",
        "yandex.ru",
        "yahoo.com",
        "outlook.com",
        "hotmail.com",
        "icloud.com",
        "bk.ru",
        "list.ru",
        "inbox.ru",
    }
)

# Topical keywords that suggest a personal-mailbox message is a real
# inquiry rather than personal correspondence. Case-insensitive substring.
_KEYWORDS: tuple[str, ...] = (
    "drinkx",
    "дринкикс",
    "дринкх",
    "станция",
    "кофе станция",
    "автомат",
    "концентрат",
    "экстракт",
    "напиток",
    "пилот",
    "установка",
    "коммерческое",
    "сотрудничество",
    "прайс",
    "стоимость",
    "продажа",
)


def _domain_of(email: str) -> str:
    if not email or "@" not in email:
        return ""
    return email.rsplit("@", 1)[1].strip().lower()


def _haystack(subject: str | None, body_preview: str | None) -> str:
    return " ".join(s for s in (subject, body_preview) if s).lower()


def route_email(
    *,
    from_email: str,
    subject: str | None,
    body_preview: str | None,
    has_known_company: bool,
    has_known_contact: bool,
    headers: dict[str, str] | None = None,
) -> RoutingDecision:
    """Decide where this email goes before any DB writes.

    Pure function — no side effects, no I/O. The caller resolves
    `has_known_company` (workspace's companies.domain) and
    `has_known_contact` (workspace's contacts.email) and applies the
    returned decision afterwards. `headers` is the lowercase-keyed dict
    from `headers_to_dict`; passed-through so we can read RFC bulk-mail
    headers without parsing the raw payload twice.

    Priority (first match wins):
      1. RFC bulk-mail headers (`List-Unsubscribe`, `Precedence: bulk`,
         `Auto-Submitted`)                                  → ignore
      2. Sender prefix in `_NOREPLY_PREFIXES`               → ignore
      3. Sender local-part contains noreply / no-reply / ... → ignore
      4. Subject/body contains an unsubscribe keyword       → ignore
      5. Known company-domain OR known contact-email        → attach
      6. Personal mailbox provider + topical keyword        → inbox
      7. Unknown corporate domain                           → inbox
      8. Personal mailbox provider, no topical keyword      → ignore
    """
    sender = (from_email or "").strip().lower()

    # RFC 2369 / RFC 3834 — explicit bulk-mail signals. Catches Substack,
    # PlayStation Plus, Google Workspace, iiko webinar invites and 99% of
    # marketing mail before we even consider running AI over them.
    h = headers or {}
    if h.get("list-unsubscribe") or h.get("list-unsubscribe-post"):
        return RoutingDecision("ignore", "list_unsubscribe_header")
    precedence = (h.get("precedence") or "").strip().lower()
    if precedence in ("bulk", "list", "junk"):
        return RoutingDecision("ignore", "precedence_bulk")
    auto_submitted = (h.get("auto-submitted") or "").strip().lower()
    if auto_submitted and auto_submitted != "no":
        return RoutingDecision("ignore", "auto_submitted")

    if any(sender.startswith(p) for p in _NOREPLY_PREFIXES):
        return RoutingDecision("ignore", "noreply_sender")

    # Substring catch — workspace-noreply@google.com, email-noreply@...
    local_part = sender.split("@", 1)[0] if "@" in sender else sender
    if any(s in local_part for s in _NOREPLY_SUBSTRINGS):
        return RoutingDecision("ignore", "noreply_substring")

    # Service local-parts from unknown corporate domains — bulk-mail
    # senders that didn't bother shipping List-Unsubscribe. Known
    # senders are exempt (attach path wins below).
    if local_part in _SERVICE_LOCAL_PARTS and not has_known_contact and not has_known_company:
        return RoutingDecision("ignore", "service_local_part")

    text = _haystack(subject, body_preview)
    if any(k in text for k in _UNSUB_KEYWORDS):
        return RoutingDecision("ignore", "unsubscribe_keyword")

    if has_known_contact:
        return RoutingDecision("attach_to_lead", "known_contact")
    if has_known_company:
        return RoutingDecision("attach_to_lead", "known_company")

    domain = _domain_of(sender)
    if domain in _PERSONAL_DOMAINS:
        if any(k in text for k in _KEYWORDS):
            return RoutingDecision("inbox", "personal_domain_keyword")
        return RoutingDecision("ignore", "personal_no_keyword")

    return RoutingDecision("inbox", "unknown_corporate_domain")


async def _already_processed(
    session: AsyncSession, *, gmail_message_id: str
) -> bool:
    """True if either an Activity or InboxItem already references this id."""
    res = await session.execute(
        select(Activity.id)
        .where(Activity.gmail_message_id == gmail_message_id)
        .limit(1)
    )
    if res.scalar_one_or_none() is not None:
        return True
    res = await session.execute(
        select(InboxItem.id)
        .where(InboxItem.gmail_message_id == gmail_message_id)
        .limit(1)
    )
    return res.scalar_one_or_none() is not None


def _maybe_raw_payload(raw_message: dict[str, Any]) -> dict[str, Any] | None:
    """Return the payload if it serialises under MAX_RAW_PAYLOAD_BYTES, else None."""
    try:
        encoded = json.dumps(raw_message, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None
    if len(encoded.encode("utf-8")) > MAX_RAW_PAYLOAD_BYTES:
        return None
    return raw_message


# ---------------------------------------------------------------------------
# DB lookups for routing inputs + Contact auto-creation on attach.
# ---------------------------------------------------------------------------


async def _company_domain_match(
    session: AsyncSession, *, domain: str, workspace_id: UUID
) -> bool:
    """True iff a company in this workspace has this exact `domain`."""
    if not domain:
        return False
    from app.companies.models import Company

    res = await session.execute(
        select(Company.id)
        .where(Company.workspace_id == workspace_id, Company.domain == domain)
        .limit(1)
    )
    return res.scalar_one_or_none() is not None


async def _contact_email_match(
    session: AsyncSession, *, email: str, workspace_id: UUID
) -> bool:
    """True iff any Contact in this workspace has this email."""
    if not email:
        return False
    from app.contacts.models import Contact

    res = await session.execute(
        select(Contact.id)
        .where(
            Contact.workspace_id == workspace_id,
            Contact.email == email.lower(),
        )
        .limit(1)
    )
    return res.scalar_one_or_none() is not None


async def _find_company_lead(
    session: AsyncSession, *, domain: str, workspace_id: UUID
) -> tuple[UUID | None, UUID | None]:
    """Resolve a sender domain → (company_id, lead_id).

    `lead_id` is only set when the company has exactly one linked lead;
    ambiguous companies (multiple leads) return (company_id, None) so the
    caller can fall back to InboxItem and let a human triage.
    """
    if not domain:
        return None, None
    from app.companies.models import Company
    from app.leads.models import Lead

    res = await session.execute(
        select(Company.id)
        .where(Company.workspace_id == workspace_id, Company.domain == domain)
        .limit(1)
    )
    company_id = res.scalar_one_or_none()
    if company_id is None:
        return None, None

    res = await session.execute(
        select(Lead.id)
        .where(
            Lead.company_id == company_id,
            Lead.workspace_id == workspace_id,
            # Лид в корзине или архиве письмо не получает (BUG-42).
            Lead.deleted_at.is_(None),
            Lead.archived_at.is_(None),
        )
        .limit(2)
    )
    lead_rows = [r[0] for r in res.all()]
    return company_id, (lead_rows[0] if len(lead_rows) == 1 else None)


async def _ensure_contact_for_email(
    session: AsyncSession,
    *,
    email: str,
    lead_id: UUID,
    workspace_id: UUID,
    company_id: UUID | None,
) -> None:
    """Insert a nameless Contact for `email` on `lead_id` if none exists.

    Idempotent: skips when a Contact with this email already lives on
    the lead. `name=""` is intentional — the lead-card UI renders it as
    «Неизвестный контакт» with the «уточнить» badge so the manager
    knows to fill it in.
    """
    if not email:
        return
    from app.contacts.models import Contact

    normalized = email.lower()
    res = await session.execute(
        select(Contact.id)
        .where(Contact.lead_id == lead_id, Contact.email == normalized)
        .limit(1)
    )
    if res.scalar_one_or_none() is not None:
        return
    session.add(
        Contact(
            lead_id=lead_id,
            workspace_id=workspace_id,
            company_id=company_id,
            name="",
            email=normalized,
            source="gmail",
            verified_status="to_verify",
            confidence="low",
        )
    )


async def process_message(
    session: AsyncSession,
    *,
    raw_message: dict[str, Any],
    user_id: UUID | None,
    workspace_id: UUID,
    backfill: bool = False,
) -> bool:
    """Parse → dedup → route → store. Never raises.

    `backfill=True` — письмо из исторической загрузки ящика (до полугода
    назад). Оно прикрепляется к известному лиду для контекста, но живых
    последствий нет: ни уведомлений, ни автоматизаций «Письмо от клиента»
    (они шлют настоящие письма), ни пересчёта подсказки ИИ, ни новых лидов
    (BUG-42).

    Исходящее письмо (метка SENT) разбирается по внешним получателям из
    `To`, а не по `From`: отправитель здесь — сам менеджер.

    Flow:
      1. Parse Gmail dict into headers + body.
      2. `route_email` returns one of {ignore, attach_to_lead, inbox}.
      3. ignore → debug log, no DB writes.
         attach_to_lead → run `match_email` for the precise lead; fall
           back to the company's single linked lead if the matcher comes
           up empty. Write Activity, ensure a Contact row exists for the
           sender, fan out automations + lead-agent refresh.
         inbox → dispatch auto_create_lead_from_email task (no InboxItem
           row written, manager triage happens in /leads-pool).
    """
    bound_log = log.bind(
        workspace_id=str(workspace_id),
        user_id=str(user_id) if user_id else None,
        gmail_id=raw_message.get("id") if isinstance(raw_message, dict) else None,
    )
    try:
        gmail_message_id = (raw_message or {}).get("id")
        if not gmail_message_id or not isinstance(gmail_message_id, str):
            bound_log.warning("inbox.process_message.missing_id")
            return False

        if await _already_processed(session, gmail_message_id=gmail_message_id):
            return False

        s = get_settings()
        headers = headers_to_dict(raw_message)
        from_email = parse_email_address(headers.get("from", ""))
        to_emails = parse_email_list(headers.get("to", ""))
        subject = (headers.get("subject") or "")[:500]
        received_at = parse_rfc2822(headers.get("date", "")) or datetime.now(
            tz=timezone.utc
        )
        body_full = extract_body(raw_message)
        body = body_full[: s.gmail_max_body_chars] if body_full else ""
        direction = "outbound" if is_sent_message(raw_message) else "inbound"
        raw_payload = _maybe_raw_payload(raw_message)
        body_preview = body[:500] if body else None

        # ---- Routing decision -------------------------------------------------
        # BUG-42: у исходящего письма `From` — сам менеджер. Разбирали его
        # по этому адресу и заводили лид или контакт на менеджера. Теперь
        # «собеседник» — внешний получатель; у входящего это отправитель.
        if direction == "outbound":
            counterpart_emails = [e for e in to_emails if e]
        else:
            counterpart_emails = [from_email] if from_email else []
        counterpart = counterpart_emails[0] if counterpart_emails else ""
        has_known_company = False
        has_known_contact = False
        # Из нескольких получателей берём первого, кого CRM уже знает.
        for candidate in counterpart_emails[:10]:
            known_company = await _company_domain_match(
                session, domain=_domain_of(candidate), workspace_id=workspace_id
            )
            known_contact = await _contact_email_match(
                session, email=candidate, workspace_id=workspace_id
            )
            if known_company or known_contact:
                counterpart = candidate
                has_known_company = known_company
                has_known_contact = known_contact
                break
        sender_domain = _domain_of(counterpart)
        decision = route_email(
            from_email=counterpart,
            subject=subject,
            body_preview=body_preview,
            has_known_company=has_known_company,
            has_known_contact=has_known_contact,
            headers=headers,
        )

        if decision.route == "ignore":
            bound_log.debug(
                "inbox.process_message.ignored",
                domain=sender_domain,
                reason=decision.reason,
            )
            return True

        # ---- attach_to_lead --------------------------------------------------
        if decision.route == "attach_to_lead":
            match = await match_email(
                session,
                from_email=counterpart,
                # Адрес менеджера в сопоставлении не участвует.
                to_emails=(
                    [e for e in counterpart_emails if e != counterpart]
                    if direction == "outbound"
                    else to_emails
                ),
                workspace_id=workspace_id,
            )
            target_lead_id: UUID | None = (
                match.lead_id if match.auto_attach else None
            )
            target_company_id: UUID | None = None
            if target_lead_id is None:
                target_company_id, target_lead_id = await _find_company_lead(
                    session, domain=sender_domain, workspace_id=workspace_id
                )

            if target_lead_id is not None:
                activity = Activity(
                    lead_id=target_lead_id,
                    user_id=user_id,
                    type="email",
                    channel="gmail",
                    direction=direction,
                    subject=subject or None,
                    body=body or None,
                    gmail_message_id=gmail_message_id,
                    gmail_raw_json=raw_payload,
                    from_identifier=from_email or None,
                    to_identifier=(",".join(to_emails))[:300] if to_emails else None,
                    payload_json={
                        "route": decision.route,
                        "route_reason": decision.reason,
                        "match_type": match.match_type,
                        "match_confidence": match.confidence,
                        "received_at": received_at.isoformat(),
                    },
                )
                session.add(activity)

                # Auto-create a placeholder Contact when the matcher didn't
                # already identify one — fills the lead-card "ЛПР" list
                # with the sender's email so the manager can rename later.
                if match.match_type != "contact_email":
                    await _ensure_contact_for_email(
                        session,
                        email=counterpart,
                        lead_id=target_lead_id,
                        workspace_id=workspace_id,
                        company_id=target_company_id,
                    )

                # Sprint 2.5 G1: fan out to the Automation Builder. The
                # action handlers stage Activity rows (commits atomically
                # with the email attach below) AND queue any email
                # dispatches into a contextvar list — Sprint 2.6 G1
                # stability fix moved SMTP outside this transaction so a
                # slow / failing SMTP can't hold the DB connection.
                from app.automation_builder.dispatch import (
                    collect_pending_email_dispatches,
                    flush_pending_email_dispatches,
                    session_factory_like,
                )
                from app.automation_builder.services import safe_evaluate_trigger
                from app.leads.models import Lead

                lead_res = await session.execute(
                    select(Lead).where(Lead.id == target_lead_id)
                )
                matched_lead = lead_res.scalar_one_or_none()

                async with collect_pending_email_dispatches() as pending:
                    if matched_lead is not None and not backfill:
                        await safe_evaluate_trigger(
                            session,
                            workspace_id=workspace_id,
                            trigger="inbox_match",
                            lead=matched_lead,
                            payload={
                                "match_type": match.match_type,
                                "direction": direction,
                            },
                        )

                    # Bell for the lead's owner (not the mailbox owner) on a
                    # NEW inbound email. Re-syncs never reach here
                    # (_already_processed above); outbound mail is the
                    # manager's own action. Subject only — no body text.
                    if (
                        direction == "inbound"
                        and not backfill
                        and matched_lead is not None
                        and matched_lead.assigned_to is not None
                    ):
                        from app.notifications.services import safe_notify

                        await safe_notify(
                            session,
                            workspace_id=workspace_id,
                            user_id=matched_lead.assigned_to,
                            kind="email_inbound",
                            title=f"Письмо: {matched_lead.company_name}",
                            body=subject or "Без темы",
                            lead_id=target_lead_id,
                        )

                    await session.commit()
                    bound_log.info(
                        "inbox.process_message.attached_to_lead",
                        lead_id=str(target_lead_id),
                        match_type=match.match_type,
                        confidence=match.confidence,
                        route_reason=decision.reason,
                    )

                # Drain queued email dispatches AFTER commit. Opens a new
                # session internally; never raises (a dispatch failure
                # only updates the matching Activity to status='failed').
                await flush_pending_email_dispatches(
                    pending, session_factory=session_factory_like(session)
                )

                # Sprint 3.1 Phase E — kick the Lead AI Agent to recompute
                # its banner suggestion 15 min after a NEW inbound email
                # lands on the lead. The 15-min delay is the spec's
                # «менеджер может ответить сам» window — if the manager
                # already replied by the time the worker fires, the
                # refresh just produces a fresh suggestion that reflects
                # the updated activity timeline. Outbound messages don't
                # trigger — those are the manager's own actions.
                if direction == "inbound" and not backfill:
                    try:
                        from app.scheduled.jobs import lead_agent_refresh_suggestion

                        lead_agent_refresh_suggestion.apply_async(
                            args=[str(target_lead_id)],
                            countdown=900,
                        )
                    except Exception as exc:  # noqa: BLE001 — broker hiccup
                        bound_log.warning(
                            "inbox.process_message.lead_agent_refresh_enqueue_failed",
                            lead_id=str(target_lead_id),
                            error=str(exc)[:200],
                        )

                return True

            # Routing said "attach" but neither the matcher nor a unique
            # company link gave us a target lead (e.g. company has 2+
            # leads, ambiguous). Fall through to the inbox path so the
            # message reaches a human triage queue instead of vanishing.
            bound_log.warning(
                "inbox.process_message.attach_no_lead",
                domain=sender_domain,
                reason=decision.reason,
            )

        # ---- inbox (or attach-fallback) --------------------------------------
        # Sprint 3.7 G3: no InboxItem row is written. The Celery task
        # carries the payload directly and decides drop-vs-auto-create
        # from the AI verdict. Manager triage happens in /leads-pool
        # via the needs_review pill, not on a separate /inbox page.
        #
        # BUG-42: лид из письма заводим только по живому входящему. Исходящее
        # письмо менеджера — не заявка, а историческая загрузка не должна
        # разом наплодить сотни лидов из полугодовой переписки.
        if direction == "outbound" or backfill:
            bound_log.info(
                "inbox.process_message.auto_create_skipped",
                gmail_message_id=gmail_message_id,
                direction=direction,
                backfill=backfill,
                route_reason=decision.reason,
            )
            return True

        try:
            from app.scheduled.celery_app import celery_app

            celery_app.send_task(
                "app.scheduled.jobs.auto_create_lead_from_email",
                args=[
                    str(workspace_id),
                    # У общего ящика воркспейса владельца нет: строка "None"
                    # роняла UUID(...) в задаче (BUG-42).
                    str(user_id) if user_id is not None else None,
                    from_email or "",
                    subject or "",
                    body_preview or "",
                    gmail_message_id,
                    received_at.isoformat() if received_at else "",
                ],
            )
        except Exception as exc:
            bound_log.warning(
                "inbox.auto_create_dispatch_failed",
                gmail_message_id=gmail_message_id,
                error=str(exc)[:200],
            )

        bound_log.info(
            "inbox.process_message.dispatched_auto_create",
            gmail_message_id=gmail_message_id,
            route_reason=decision.reason,
        )
        return True

    except Exception as exc:
        bound_log.exception(
            "inbox.process_message.failed", error=str(exc)[:200]
        )
        try:
            await session.rollback()
        except Exception:
            pass
        return False


__all__ = ["process_message", "route_email", "RoutingDecision"]
