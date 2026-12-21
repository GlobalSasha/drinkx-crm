"""Public unauthed endpoints for the WebForms domain — Sprint 2.2 G2.

Lives on a distinct prefix `/api/public/forms/` so:
  - the slug-based routing here doesn't collide with the admin
    `/api/forms/{form_id: UUID}` paths
  - the path-aware CORS middleware (see app/main.py) can grant
    wildcard origins ONLY for `/api/public/*` without loosening
    the rest of the API

No auth dependency. Rate-limited per (slug, IP) via Redis.
"""
from __future__ import annotations

import hmac
import html as _html
import re as _re
from typing import Annotated, Any
from urllib.parse import urlparse

import structlog
from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.forms import repositories as repo
from app.forms.embed import EMBED_MARKER_KEY, generate_embed_js
from app.forms.lead_factory import create_lead_from_submission
from app.forms.models import FormSubmission
from app.forms.rate_limit import check_rate_limit
# Module-level import: the binary-mode Redis client (no decode_responses)
# is also used by the export blob storage. Importing at module load time
# rather than lazily in the handler keeps the public_routers
# `app.import_export.redis_bytes.get_bytes_redis` patch target valid in
# tests (string-based patch needs the dotted path resolvable on import).
from app.import_export.redis_bytes import get_bytes_redis

log = structlog.get_logger()

