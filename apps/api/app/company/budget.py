"""«Потенциальный бюджет» для /today руководителя. Workspace-scoped, read-only.

Берутся открытые лиды (не удалены, не в архиве, этап не won/lost) в любом
статусе назначения. Лид попадает в уровень по названию этапа (без учёта
регистра); правила проверяются по порядку, первое совпадение побеждает.
Остальные этапы игнорируются. «Есть сумма» = deal_amount > 0. Суммы
считаются только по сделкам с суммой, без взвешивания по вероятности.

ЕДИНОЕ МЕСТО правил уровней — TIERS ниже.
"""
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# (key, label, regex по stages.name) — порядок важен.
TIERS: list[tuple[str, str, str]] = [
    ("contract", "Договор и оплата", "договор|сч[её]т|оплат"),
    ("close", "Близко к решению", "согласован|пилот|коммерческ|принима"),
    ("thinking", "Думают", "думают"),
]

GAPS_LIMIT = 8

_TIER_CASE = "CASE " + " ".join(
    f"WHEN s.name ~* :re_{key} THEN '{key}'" for key, _, _ in TIERS
) + " END"

_BASE = f"""
    SELECT l.id, l.company_name, l.deal_amount, l.expected_close_month,
           l.assigned_to, l.updated_at, s.name AS stage_name,
           {_TIER_CASE} AS tier
    FROM leads l
    JOIN stages s ON s.id = l.stage_id
    WHERE l.workspace_id = :ws
      AND l.deleted_at IS NULL AND l.archived_at IS NULL
      AND s.is_won = false AND s.is_lost = false
"""


def _params(workspace_id: uuid.UUID) -> dict:
    p: dict = {"ws": workspace_id}
    for key, _, rx in TIERS:
        p[f"re_{key}"] = rx
    return p


def tier_base(workspace_id: uuid.UUID) -> tuple[str, dict]:
    """Open deals of the workspace with a computed `tier` column (NULL = not a
    budget stage), plus the bind params it needs. For other budget queries."""
    return _BASE, _params(workspace_id)


SUGGESTIONS_LIMIT = 10


async def _pending_suggestions(db: AsyncSession, params: dict) -> tuple[list[dict], int]:
    """Pending AI suggestions of leads that are still in a budget tier.

    Поле, которое в карточке уже заполнено (или месяц, который прошёл), из
    подсказки убирается: подсказка, где ничего не осталось, не показывается.
    Так подсказка не спорит с карточкой, даже если её заполнили после ночи."""
    fields = f"""
        SELECT s.id, s.lead_id, s.created_at, s.quote, s.quote_at,
               t.company_name, t.stage_name, t.tier,
               CASE WHEN t.deal_amount > 0 THEN NULL ELSE s.amount END AS amount,
               CASE WHEN COALESCE(l.deal_quantity, 0) > 0 THEN NULL ELSE s.quantity END AS quantity,
               CASE WHEN t.expected_close_month IS NOT NULL
                      OR s.close_month < date_trunc('month', now())::date
                    THEN NULL ELSE s.close_month END AS close_month
        FROM budget_suggestions s
        JOIN ({_BASE}) t ON t.id = s.lead_id
        JOIN leads l ON l.id = s.lead_id
        WHERE s.workspace_id = :ws AND s.status = 'pending' AND t.tier IS NOT NULL"""
    live = f"""({fields}) v
        WHERE v.amount IS NOT NULL OR v.quantity IS NOT NULL OR v.close_month IS NOT NULL"""
    total = (await db.execute(text(f"SELECT count(*) FROM {live}"), params)).scalar_one()
    rows = (
        await db.execute(
            text(f"SELECT * FROM {live} ORDER BY v.created_at DESC LIMIT {SUGGESTIONS_LIMIT}"),
            params,
        )
    ).mappings().all()
    return (
        [
            {
                "id": r["id"],
                "lead_id": r["lead_id"],
                "company_name": r["company_name"],
                "stage_name": r["stage_name"],
                "amount": float(r["amount"]) if r["amount"] is not None else None,
                "quantity": r["quantity"],
                "close_month": r["close_month"],
                "quote": r["quote"],
                "quote_at": r["quote_at"],
            }
            for r in rows
        ],
        int(total),
    )


