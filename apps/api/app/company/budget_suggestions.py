"""AI-подсказки по бюджету: сумма / количество / месяц из комментариев менеджеров.

ИИ работает на воркере (Mac mini); CRM проверяет всё, что он вернул. Подсказка
хранится как *pending* с дословной цитатой и ничего не пишет в лид, пока
руководитель не нажмёт «Принять» на /today (`decide`).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from pydantic import ValidationError

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.leads.deal_items import items_from_legacy, set_deal_items
from app.company.budget import tier_base
from app.insights.models import BudgetSuggestion
from app.insights.schemas import BudgetSuggestionChecked, BudgetSuggestionIn
from app.insights.services import scrub
from app.leads.models import Lead

COMMENT_DAYS = 180
COMMENTS_PER_LEAD = 15
COMMENT_CHARS = 1500
RECENT_PENDING_DAYS = 7
MAX_QUOTE = 400
MAX_AMOUNT = 100_000_000
MAX_QUANTITY = 10_000

_GAP = "(t.deal_amount IS NULL OR t.deal_amount <= 0 OR t.expected_close_month IS NULL)"
_HAS_USER_COMMENT = """EXISTS (
    SELECT 1 FROM activities a
    WHERE a.lead_id = t.id AND a.type = 'comment' AND a.user_id IS NOT NULL
      AND a.archived_at IS NULL
)"""
_COMMENT_TEXT = "COALESCE(NULLIF(a.body, ''), a.payload_json->>'text', '')"


def _collapse(s: str) -> str:
    return " ".join(s.lower().split())


async def _eligible(
    db: AsyncSession, workspace_id: uuid.UUID, *, skip_recent_pending: bool
) -> list:
    """Budget-tier deals missing an amount or a month that have a manager comment."""
    base, params = tier_base(workspace_id)
    skip = ""
    if skip_recent_pending:
        skip = """AND NOT EXISTS (
            SELECT 1 FROM budget_suggestions s
            WHERE s.lead_id = t.id AND s.status = 'pending' AND s.created_at >= :recent
        )"""
        params["recent"] = datetime.now(timezone.utc) - timedelta(days=RECENT_PENDING_DAYS)
    return (
        await db.execute(
            text(
                f"""
                SELECT t.id, t.company_name, t.stage_name, t.tier, t.deal_amount,
                       t.expected_close_month, l.deal_quantity, l.deal_equipment
                FROM ({base}) t
                JOIN leads l ON l.id = t.id
                WHERE t.tier IS NOT NULL AND {_GAP} AND {_HAS_USER_COMMENT} {skip}
                ORDER BY CASE t.tier WHEN 'contract' THEN 0 WHEN 'close' THEN 1 ELSE 2 END,
                         t.updated_at DESC
                """
            ),
            params,
        )
    ).all()


async def _comments(
    db: AsyncSession, workspace_id: uuid.UUID, lead_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[dict]]:
    """Manager comments per lead: newest first, last COMMENT_DAYS, at most
    COMMENTS_PER_LEAD, text cut to COMMENT_CHARS. `raw` is the text as typed."""
    if not lead_ids:
        return {}
    since = datetime.now(timezone.utc) - timedelta(days=COMMENT_DAYS)
    rows = (
        await db.execute(
            text(
                f"""
                SELECT a.lead_id, a.created_at, u.name AS author, {_COMMENT_TEXT} AS body
                FROM activities a
                -- Пространство — по лиду: у комментариев в боевой базе
                -- activities.workspace_id пустой.
                JOIN leads l ON l.id = a.lead_id AND l.workspace_id = :ws
                LEFT JOIN users u ON u.id = a.user_id
                WHERE a.lead_id = ANY(:ids)
                  AND a.type = 'comment' AND a.user_id IS NOT NULL AND a.archived_at IS NULL
                  AND a.created_at >= :since
                ORDER BY a.created_at DESC
                """
            ),
            {"ws": workspace_id, "ids": lead_ids, "since": since},
        )
    ).all()
    out: dict[uuid.UUID, list[dict]] = {}
    for r in rows:
        body = (r.body or "").strip()[:COMMENT_CHARS]
        bucket = out.setdefault(r.lead_id, [])
        if not body or len(bucket) >= COMMENTS_PER_LEAD:
            continue
        bucket.append({"at": r.created_at, "author": r.author, "raw": body})
    return out


async def budget_source(db: AsyncSession, *, workspace_id: uuid.UUID) -> dict:
    leads = await _eligible(db, workspace_id, skip_recent_pending=True)
    comments = await _comments(db, workspace_id, [r.id for r in leads])
    return {
        "leads": [
            {
                "lead_id": r.id,
                "company_name": r.company_name,
                "stage_name": r.stage_name,
                "tier": r.tier,
                "deal_amount": float(r.deal_amount) if r.deal_amount is not None else None,
                "expected_close_month": r.expected_close_month,
                "deal_quantity": r.deal_quantity,
                "deal_equipment": r.deal_equipment,
                "comments": [
                    {"at": c["at"], "author": c["author"], "text": scrub(c["raw"])}
                    for c in comments.get(r.id, [])
                ],
            }
            for r in leads
            if comments.get(r.id)
        ]
    }


async def store_suggestions(
    db: AsyncSession, *, workspace_id: uuid.UUID, items: list[BudgetSuggestionIn]
) -> dict:
    """Keep the items that pass the checks as pending; replace older pending
    ones of the same lead. One stored suggestion per lead per call."""
    leads = {r.id: r for r in await _eligible(db, workspace_id, skip_recent_pending=False)}
    comments = await _comments(db, workspace_id, list(leads))
    this_month = date.today().replace(day=1)
    stored = dropped = 0
    seen: set[uuid.UUID] = set()
    for raw in items:
        # ИИ иногда отдаёт поле не того вида («2027-03» вместо даты). Такая
        # строка отбрасывается одна, остальная пачка сохраняется.
        try:
            item = BudgetSuggestionChecked.model_validate(raw.model_dump())
        except ValidationError:
            dropped += 1
            continue
        lead = leads.get(item.lead_id)
        quote = " ".join((item.quote or "").split())
        if lead is None or item.lead_id in seen or not quote or len(quote) > MAX_QUOTE:
            dropped += 1
            continue
        q = _collapse(quote)
        # the worker saw scrubbed text, so a quote may match either form;
        # comments are newest first, so this is the latest one that says it
        source = next(
            (
                c
                for c in comments.get(item.lead_id, [])
                if q in _collapse(c["raw"]) or q in _collapse(scrub(c["raw"]))
            ),
            None,
        )
        if source is None:
            dropped += 1
            continue

        amount = None
        if (
            item.amount is not None
            and not (lead.deal_amount is not None and lead.deal_amount > 0)
            and 0 < item.amount <= MAX_AMOUNT
        ):
            amount = Decimal(str(round(item.amount, 2)))
        close_month = None
        if item.close_month is not None and lead.expected_close_month is None:
            m = item.close_month.replace(day=1)
            if m >= this_month:
                close_month = m
        # Количество — только если в карточке его ещё нет (как и сумма, и
        # месяц): иначе подсказка спорит с карточкой, а «Принять» всё равно
        # ничего не запишет.
        quantity = (
            item.quantity
            if item.quantity is not None
            and 1 <= item.quantity <= MAX_QUANTITY
            and not lead.deal_quantity
            else None
        )
        if amount is None and close_month is None and quantity is None:
            dropped += 1
            continue

        await db.execute(
            delete(BudgetSuggestion).where(
                BudgetSuggestion.workspace_id == workspace_id,
                BudgetSuggestion.lead_id == item.lead_id,
                BudgetSuggestion.status == "pending",
            )
        )
        db.add(
            BudgetSuggestion(
                workspace_id=workspace_id,
                lead_id=item.lead_id,
                amount=amount,
                quantity=quantity,
                close_month=close_month,
                quote=quote,
                quote_at=source["at"],
            )
        )
        seen.add(item.lead_id)
        stored += 1
    await db.flush()
    return {"stored": stored, "dropped": dropped}


async def decide(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    suggestion_id: uuid.UUID,
    user_id: uuid.UUID,
    accept: bool,
) -> uuid.UUID | None:
    """Accept (fill only the lead's empty fields) or dismiss a pending
    suggestion. Returns the lead id, or None when there is nothing to decide
    (not in this workspace, not pending, lead gone, merged or rejected). Caller commits."""
    sug = (
        await db.execute(
            select(BudgetSuggestion)
            .where(
                BudgetSuggestion.id == suggestion_id,
                BudgetSuggestion.workspace_id == workspace_id,
                BudgetSuggestion.status == "pending",
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if sug is None:
        return None
    if accept:
        lead = (
            await db.execute(
                select(Lead)
                .where(
                    Lead.id == sug.lead_id,
                    Lead.workspace_id == workspace_id,
                    Lead.deleted_at.is_(None),
                    Lead.archived_at.is_(None),
                    Lead.assignment_status != "deleted",
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if lead is None:
            return None
        if sug.amount and (lead.deal_amount is None or lead.deal_amount <= 0):
            lead.deal_amount = sug.amount
        # Прошедший месяц карточка /today уже не показывает — и в лид он не
        # пишется, даже если подсказку приняли вместе с суммой.
        if (
            sug.close_month
            and lead.expected_close_month is None
            and sug.close_month >= date.today().replace(day=1)
        ):
            lead.expected_close_month = sug.close_month
        if sug.quantity and not lead.deal_quantity and len(lead.deal_items or []) <= 1:
            # Количество из подсказки ложится в единственную позицию
            # (или создаёт её), сводка пересчитывается.
            first = (lead.deal_items or [{}])[0]
            set_deal_items(
                lead,
                items_from_legacy(first.get("equipment"), sug.quantity, first.get("amount")),
            )
    sug.status = "accepted" if accept else "dismissed"
    sug.decided_at = datetime.now(timezone.utc)
    sug.decided_by = user_id
    await db.flush()
    return sug.lead_id
