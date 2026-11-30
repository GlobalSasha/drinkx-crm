"""Global search SQL — fork on query length.

`len(q) < 3` → `_search_ilike`: exact `ILIKE '%q%'` only over name +
INN/email/phone. No `similarity()`, no `%` trigram operator. Avoids
the noise + perf cliff of trigram on 1–2 char queries.

`len(q) >= 3` → `_search_trgm`: full union with `similarity()` + the
`%` operator, ranked DESC.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def _search_ilike(
    db: AsyncSession, *, workspace_id: UUID, q: str, limit: int, owner_id: UUID | None = None
) -> list[dict[str, Any]]:
    """Short query (1-2 chars): exact ILIKE only, no fuzzy.

    Each UNION arm is parenthesised so its per-arm LIMIT is legal — an
    unparenthesised `SELECT … LIMIT n UNION ALL …` is a Postgres syntax error.
    owner_id narrows the result to one manager's book.
    """
    pattern = f"%{q}%"
    rows = (
        await db.execute(
            text(
                """
                (SELECT 'company' AS type, c.id::text AS id,
                  c.name AS title,
                  COALESCE('ИНН: ' || c.inn, c.city, '') AS subtitle,
                  NULL::uuid AS lead_id,
                  '/companies/' || c.id AS url,
                  NULL::float AS rank
                FROM companies c
                WHERE c.workspace_id = :wid AND c.is_archived = false
                  AND (c.name ILIKE :pat OR c.inn ILIKE :pat OR c.email ILIKE :pat OR c.phone ILIKE :pat)
                  AND (CAST(:owner AS uuid) IS NULL OR EXISTS (SELECT 1 FROM leads l3 WHERE l3.company_id = c.id AND (l3.assigned_to = CAST(:owner AS uuid) OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l3.id AND lp.user_id = CAST(:owner AS uuid)))))
                LIMIT :lim)

                UNION ALL

                (SELECT 'lead' AS type, l.id::text,
                  l.company_name AS title,
                  s.name AS subtitle,
                  l.id AS lead_id,
                  '/leads/' || l.id AS url,
                  NULL::float AS rank
                FROM leads l
                LEFT JOIN stages s ON s.id = l.stage_id
                WHERE l.workspace_id = :wid
                  AND (l.company_name ILIKE :pat OR l.email ILIKE :pat OR l.phone ILIKE :pat OR l.inn ILIKE :pat)
                  AND (CAST(:owner AS uuid) IS NULL OR (l.assigned_to = CAST(:owner AS uuid) OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l.id AND lp.user_id = CAST(:owner AS uuid))))
                LIMIT :lim)

                UNION ALL

                (SELECT 'contact' AS type, ct.id::text,
                  ct.name AS title,
                  COALESCE(ct.email, ct.phone, '') AS subtitle,
                  ct.lead_id,
                  CASE
                    WHEN ct.lead_id    IS NOT NULL THEN '/leads/' || ct.lead_id
                    WHEN ct.company_id IS NOT NULL THEN '/companies/' || ct.company_id
                    ELSE '/contacts/' || ct.id
                  END AS url,
                  NULL::float AS rank
                FROM contacts ct
                WHERE ct.workspace_id = :wid
                  AND (ct.name ILIKE :pat OR ct.email ILIKE :pat OR ct.phone ILIKE :pat)
                  AND (CAST(:owner AS uuid) IS NULL OR EXISTS (SELECT 1 FROM leads l2 WHERE l2.id = ct.lead_id AND (l2.assigned_to = CAST(:owner AS uuid) OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l2.id AND lp.user_id = CAST(:owner AS uuid)))))
                LIMIT :lim)

                UNION ALL

                (SELECT 'file' AS type, a.id::text,
                  COALESCE(a.payload_json->>'file_name', a.file_url) AS title,
                  l.company_name AS subtitle,
                  a.lead_id,
                  '/leads/' || a.lead_id || '?tab=tasks' AS url,
                  NULL::float AS rank
                FROM activities a
                JOIN leads l ON l.id = a.lead_id
                WHERE l.workspace_id = :wid AND a.type = 'file'
                  AND (a.payload_json->>'file_name' ILIKE :pat
                       OR a.payload_json->>'extracted_text' ILIKE :pat)
                  AND (CAST(:owner AS uuid) IS NULL OR (l.assigned_to = CAST(:owner AS uuid) OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l.id AND lp.user_id = CAST(:owner AS uuid))))
                LIMIT :lim)
                """
            ),
            {"wid": str(workspace_id), "pat": pattern, "lim": limit, "owner": str(owner_id) if owner_id else None},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def _search_trgm(
    db: AsyncSession, *, workspace_id: UUID, q: str, limit: int, owner_id: UUID | None = None
) -> list[dict[str, Any]]:
    """≥3 chars: trigram similarity ranked across companies + leads +
    contacts. The CTE pre-computes `q` and `q_like` so each UNION arm
    references them once. owner_id narrows the result to one manager's book."""
    rows = (
        await db.execute(
            text(
                """
                WITH query AS (
                  SELECT CAST(:wid AS uuid) AS workspace_id,
                         trim(:q) AS q,
                         '%' || trim(:q) || '%' AS q_like,
                         CAST(:owner AS uuid) AS owner_id
                )
                SELECT * FROM (

                  SELECT 'company' AS type, c.id::text AS id,
                    c.name AS title,
                    COALESCE('ИНН: ' || c.inn, c.city, '') AS subtitle,
                    NULL::uuid AS lead_id,
                    '/companies/' || c.id AS url,
                    GREATEST(
                      similarity(c.name, q.q),
                      similarity(COALESCE(c.inn, ''), q.q)
                    ) AS rank
                  FROM companies c, query q
                  WHERE c.workspace_id = q.workspace_id AND c.is_archived = false
                    AND (c.name % q.q OR c.inn ILIKE q.q_like OR c.website ILIKE q.q_like)
                    AND (q.owner_id IS NULL OR EXISTS (SELECT 1 FROM leads l3 WHERE l3.company_id = c.id AND (l3.assigned_to = q.owner_id OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l3.id AND lp.user_id = q.owner_id))))

                  UNION ALL

                  SELECT 'lead' AS type, l.id::text,
                    l.company_name AS title,
                    s.name AS subtitle,
                    l.id AS lead_id,
                    '/leads/' || l.id AS url,
                    similarity(l.company_name, q.q) AS rank
                  FROM leads l
                  LEFT JOIN stages s ON s.id = l.stage_id, query q
                  WHERE l.workspace_id = q.workspace_id
                    AND (l.company_name % q.q OR l.email ILIKE q.q_like OR l.phone ILIKE q.q_like)
                    AND (q.owner_id IS NULL OR (l.assigned_to = q.owner_id OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l.id AND lp.user_id = q.owner_id)))

                  UNION ALL

                  SELECT 'contact' AS type, ct.id::text,
                    ct.name AS title,
                    COALESCE(ct.email, ct.phone, '') AS subtitle,
                    ct.lead_id,
                    CASE
                      WHEN ct.lead_id    IS NOT NULL THEN '/leads/' || ct.lead_id
                      WHEN ct.company_id IS NOT NULL THEN '/companies/' || ct.company_id
                      ELSE '/contacts/' || ct.id
                    END AS url,
                    GREATEST(
                      similarity(ct.name, q.q),
                      similarity(COALESCE(ct.email, ''), q.q),
                      similarity(COALESCE(ct.phone, ''), q.q)
                    ) AS rank
                  FROM contacts ct, query q
                  WHERE ct.workspace_id = q.workspace_id
                    AND (ct.name % q.q OR ct.email ILIKE q.q_like OR ct.phone ILIKE q.q_like)
                    AND (q.owner_id IS NULL OR EXISTS (SELECT 1 FROM leads l2 WHERE l2.id = ct.lead_id AND (l2.assigned_to = q.owner_id OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l2.id AND lp.user_id = q.owner_id))))

                  UNION ALL

                  SELECT 'file' AS type, a.id::text,
                    COALESCE(a.payload_json->>'file_name', a.file_url) AS title,
                    l.company_name AS subtitle,
                    a.lead_id,
                    '/leads/' || a.lead_id || '?tab=tasks' AS url,
                    -- Filename drives the rank; a content-only match floors at
                    -- 0.1 so it still surfaces below sharper name hits. ILIKE
                    -- (not %) on extracted_text — it can be 100 KB, too big for
                    -- a trigram similarity scan.
                    GREATEST(similarity(COALESCE(a.payload_json->>'file_name', ''), q.q), 0.1) AS rank
                  FROM activities a
                  JOIN leads l ON l.id = a.lead_id, query q
                  WHERE l.workspace_id = q.workspace_id AND a.type = 'file'
                    AND (a.payload_json->>'file_name' ILIKE q.q_like
                         OR a.payload_json->>'extracted_text' ILIKE q.q_like)
                    AND (q.owner_id IS NULL OR (l.assigned_to = q.owner_id OR EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l.id AND lp.user_id = q.owner_id)))

                ) results
                ORDER BY rank DESC NULLS LAST
                LIMIT :lim
                """
            ),
            {"wid": str(workspace_id), "q": q, "lim": limit, "owner": str(owner_id) if owner_id else None},
        )
    ).mappings().all()
    return [dict(r) for r in rows]