async def company_budget(db: AsyncSession, *, workspace_id: uuid.UUID) -> dict:
    params = _params(workspace_id)

    tier_rows = (
        await db.execute(
            text(
                f"""
                SELECT tier,
                       count(*) AS deals,
                       count(*) FILTER (WHERE deal_amount > 0) AS with_amount,
                       COALESCE(sum(deal_amount) FILTER (WHERE deal_amount > 0), 0) AS amount
                FROM ({_BASE}) t
                WHERE tier IS NOT NULL
                GROUP BY tier
                """
            ),
            params,
        )
    ).mappings().all()
    by_tier = {r["tier"]: r for r in tier_rows}
    tiers = []
    for key, label, _ in TIERS:
        r = by_tier.get(key)
        tiers.append(
            {
                "key": key,
                "label": label,
                "deals": int(r["deals"]) if r else 0,
                "with_amount": int(r["with_amount"]) if r else 0,
                "amount": float(r["amount"]) if r else 0.0,
            }
        )

    month_rows = (
        await db.execute(
            text(
                f"""
                SELECT expected_close_month AS month, tier,
                       sum(deal_amount) AS amount
                FROM ({_BASE}) t
                WHERE tier IS NOT NULL AND deal_amount > 0
                GROUP BY expected_close_month, tier
                """
            ),
            params,
        )
    ).mappings().all()
    buckets: dict = {}
    for r in month_rows:
        b = buckets.setdefault(
            r["month"], {"month": r["month"], "contract": 0.0, "close": 0.0, "thinking": 0.0}
        )
        b[r["tier"]] = float(r["amount"])
    months = [
        b
        for b in buckets.values()
        if b["contract"] or b["close"] or b["thinking"]
    ]
    months.sort(key=lambda b: (b["month"] is None, b["month"]))

    gap_where = """tier IS NOT NULL AND (
        deal_amount IS NULL OR deal_amount <= 0 OR expected_close_month IS NULL
    )"""
    gaps_total = (
        await db.execute(
            text(f"SELECT count(*) FROM ({_BASE}) t WHERE {gap_where}"), params
        )
    ).scalar_one()
    gap_rows = (
        await db.execute(
            text(
                f"""
                SELECT t.id, t.company_name, t.stage_name, t.tier,
                       u.name AS manager_name,
                       (t.deal_amount IS NOT NULL AND t.deal_amount > 0) AS has_amount,
                       (t.expected_close_month IS NOT NULL) AS has_month
                FROM ({_BASE}) t
                LEFT JOIN users u ON u.id = t.assigned_to
                WHERE {gap_where}
                ORDER BY CASE t.tier WHEN 'contract' THEN 0 WHEN 'close' THEN 1 ELSE 2 END,
                         t.updated_at DESC
                LIMIT {GAPS_LIMIT}
                """
            ),
            params,
        )
    ).mappings().all()
    gaps = [
        {
            "lead_id": r["id"],
            "company_name": r["company_name"],
            "stage_name": r["stage_name"],
            "tier": r["tier"],
            "manager_name": r["manager_name"],
            "has_amount": bool(r["has_amount"]),
            "has_month": bool(r["has_month"]),
        }
        for r in gap_rows
    ]

    suggestions, suggestions_total = await _pending_suggestions(db, params)

    return {
        "total_amount": sum(t["amount"] for t in tiers),
        "tiers": tiers,
        "months": months,
        "gaps": gaps,
        "gaps_total": int(gaps_total),
        "suggestions": suggestions,
        "suggestions_total": suggestions_total,
    }
