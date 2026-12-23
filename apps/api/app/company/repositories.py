"""Raw-SQL aggregates for the company overview. Workspace-scoped, read-only.

«Qualified» = a lead that has left the intake stage (stage.position > 0) — the
intake stage is always position 0 (get_default_first_stage). «Stuck» = an open
assigned lead on a non-terminal stage with no touch for 7+ days, where a touch
is what `_LAST_TOUCH` lists. A lead with an unfinished project is never stuck
or without a next step: the work goes on in the project. Leads on the intake
stage («Не отвечает» in production) or on «Первый контакт» are not «stuck deals» yet: they are counted apart (`first_stage_idle_count`).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.forms.models import FormSubmission
from app.leads.models import Lead
from app.pipelines.entry import NOT_A_DEAL_YET_SQL
from app.projects.rules import HAS_OPEN_PROJECT_SQL

STUCK_DAYS = 7

# What counts as a person working on a lead: a comment, task, stage move, file,
# email or Telegram message by a user, any phone call (telephony writes calls
# without a user), or an outbound email/message. Automation rows, system rows
# and an unanswered client message have no user and don't count.
_PERSON_TOUCH = """(
    (a.user_id IS NOT NULL
     AND a.type IN ('comment', 'task', 'stage_change', 'file', 'email', 'tg', 'phone'))
    OR a.type = 'phone'
    OR (a.type IN ('email', 'tg') AND a.direction = 'outbound')
)"""

# When a person last touched the lead. Nothing writes leads.last_activity_at in
# production, so the time comes from the activity feed. The clock also restarts
# when the lead is handed to a manager, and closing a task counts even if an
# automation created it. Once a project is over, the clock starts from its end.
# GREATEST skips NULLs.
_LAST_TOUCH = f"""GREATEST(
    l.created_at, l.assigned_at, l.transferred_at, l.last_activity_at,
    (
      SELECT max(GREATEST(
               CASE WHEN {_PERSON_TOUCH} THEN a.created_at END,
               a.task_completed_at
             ))
      FROM activities a
      WHERE a.lead_id = l.id AND a.archived_at IS NULL
    ),
    (SELECT max(pj.finished_at) FROM projects pj WHERE pj.lead_id = l.id)
)"""


# The lead is not a deal yet: «Не отвечает» or the first stage after it
# (see app/pipelines/entry.py).
_ON_FIRST_STAGE = NOT_A_DEAL_YET_SQL


async def pulse_counts(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    today_start: datetime,
    yesterday_start: datetime,
    week_start: datetime,
    prior_week_start: datetime,
) -> dict:
    """today / yesterday / trailing-7d, plus the 7 days before that (week_prior)
    for the week-over-week delta."""
    sql = text("""
        SELECT
          count(*) FILTER (WHERE created_at >= :today_start)                               AS today,
          count(*) FILTER (WHERE created_at >= :yest_start AND created_at < :today_start)   AS yesterday,
          count(*) FILTER (WHERE created_at >= :week_start)                                 AS week,
          count(*) FILTER (WHERE created_at >= :prior_week_start AND created_at < :week_start) AS week_prior
        FROM leads
        WHERE workspace_id = :wid AND deleted_at IS NULL AND archived_at IS NULL
          AND assignment_status <> 'deleted'
    """)
    r = (await db.execute(sql, {
        "wid": workspace_id, "today_start": today_start,
        "yest_start": yesterday_start, "week_start": week_start,
        "prior_week_start": prior_week_start,
    })).one()
    return {"today": int(r.today), "yesterday": int(r.yesterday), "week": int(r.week), "week_prior": int(r.week_prior)}


async def _idle_count(db: AsyncSession, *, workspace_id: uuid.UUID, first_stage: bool) -> int:
    stage_filter = _ON_FIRST_STAGE if first_stage else f"NOT {_ON_FIRST_STAGE}"
    sql = text(f"""
        SELECT count(*)
        FROM leads l JOIN stages s ON s.id = l.stage_id
        WHERE l.workspace_id = :wid
          AND l.assignment_status = 'assigned'
          AND l.deleted_at IS NULL AND l.archived_at IS NULL
          AND s.is_won = false AND s.is_lost = false
          AND {stage_filter}
          AND NOT {HAS_OPEN_PROJECT_SQL}
          AND {_LAST_TOUCH} < now() - interval '{STUCK_DAYS} days'
    """)
    return int((await db.execute(sql, {"wid": workspace_id})).scalar_one())


async def stuck_count(db: AsyncSession, *, workspace_id: uuid.UUID) -> int:
    """Deals past the first stage with no touch for STUCK_DAYS."""
    return await _idle_count(db, workspace_id=workspace_id, first_stage=False)


async def first_stage_idle_count(db: AsyncSession, *, workspace_id: uuid.UUID) -> int:
    """Leads still on the first stage with no touch for STUCK_DAYS."""
    return await _idle_count(db, workspace_id=workspace_id, first_stage=True)


async def brand_counts(db: AsyncSession, *, workspace_id: uuid.UUID) -> dict:
    """Active leads per brand, across the whole workspace: pool and assigned.

    LEFT JOIN because a pool lead may have no stage at all. A closed lead is
    recognised by its stage or by won_at/lost_at, whichever says so. Leads
    merged into another one have archived_at set, so they are out as well.
    """
    sql = text("""
        SELECT
          count(*) FILTER (WHERE l.deal_brand = 'AeroMilk') AS aeromilk,
          count(*) FILTER (WHERE l.deal_brand = 'DrinkX')   AS drinkx,
          count(*) FILTER (WHERE l.deal_brand IS NULL)      AS no_brand
        FROM leads l
        LEFT JOIN stages s ON s.id = l.stage_id
        WHERE l.workspace_id = :wid
          AND l.deleted_at IS NULL
          AND l.archived_at IS NULL
          AND l.assignment_status <> 'deleted'
          AND l.won_at IS NULL
          AND l.lost_at IS NULL
          AND COALESCE(s.is_won, false) = false
          AND COALESCE(s.is_lost, false) = false
    """)
    r = (await db.execute(sql, {"wid": workspace_id})).one()
    return {"aeromilk": int(r.aeromilk), "drinkx": int(r.drinkx), "no_brand": int(r.no_brand)}


async def leads_for_city_product_stats(
    db: AsyncSession, *, workspace_id: uuid.UUID, from_: datetime
) -> tuple[list, list]:
    """Live leads created since `from_`, closed ones included, and their
    web-form requests, newest first. Parsing them is left to the service."""
    leads = (await db.execute(text("""
        SELECT l.id, l.city, l.deal_equipment, l.deal_brand
        FROM leads l
        WHERE l.workspace_id = :wid
          AND l.deleted_at IS NULL AND l.archived_at IS NULL
          AND l.assignment_status <> 'deleted'
          AND l.created_at >= :from_
    """), {"wid": workspace_id, "from_": from_})).all()
    # Through the ORM: a raw text() query would hand back the JSON as a string.
    submissions = (await db.execute(
        select(FormSubmission.lead_id, FormSubmission.raw_payload)
        .join(Lead, Lead.id == FormSubmission.lead_id)
        .where(
            Lead.workspace_id == workspace_id,
            Lead.deleted_at.is_(None),
            Lead.archived_at.is_(None),
            Lead.assignment_status != "deleted",
            Lead.created_at >= from_,
        )
        .order_by(FormSubmission.created_at.desc())
    )).all()
    return leads, submissions


async def source_breakdown(
    db: AsyncSession, *, workspace_id: uuid.UUID, from_: datetime, to_: datetime | None = None
) -> list[dict]:
    """Per-source lead + qualified counts for leads created in [from_, to_).

    `to_` is exclusive; omit it for the open-ended current window (through now).
    """
    # Build the upper bound only when present — passing a NULL param makes
    # asyncpg unable to infer its type (AmbiguousParameterError).
    upper = "AND l.created_at < :to_" if to_ is not None else ""
    sql = text(f"""
        SELECT ls.id AS source_id, ls.name AS name, COALESCE(ls.is_paid, false) AS is_paid,
               count(*)                          AS leads,
               count(*) FILTER (WHERE s.position > 0) AS qualified
        FROM leads l
        LEFT JOIN lead_sources ls ON ls.id = l.source_id
        LEFT JOIN stages s ON s.id = l.stage_id
        WHERE l.workspace_id = :wid AND l.deleted_at IS NULL AND l.archived_at IS NULL AND l.created_at >= :from_
          AND l.assignment_status <> 'deleted'
          {upper}
        GROUP BY ls.id, ls.name, ls.is_paid
        ORDER BY leads DESC
    """)
    params: dict = {"wid": workspace_id, "from_": from_}
    if to_ is not None:
        params["to_"] = to_
    rows = (await db.execute(sql, params)).all()
    return [
        {
            "source_id": r.source_id,
            "name": r.name,
            "is_paid": bool(r.is_paid),
            "leads": int(r.leads),
            "qualified": int(r.qualified),
        }
        for r in rows
    ]


async def daily_by_source(
    db: AsyncSession, *, workspace_id: uuid.UUID, from_: datetime
) -> list[dict]:
    sql = text("""
        SELECT date_trunc('day', l.created_at)::date AS day, l.source_id AS source_id,
               count(*) AS cnt
        FROM leads l
        WHERE l.workspace_id = :wid AND l.deleted_at IS NULL AND l.archived_at IS NULL AND l.created_at >= :from_
          AND l.assignment_status <> 'deleted'
        GROUP BY day, l.source_id
        ORDER BY day
    """)
    rows = (await db.execute(sql, {"wid": workspace_id, "from_": from_})).all()
    return [{"date": r.day, "source_id": r.source_id, "count": int(r.cnt)} for r in rows]


async def stuck_leads(
    db: AsyncSession, *, workspace_id: uuid.UUID, limit: int = 30
) -> list[dict]:
    sql = text(f"""
        SELECT l.id AS lead_id, l.company_name AS company_name,
               ls.name AS source_name, u.name AS manager_name, s.name AS stage_name,
               EXTRACT(DAY FROM now() - {_LAST_TOUCH})::int AS days_idle
        FROM leads l
        JOIN stages s ON s.id = l.stage_id
        LEFT JOIN lead_sources ls ON ls.id = l.source_id
        LEFT JOIN users u ON u.id = l.assigned_to
        WHERE l.workspace_id = :wid
          AND l.assignment_status = 'assigned'
          AND l.deleted_at IS NULL AND l.archived_at IS NULL
          AND s.is_won = false AND s.is_lost = false
          AND NOT {_ON_FIRST_STAGE}
          AND NOT {HAS_OPEN_PROJECT_SQL}
          AND {_LAST_TOUCH} < now() - interval '{STUCK_DAYS} days'
        ORDER BY {_LAST_TOUCH} ASC
        LIMIT :limit
    """)
    rows = (await db.execute(sql, {"wid": workspace_id, "limit": limit})).all()
    return [
        {
            "lead_id": r.lead_id,
            "company_name": r.company_name,
            "source_name": r.source_name,
            "manager_name": r.manager_name,
            "stage_name": r.stage_name,
            "days_idle": int(r.days_idle),
        }
        for r in rows
    ]


async def manager_load(db: AsyncSession, *, workspace_id: uuid.UUID) -> list[dict]:
    sql = text(f"""
        SELECT l.assigned_to AS uid, u.name AS name, u.max_active_deals AS max_active_deals,
               count(*) FILTER (WHERE s.is_won = false AND s.is_lost = false) AS in_work,
               count(*) FILTER (WHERE l.created_at >= now() - interval '7 days') AS new_week,
               count(*) FILTER (
                 WHERE s.is_won = false AND s.is_lost = false
                   AND NOT {_ON_FIRST_STAGE}
                   AND NOT {HAS_OPEN_PROJECT_SQL}
                   AND {_LAST_TOUCH} < now() - interval '{STUCK_DAYS} days'
               ) AS stuck
        FROM leads l
        JOIN stages s ON s.id = l.stage_id
        LEFT JOIN users u ON u.id = l.assigned_to
        WHERE l.workspace_id = :wid
          AND l.assignment_status = 'assigned'
          AND l.deleted_at IS NULL AND l.archived_at IS NULL
          AND l.assigned_to IS NOT NULL
        GROUP BY l.assigned_to, u.name, u.max_active_deals
        ORDER BY in_work DESC
    """)
    rows = (await db.execute(sql, {"wid": workspace_id})).all()
    return [
        {
            "user_id": r.uid,
            "name": r.name or "—",
            "max_active_deals": int(r.max_active_deals) if r.max_active_deals is not None else None,
            "in_work": int(r.in_work),
            "new_week": int(r.new_week),
            "stuck": int(r.stuck),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Per-manager work + result metrics (CEO managers dashboard)
# ---------------------------------------------------------------------------


# Кто попадает в панель работы: все, кто ведёт сделки. Раньше стоял
# `role = 'manager'`, и повышение менеджера до руководителя выкидывало его
# из панели — руководитель отдела продаж продаёт и сам, его нагрузку видеть
# надо. Админ не в списке: это владелец аккаунта, который на эту панель и
# смотрит. Тот же набор ролей ждёт `/team` (там фильтра по роли нет вовсе).
ROSTER_ROLES = ("manager", "head")


async def manager_roster(db: AsyncSession, *, workspace_id: uuid.UUID) -> list[dict]:
    """Everyone in the workspace who carries a sales portfolio, by name."""
    sql = text("""
        SELECT u.id AS user_id, u.name AS name, u.role AS role,
               u.last_login_at AS last_login_at
        FROM users u
        WHERE u.workspace_id = :wid AND u.role = ANY(:roles)
          AND u.deactivated_at IS NULL
        ORDER BY u.name
    """)
    rows = (
        await db.execute(sql, {"wid": workspace_id, "roles": list(ROSTER_ROLES)})
    ).all()
    return [
        {
            "user_id": r.user_id,
            "name": r.name,
            "role": r.role,
            "last_login_at": r.last_login_at,
        }
        for r in rows
    ]


async def new_leads_per_user(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_ids: list[uuid.UUID],
    from_: datetime,
    to: datetime,
) -> dict[uuid.UUID, int]:
    if not user_ids:
        return {}
    # «Новых лидов добавил» — лиды, которые менеджер завёл сам (кнопка
    # «Новый лид» пишет lead.create в журнал). Заявки с сайта, которые CRM
    # назначила на него, и загрузка базы сюда не попадают.
    sql = text("""
        SELECT al.user_id, count(DISTINCT al.entity_id) AS n
        FROM audit_log al
        JOIN leads l ON l.id = al.entity_id
        WHERE al.workspace_id = :wid
          AND al.user_id = ANY(:uids)
          AND al.action = 'lead.create'
          AND al.created_at >= :from_ AND al.created_at <= :to
          AND l.deleted_at IS NULL AND l.archived_at IS NULL
        GROUP BY al.user_id
    """)
    rows = (
        await db.execute(
            sql, {"wid": workspace_id, "uids": user_ids, "from_": from_, "to": to}
        )
    ).all()
    return {r.user_id: int(r.n) for r in rows}


async def actions_per_user(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_ids: list[uuid.UUID],
    from_: datetime,
    to: datetime,
) -> dict[uuid.UUID, int]:
    if not user_ids:
        return {}
    sql = text("""
        SELECT a.user_id, count(*) AS n
        FROM activities a
        JOIN users u ON u.id = a.user_id
        WHERE u.workspace_id = :wid
          AND a.user_id = ANY(:uids)
          AND a.created_at >= :from_ AND a.created_at <= :to
          AND a.type IN (
            'comment','task','reminder','file','email','tg','phone','form_submission'
          )
        GROUP BY a.user_id
    """)
    rows = (
        await db.execute(
            sql, {"wid": workspace_id, "uids": user_ids, "from_": from_, "to": to}
        )
    ).all()
    return {r.user_id: int(r.n) for r in rows}


async def comments_per_user(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_ids: list[uuid.UUID],
    from_: datetime,
    to: datetime,
) -> dict[uuid.UUID, int]:
    """Комментарии менеджера к лидам за период."""
    if not user_ids:
        return {}
    sql = text("""
        SELECT a.user_id, count(*) AS n
        FROM activities a
        JOIN leads l ON l.id = a.lead_id
        WHERE l.workspace_id = :wid
          AND a.user_id = ANY(:uids)
          AND a.type = 'comment'
          AND a.archived_at IS NULL
          AND a.created_at >= :from_ AND a.created_at <= :to
        GROUP BY a.user_id
    """)
    rows = (
        await db.execute(
            sql, {"wid": workspace_id, "uids": user_ids, "from_": from_, "to": to}
        )
    ).all()
    return {r.user_id: int(r.n) for r in rows}


async def tasks_overdue_per_user(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    """Просроченные задачи по эффективному исполнителю:
    явный исполнитель, владелец лида или автор."""
    if not user_ids:
        return {}
    sql = text("""
        WITH overdue_tasks AS (
          SELECT COALESCE(a.assignee_user_id, l.assigned_to, a.user_id) AS user_id
          FROM activities a
          LEFT JOIN leads l ON l.id = a.lead_id
          WHERE COALESCE(l.workspace_id, a.workspace_id) = :wid
            AND a.type = 'task'
            AND a.task_done = false
            AND a.task_due_at < now()
            AND a.archived_at IS NULL
            AND (a.lead_id IS NULL OR (l.archived_at IS NULL AND l.deleted_at IS NULL))
        )
        SELECT user_id, count(*) AS n
        FROM overdue_tasks
        WHERE user_id = ANY(:uids)
        GROUP BY user_id
    """)
    rows = (await db.execute(sql, {"wid": workspace_id, "uids": user_ids})).all()
    return {r.user_id: int(r.n) for r in rows}


async def portfolio_per_user(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_ids: list[uuid.UUID],
) -> dict[uuid.UUID, dict]:
    """Batched portfolio KPI over active assigned non-terminal leads.

    no_next_step — сделки без единой открытой задачи и без незавершённого
    проекта: следующий шаг не запланирован."""
    if not user_ids:
        return {}
    sql = text(f"""
        SELECT l.assigned_to AS user_id,
               count(*) AS in_work,
               count(*) FILTER (
                 WHERE NOT {_ON_FIRST_STAGE}
                   AND NOT {HAS_OPEN_PROJECT_SQL}
                   AND {_LAST_TOUCH} < now() - interval '{STUCK_DAYS} days'
               ) AS stuck,
               COALESCE(
                 MAX(
                   EXTRACT(DAY FROM now() - {_LAST_TOUCH})::int
                 ) FILTER (WHERE NOT {_ON_FIRST_STAGE}
                             AND NOT {HAS_OPEN_PROJECT_SQL}
                             AND {_LAST_TOUCH} < now() - interval '{STUCK_DAYS} days'),
                 0
               ) AS oldest_stuck_days,
               count(*) FILTER (
                 WHERE NOT EXISTS (
                   SELECT 1 FROM activities t
                   WHERE t.lead_id = l.id AND t.type = 'task'
                     AND t.task_done = false AND t.archived_at IS NULL
                 )
                   AND NOT {HAS_OPEN_PROJECT_SQL}
               ) AS no_next_step
        FROM leads l
        JOIN stages s ON s.id = l.stage_id
        WHERE l.workspace_id = :wid
          AND l.assigned_to = ANY(:uids)
          AND l.assignment_status = 'assigned'
          AND l.deleted_at IS NULL AND l.archived_at IS NULL
          AND s.is_won = false AND s.is_lost = false
        GROUP BY l.assigned_to
    """)
    rows = (await db.execute(sql, {"wid": workspace_id, "uids": user_ids})).all()
    return {
        r.user_id: {
            "in_work": int(r.in_work),
            "stuck": int(r.stuck),
            "oldest_stuck_days": int(r.oldest_stuck_days or 0),
            "no_next_step": int(r.no_next_step),
        }
        for r in rows
    }


# Label for leads with neither a lead source nor a web form — typed in by hand
# or loaded from a file. The two can't be told apart from the lead row.
MANUAL_SOURCE_LABEL = "Вручную и загрузка базы"
FORM_SOURCE_LABEL = "Сайт"


async def inflow_points(
    db: AsyncSession, *, workspace_id: uuid.UUID, from_: datetime, unit: str, tz: str
) -> list[dict]:
    """New leads per local `unit` bucket ('day' | 'month') and source label.

    Source label: the lead source's name; otherwise «Сайт» for web-form leads
    (they carry `source = 'form:…'` but often no `source_id`); otherwise NULL —
    the caller renders it as «Вручную и загрузка базы». Buckets are cut in the
    user's timezone so a lead at 01:00 Moscow lands on the right day.
    """
    if unit not in ("day", "month"):
        raise ValueError(f"invalid unit: {unit}")
    sql = text(f"""
        SELECT date_trunc('{unit}', l.created_at AT TIME ZONE CAST(:tz AS text))::date AS bucket,
               CASE WHEN ls.name IS NOT NULL THEN ls.name
                    WHEN l.source LIKE 'form:%' THEN CAST(:form_label AS text)
               END AS label,
               bool_or(COALESCE(ls.is_paid, false)) AS is_paid,
               count(*) AS cnt
        FROM leads l
        LEFT JOIN lead_sources ls ON ls.id = l.source_id
        WHERE l.workspace_id = :wid AND l.deleted_at IS NULL AND l.archived_at IS NULL AND l.created_at >= :from_
          AND l.assignment_status <> 'deleted'
        GROUP BY 1, 2
        ORDER BY 1
    """)
    rows = (await db.execute(sql, {
        "wid": workspace_id, "from_": from_, "tz": tz, "form_label": FORM_SOURCE_LABEL,
    })).all()
    return [
        {"bucket": r.bucket, "label": r.label, "is_paid": bool(r.is_paid), "count": int(r.cnt)}
        for r in rows
    ]


async def inbound_reaction(
    db: AsyncSession, *, workspace_id: uuid.UUID, from_: datetime
) -> list[dict]:
    """Truly incoming leads since `from_` with the time of the first touch.

    Incoming = a web-form lead or a lead from a paid (ad) source. Scouting and
    cold-call leads are typed in by the manager after the contact, so «how fast
    did we react» is meaningless for them.

    First touch = the earliest `_PERSON_TOUCH` on the lead after it arrived.
    """
    sql = text(f"""
        SELECT l.id AS lead_id, l.company_name, l.created_at,
               CASE WHEN ls.name IS NOT NULL THEN ls.name ELSE CAST(:form_label AS text) END AS label,
               (
                 SELECT min(a.created_at) FROM activities a
                 WHERE a.lead_id = l.id AND a.archived_at IS NULL AND a.created_at >= l.created_at
                   AND {_PERSON_TOUCH}
               ) AS first_touch
        FROM leads l
        LEFT JOIN lead_sources ls ON ls.id = l.source_id
        WHERE l.workspace_id = :wid AND l.deleted_at IS NULL AND l.archived_at IS NULL AND l.created_at >= :from_
          AND l.assignment_status <> 'deleted'
          AND (l.source LIKE 'form:%' OR COALESCE(ls.is_paid, false))
    """)
    rows = (await db.execute(sql, {
        "wid": workspace_id, "from_": from_, "form_label": FORM_SOURCE_LABEL,
    })).all()
    return [
        {
            "lead_id": r.lead_id,
            "company_name": r.company_name,
            "label": r.label,
            "created_at": r.created_at,
            "first_touch": r.first_touch,
        }
        for r in rows
    ]


# «Скорость обработки» по менеджерам. Свой лид — заведённый человеком вручную:
# только ручное создание пишет `lead.create` в журнал с автором, загрузка базы
# и формы его не пишут (форма отличается по `source` раньше). Первую запись
# разговора менеджер делает сразу при заведении — она не обработка, поэтому у
# своих лидов считается первый комментарий после этой паузы.
OWN_LEAD_GRACE_MINUTES = 30


async def manager_speed_rows(
    db: AsyncSession, *, workspace_id: uuid.UUID, from_: datetime
) -> list[dict]:
    """Assigned leads created since `from_` that are either web-form requests
    or created by hand, with the time of the comment that counts as handling."""
    sql = text("""
        SELECT l.id AS lead_id, l.company_name, l.created_at, l.assigned_to,
               u.name AS manager_name,
               (l.source LIKE 'form:%') AS is_form,
               (
                 SELECT min(a.created_at) FROM activities a
                 WHERE a.lead_id = l.id AND a.archived_at IS NULL
                   AND a.type = 'comment' AND a.user_id IS NOT NULL
                   AND a.created_at >= l.created_at + CASE
                         WHEN l.source LIKE 'form:%' THEN interval '0 minutes'
                         ELSE make_interval(mins => :grace) END
               ) AS handled_at
        FROM leads l
        JOIN users u ON u.id = l.assigned_to
        WHERE l.workspace_id = :wid AND l.deleted_at IS NULL AND l.archived_at IS NULL
          AND l.assignment_status <> 'deleted'
          AND l.created_at >= :from_
          AND (
            COALESCE(l.source, '') LIKE 'form:%'
            OR EXISTS (
              SELECT 1 FROM audit_log al
              WHERE al.entity_id = l.id AND al.action = 'lead.create'
                AND al.user_id IS NOT NULL
            )
          )
    """)
    rows = (await db.execute(sql, {
        "wid": workspace_id, "from_": from_, "grace": OWN_LEAD_GRACE_MINUTES,
    })).all()
    return [
        {
            "lead_id": r.lead_id,
            "company_name": r.company_name,
            "created_at": r.created_at,
            "manager_id": r.assigned_to,
            "manager_name": r.manager_name,
            "kind": "form" if r.is_form else "own",
            "handled_at": r.handled_at,
        }
        for r in rows
    ]