public_router = APIRouter(prefix="/api/public/forms", tags=["forms_public"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_UTM_KEYS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_content",
    "utm_term",
}


def _client_ip(request: Request) -> str:
    """Адрес клиента так, как его видит доверенный прокси.

    Заголовки, пришедшие снаружи, подделываются кем угодно, поэтому
    левый элемент X-Forwarded-For брать нельзя: злоумышленник просто
    подставит туда чужой адрес и обойдёт лимит. Доверяем только тому,
    что дописал наш nginx:

    1. ``X-Real-IP`` — nginx ставит его равным ``$remote_addr``,
       перезаписывая присланное клиентом значение;
    2. правый элемент ``X-Forwarded-For`` — ``$proxy_add_x_forwarded_for``
       дописывает реальный адрес справа (доверенный прокси один);
    3. прямое соединение — когда прокси нет (локальная разработка).
    """
    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip:
        return real_ip
    xff = request.headers.get("x-forwarded-for") or ""
    if xff.strip():
        return xff.split(",")[-1].strip()
    if request.client and request.client.host:
        return request.client.host
    return ""


def _source_domain(request: Request) -> str | None:
    """Strip protocol + path + leading www. from the Referer header."""
    referer = request.headers.get("referer") or request.headers.get("referrer")
    if not referer:
        return None
    try:
        netloc = urlparse(referer).netloc.lower()
    except Exception:  # noqa: BLE001
        return None
    if not netloc:
        return None
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc[:300]


def _extract_utm(payload: dict[str, Any]) -> dict[str, str]:
    """Pull UTM values from the submitted body. The embed.js helper
    populates these from `window.location.search`, but a manager
    hand-wiring the form may set them as hidden fields too."""
    out: dict[str, str] = {}
    for k in _UTM_KEYS:
        v = payload.get(k)
        if v:
            out[k] = str(v)[:200]
    return out


def _ingest_key_ok(*, form_token: str | None, provided: str | None) -> bool:
    """Open form (no token) accepts any caller. Protected form requires
    a constant-time exact match on X-Form-Key."""
    if not form_token:
        return True
    if not provided:
        return False
    return hmac.compare_digest(provided, form_token)


def _missing_required_labels(form, payload: dict[str, Any]) -> list[str]:
    """Подписи обязательных полей формы (`required: true` в fields_json),
    которые пришли пустыми."""
    missing: list[str] = []
    for field in form.fields_json or []:
        if not isinstance(field, dict) or field.get("required") is not True:
            continue
        key = field.get("key")
        if not key:
            continue
        if not str(payload.get(key) or "").strip():
            missing.append(str(field.get("label") or key))
    return missing


def _collect_email_recipients(
    *, owner_email: str | None, notify_email: str | None
) -> list[str]:
    """Dedup-preserving-order list of internal notification recipients."""
    out: list[str] = []
    for addr in (owner_email, notify_email):
        a = (addr or "").strip()
        if a and a not in out:
            out.append(a)
    return out


async def _notify_workspace_admins(
    session: AsyncSession,
    *,
    workspace_id,
    form_name: str,
    company_name: str,
    lead_id,
) -> None:
    """Fire-and-forget admin notifications. Wrapped here so a
    notification storm or DB hiccup never bubbles up to the public
    submit response."""
    from sqlalchemy import select

    from app.auth.models import User
    from app.notifications.services import safe_notify

    try:
        res = await session.execute(
            select(User.id)
            .where(User.workspace_id == workspace_id)
            .where(User.role == "admin")
        )
        recipients: list = [admin_id for (admin_id,) in res.all()]
        # Owner of a routed lead also gets an in-app notification. An admin
        # who owns the lead gets one notification, not two.
        if lead_id is not None:
            from app.leads.models import Lead as _Lead
            res2 = await session.execute(
                select(_Lead.assigned_to).where(_Lead.id == lead_id)
            )
            owner_id = res2.scalar_one_or_none()
            if owner_id and owner_id not in recipients:
                recipients.append(owner_id)
        for user_id in recipients:
            await safe_notify(
                session,
                workspace_id=workspace_id,
                user_id=user_id,
                kind="lead_inbound",
                title="Новая заявка с сайта",
                body=f'"{form_name}" — {company_name}',
                lead_id=lead_id,
            )
    except Exception as exc:  # noqa: BLE001 — public flow must not 5xx
        log.warning(
            "forms.admin_notify_failed",
            form_name=form_name,
            error=str(exc)[:200],
        )


_URL_RE = _re.compile(r"(https?://[^\s<]+)")


def _text_to_html(text: str) -> str:
    """Render manager-entered plain text as a safe HTML email body:
    HTML-escape, turn bare http(s) URLs into clickable links, and
    convert newlines to <br>. Keeps the auto-reply editor a plain
    textarea — no HTML knowledge required from the manager."""
    escaped = _html.escape(text or "")
    linked = _URL_RE.sub(r'<a href="\1">\1</a>', escaped)
    return linked.replace("\n", "<br>")


async def _send_autoreply(*, lead, form) -> None:
    """Per-form auto-reply (КП / welcome letter) to the LEAD's own email.
    Best-effort — never raises into the public submit response. Fires
    only when the form has it enabled AND the lead left an email."""
    if not getattr(form, "autoreply_enabled", False):
        return
    to = (getattr(lead, "email", None) or "").strip()
    if not to:
        return
    subject = (form.autoreply_subject or "").strip() or f"DrinkX — {form.name}"
    try:
        from app.notifications.email_sender import send_email

        await send_email(
            to=to, subject=subject, html=_text_to_html(form.autoreply_body or "")
        )
    except Exception as exc:  # noqa: BLE001 — public flow must not 5xx
        log.warning("forms.autoreply_failed", error=str(exc)[:200])


async def _send_lead_email_notification(
    session: AsyncSession,
    *,
    lead,
    form,
) -> None:
    """CRM-sent internal email: owner + form.notify_email. Best-effort —
    a relay hiccup must never 5xx the public submit."""
    from sqlalchemy import select

    from app.auth.models import User
    from app.notifications.email_sender import send_email

    try:
        owner_email: str | None = None
        if lead.assigned_to:
            res = await session.execute(
                select(User.email).where(User.id == lead.assigned_to, User.deactivated_at.is_(None))
            )
            owner_email = res.scalar_one_or_none()

        recipients = _collect_email_recipients(
            owner_email=owner_email, notify_email=form.notify_email
        )
        if not recipients:
            return

        settings = get_settings()
        web_base = settings.frontend_base_url.rstrip("/")
        channel = form.source_label or form.name
        link = f"{web_base}/leads/{lead.id}"
        # Название компании приходит из публичной формы без входа — это
        # чужой текст. В тело письма он идёт экранированным, в тему — без
        # переводов строк (иначе им дописывают свои заголовки письма).
        safe_channel = _html.escape(channel or "")
        safe_company = _html.escape(lead.company_name or "")
        safe_link = _html.escape(link, quote=True)
        html = (
            f"<p>Новая заявка с сайта: <b>{safe_channel}</b></p>"
            f"<p>Компания: {safe_company}</p>"
            f'<p><a href="{safe_link}">Открыть карточку лида</a></p>'
        )
        subject_company = " ".join((lead.company_name or "").split())
        for to in recipients:
            await send_email(
                to=to,
                subject=f"Новая заявка с сайта: {subject_company}",
                html=html,
            )
    except Exception as exc:  # noqa: BLE001 — public flow must not 5xx
        log.warning("forms.email_notify_failed", error=str(exc)[:200])


# ---------------------------------------------------------------------------
# POST /submit
# ---------------------------------------------------------------------------

@public_router.post("/{slug}/submit")
async def submit_form(
    slug: str,
    request: Request,
    payload: Annotated[dict[str, Any], Body(...)],
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
) -> dict[str, Any]:
    settings = get_settings()
    ip = _client_ip(request)

    redis_client = get_bytes_redis()
    allowed = await check_rate_limit(
        redis_client,
        ip=ip,
        slug=slug,
        limit=settings.form_rate_limit_per_minute,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Слишком много заявок с этого IP. Попробуйте через минуту.",
        )

    form = await repo.get_by_slug(db, slug=slug)
    if form is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Форма не найдена",
        )
    if not form.is_active:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Форма больше не принимает заявки",
        )

    if not _ingest_key_ok(
        form_token=form.ingest_token,
        provided=request.headers.get("x-form-key"),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный или отсутствующий ключ формы",
        )

    # BUG-44: обязательные поля проверяем только у заявки из нашей
    # встроенной формы (метку ставит embed.js). Заявки с сервера сайта
    # приходят в свободном виде, их ключи не обязаны совпадать с полями
    # формы — такие принимаем как раньше. Метку в базу не пишем.
    payload = dict(payload)
    from_embed = payload.pop(EMBED_MARKER_KEY, None) is not None
    if from_embed:
        missing = _missing_required_labels(form, payload)
        if missing:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Заполните обязательные поля: " + ", ".join(missing),
            )

    src_domain = _source_domain(request)
    utm = _extract_utm(payload)

    # Sprint 2.6 G1 stability fix #1: any `send_template` automations
    # fan out from `create_lead_from_submission` queue email dispatch
    # via this contextvar — actual SMTP runs AFTER commit so a slow /
    # failing relay can't hold the public-form transaction.
    from app.automation_builder.dispatch import (
        collect_pending_email_dispatches,
        flush_pending_email_dispatches,
    )

    async with collect_pending_email_dispatches() as pending_emails:
        # Lead creation
        try:
            lead = await create_lead_from_submission(
                db,
                form=form,
                payload=payload,
                source_domain=src_domain,
                utm=utm or None,
            )
        except Exception as exc:  # noqa: BLE001 — surface as 500 with safe detail
            log.exception("forms.lead_creation_failed", slug=slug)
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Не удалось создать лид. Попробуйте позже.",
            ) from exc

        # Submission record + counter increment
        submission = FormSubmission(
            web_form_id=form.id,
            lead_id=lead.id,
            raw_payload=payload,
            utm_json=utm or None,
            source_domain=src_domain,
            ip=ip[:45] if ip else None,
        )
        db.add(submission)
        await repo.increment_submissions_count(db, form=form)

        await db.commit()
        await db.refresh(form)
        await db.refresh(lead)

    # Drain post-commit. Out of the contextvar scope so any nested
    # _send_template_action call inside `_notify_workspace_admins` (in
    # theory not happening, but defensive) doesn't accidentally pick
    # up THIS list as a parent.
    await flush_pending_email_dispatches(pending_emails)

    # Notify admins — best-effort, runs in a fresh sub-routine so a
    # commit failure here doesn't undo the lead/submission writes.
    await _notify_workspace_admins(
        db,
        workspace_id=form.workspace_id,
        form_name=form.name,
        company_name=lead.company_name,
        lead_id=lead.id,
    )
    await _send_lead_email_notification(db, lead=lead, form=form)
    # Per-form auto-reply to the lead (КП / welcome letter). Best-effort,
    # post-commit — independent of the internal notification above.
    await _send_autoreply(lead=lead, form=form)
    try:
        await db.commit()
    except Exception:  # noqa: BLE001
        pass

    return {"ok": True, "redirect": form.redirect_url}


# ---------------------------------------------------------------------------
# GET /embed.js
# ---------------------------------------------------------------------------

@public_router.get("/{slug}/embed.js")
async def get_embed_js(
    slug: str,
    db: Annotated[AsyncSession, Depends(get_db)] = ...,
) -> Response:
    form = await repo.get_by_slug(db, slug=slug)
    if form is None:
        # Return a JS-shaped 404 so a forgotten slug doesn't crash a
        # landing page's <script> error handler with HTML.
        return Response(
            content="// drinkx-form: form not found\n",
            media_type="application/javascript; charset=utf-8",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not form.is_active:
        return Response(
            content="// drinkx-form: this form is no longer accepting submissions\n",
            media_type="application/javascript; charset=utf-8",
            status_code=status.HTTP_410_GONE,
        )

    settings = get_settings()
    body = generate_embed_js(form, api_base_url=settings.api_base_url)
    return Response(
        content=body,
        media_type="application/javascript; charset=utf-8",
        headers={
            # 5-min cache — busts via the auto-generated slug suffix when
            # the form definition is rewritten; manager doesn't have to
            # remember to bump a version param.
            "Cache-Control": "public, max-age=300",
        },
    )


__all__ = ["public_router"]