_TAKEN_MIN_LEN = 3
_TAKEN_MIN_PHONE_DIGITS = 7


async def search_taken_leads(
    db: AsyncSession, *, workspace_id: UUID, q: str, owner_id: UUID, limit: int = 10
) -> list[dict[str, Any]]:
    """Leads NOT owned by `owner_id` that match `q` — the manager's duplicate
    check before creating a lead. Returns only what «already taken» needs:
    company name, whose it is, stage. No contacts, no card link: the manager
    still can't open someone else's lead (rule of 2026-09-14).

    Matches the lead's name / INN / email / phone and its contacts' email /
    phone; phones compare by digits only, so «+7 914 757-00-77» is found by
    «79147570077»."""
    q = (q or "").strip()
    if len(q) < _TAKEN_MIN_LEN:
        return []
    digits = "".join(ch for ch in q if ch.isdigit())
    if len(digits) == 11 and digits[0] in "78":
        digits = digits[1:]  # +7 / 8 — один и тот же российский номер
    rows = (
        await db.execute(
            text(
                """
                SELECT l.id::text AS id,
                  l.company_name AS title,
                  u.name AS owner_name,
                  s.name AS stage_name
                FROM leads l
                LEFT JOIN users u ON u.id = l.assigned_to
                LEFT JOIN stages s ON s.id = l.stage_id
                WHERE l.workspace_id = CAST(:wid AS uuid)
                  AND l.deleted_at IS NULL
                  AND l.assigned_to IS DISTINCT FROM CAST(:owner AS uuid)
                  AND NOT EXISTS (SELECT 1 FROM lead_participants lp WHERE lp.lead_id = l.id AND lp.user_id = CAST(:owner AS uuid))
                  AND (
                    l.company_name % :q OR l.company_name ILIKE :q_like
                    OR l.inn ILIKE :q_like OR l.email ILIKE :q_like
                    OR (CAST(:digits AS text) IS NOT NULL
                        AND regexp_replace(COALESCE(l.phone, ''), '[^0-9]', '', 'g') LIKE '%' || :digits || '%')
                    OR EXISTS (
                      SELECT 1 FROM contacts ct
                      WHERE ct.lead_id = l.id
                        AND (ct.email ILIKE :q_like
                             OR (CAST(:digits AS text) IS NOT NULL
                                 AND regexp_replace(COALESCE(ct.phone, ''), '[^0-9]', '', 'g') LIKE '%' || :digits || '%'))
                    )
                  )
                ORDER BY similarity(l.company_name, :q) DESC, l.created_at DESC
                LIMIT :lim
                """
            ),
            {
                "wid": str(workspace_id),
                "owner": str(owner_id),
                "q": q,
                "q_like": f"%{q}%",
                "digits": digits if len(digits) >= _TAKEN_MIN_PHONE_DIGITS else None,
                "lim": limit,
            },
        )
    ).mappings().all()
    return [dict(r) for r in rows]


async def search(
    db: AsyncSession, *, workspace_id: UUID, q: str, limit: int = 20, owner_id: UUID | None = None
) -> tuple[list[dict[str, Any]], str]:
    """Returns (rows, mode) — mode is 'ilike' | 'trgm' | 'empty'.
    owner_id narrows the result to one manager's book."""
    q = (q or "").strip()
    if not q:
        return [], "empty"
    if len(q) < 3:
        return await _search_ilike(
            db, workspace_id=workspace_id, q=q, limit=limit, owner_id=owner_id
        ), "ilike"
    return await _search_trgm(
        db, workspace_id=workspace_id, q=q, limit=limit, owner_id=owner_id
    ), "trgm"
