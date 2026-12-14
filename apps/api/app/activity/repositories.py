"""Activity data-access layer — SQLAlchemy 2.0 async."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, and_, case, cast, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activity.models import Activity


# Sort key: prefer payload_json.received_at (set by the Gmail ingest path
# in app/inbox/processor.py — ISO 8601 string) so a multi-month backfill
# orders by send time, not by ingest time. Falls back to created_at for
# rows without a payload received_at (notes, tasks, etc.).
#
# `activities.payload_json` is declared `JSON` in the model and lives on
# Postgres as `json` (not `jsonb`). Use `json_extract_path_text` —
# `jsonb_extract_path_text(json, ...)` doesn't exist and fails plan-time
# on this endpoint (production 500 on /feed reported 2026-05-16).
#
# Приводим к дате только строку, похожую на ISO-дату. Раньше cast шёл на
# любое значение, и одна запись с мусором в `received_at` давала 500 на всю
# ленту лида (BUG-24). Всё остальное сортируется по created_at.
_RECEIVED_AT_RAW = func.json_extract_path_text(Activity.payload_json, "received_at")
_ISO_TS_RE = (
    r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])[T ]([01]\d|2[0-3]):[0-5]\d"
    r"(:[0-5]\d(\.\d{1,6})?)?(Z|[+-]\d{2}(:?\d{2})?)?$"
)
_SORT_KEY = func.coalesce(
    case(
        (
            _RECEIVED_AT_RAW.op("~")(_ISO_TS_RE),
            cast(_RECEIVED_AT_RAW, DateTime(timezone=True)),
        ),
        else_=None,
    ),
    Activity.created_at,
)


def _sort_key_of(row: Activity) -> datetime:
    raw = (row.payload_json or {}).get("received_at")
    if isinstance(raw, str):
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            pass
    return row.created_at


def _encode_cursor(sort_key: datetime, activity_id: uuid.UUID) -> str:
    """Composite cursor: 'ISO_TS|UUID' — stable when timestamps collide.

    `sort_key` is the COALESCE(received_at, created_at) value, matching the
    ORDER BY expression. Encoding the actual sort key (not raw created_at)
    keeps pagination consistent when the two diverge.
    """
    return f"{sort_key.isoformat()}|{activity_id}"


class CursorInvalid(ValueError):
    """Курсор не из тех, что выдаёт этот список. Роутер отвечает 400."""


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        ts_str, id_str = cursor.split("|", 1)
        ts, ident = datetime.fromisoformat(ts_str), uuid.UUID(id_str)
    except ValueError as exc:
        raise CursorInvalid(cursor) from exc
    if ts.tzinfo is None:
        # Колонка сравнения — timestamptz; время без пояса драйвер не примет.
        ts = ts.replace(tzinfo=timezone.utc)
    return ts, ident


async def list_for_lead(
    db: AsyncSession,
    lead_id: uuid.UUID,
    *,
    type_filter: str | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[Activity], str | None]:
    """Return (items, next_cursor).

    Cursor format: 'ISO_TIMESTAMP|UUID' (composite). The timestamp is the
    sort key — COALESCE(payload_json.received_at, created_at). The UUID
    component is the tiebreaker when two activities share the same sort
    key (millisecond-rounded timestamps from rapid inserts). Without it,
    page boundaries could silently skip rows. Sort + filter use
    lexicographic order on (sort_key DESC, id DESC).
    """
    q = select(Activity).where(Activity.lead_id == lead_id, Activity.archived_at.is_(None))
    if type_filter is not None:
        q = q.where(Activity.type == type_filter)
    if cursor is not None:
        cursor_ts, cursor_id = _decode_cursor(cursor)
        # Composite "less than (sort_key, id)" — order matches DESC sort below
        q = q.where(
            or_(
                _SORT_KEY < cursor_ts,
                and_(_SORT_KEY == cursor_ts, Activity.id < cursor_id),
            )
        )
    q = q.order_by(_SORT_KEY.desc(), Activity.id.desc()).limit(limit + 1)

    result = await db.execute(q)
    rows = list(result.scalars().all())

    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = _encode_cursor(_sort_key_of(rows[-1]), rows[-1].id)
    else:
        next_cursor = None

    return rows, next_cursor


async def get_by_id(
    db: AsyncSession, activity_id: uuid.UUID, lead_id: uuid.UUID
) -> Activity | None:
    result = await db.execute(
        select(Activity).where(Activity.id == activity_id, Activity.lead_id == lead_id)
    )
    return result.scalar_one_or_none()


async def create(
    db: AsyncSession,
    lead_id: uuid.UUID,
    user_id: uuid.UUID | None,
    payload_dict: dict[str, Any],
) -> Activity:
    activity = Activity(lead_id=lead_id, user_id=user_id, **payload_dict)
    db.add(activity)
    await db.flush()
    await db.refresh(activity)
    return activity


async def mark_task_done(
    db: AsyncSession, activity: Activity, completed_at: datetime
) -> Activity:
    activity.task_done = True
    activity.task_completed_at = completed_at
    await db.flush()
    await db.refresh(activity)
    return activity


async def mark_task_open(db: AsyncSession, activity: Activity) -> Activity:
    """Reopen a completed task — clears done flag + completion timestamp."""
    activity.task_done = False
    activity.task_completed_at = None
    await db.flush()
    await db.refresh(activity)
    return activity


async def list_feed_for_lead(
    db: AsyncSession,
    lead_id: uuid.UUID,
    *,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[tuple[Activity, str | None]], str | None]:
    """Same ordering / cursor semantics as `list_for_lead`, but each
    row comes back as `(Activity, author_name)` — User.name resolved
    via LEFT JOIN so the frontend doesn't need an N+1 to label
    «Менеджер Иван» on every card.

    AI rows (`type='ai_suggestion'`) are rendered as Чак on the
    frontend regardless of the joined user — the join is still
    performed because some chat rows stamp the manager who asked the
    question, and we want that user's name for the *question* row in
    the same listing.
    """
    from app.auth.models import User  # local import to avoid model cycle

    q = (
        select(Activity, User.name)
        .select_from(Activity)
        .outerjoin(User, User.id == Activity.user_id)
        .where(Activity.lead_id == lead_id, Activity.archived_at.is_(None))
    )
    if cursor is not None:
        cursor_ts, cursor_id = _decode_cursor(cursor)
        q = q.where(
            or_(
                _SORT_KEY < cursor_ts,
                and_(_SORT_KEY == cursor_ts, Activity.id < cursor_id),
            )
        )
    q = q.order_by(_SORT_KEY.desc(), Activity.id.desc()).limit(limit + 1)

    rows = list((await db.execute(q)).all())

    if len(rows) > limit:
        rows = rows[:limit]
        last_act = rows[-1][0]
        next_cursor = _encode_cursor(_sort_key_of(last_act), last_act.id)
    else:
        next_cursor = None

    # Materialise as (Activity, name) tuples so callers can index.
    out = [(row[0], row[1]) for row in rows]
    return out, next_cursor


async def find_files_by_parent_task(
    db: AsyncSession,
    *,
    lead_id: uuid.UUID,
    task_id: uuid.UUID,
    q: str | None = None,
) -> list[Activity]:
    """All file-activities whose payload_json.parent_task_id == task_id, optionally
    ILIKE-filtered on filename or body.

    Caller must enforce workspace scope via _get_lead_or_raise(lead_id, workspace_id)
    BEFORE invoking this — Activity has no workspace_id column, so scope is
    transitive through Lead.
    """
    from app.activity.models import ActivityType  # avoid module-level circular risk

    stmt = (
        select(Activity)
        .where(
            Activity.lead_id == lead_id,
            Activity.type == ActivityType.file.value,
            text("payload_json->>'parent_task_id' = :tid").bindparams(tid=str(task_id)),
        )
        .order_by(Activity.created_at.desc())
    )
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            (text("payload_json->>'file_name' ILIKE :q").bindparams(q=like))
            | (text("payload_json->>'extracted_text' ILIKE :q").bindparams(q=like))
            | (Activity.body.ilike(like))
        )
    return list((await db.execute(stmt)).scalars().all())


async def list_archived_for_lead(
    db: AsyncSession,
    *,
    lead_id: uuid.UUID,
) -> list[Activity]:
    """All archived (soft-deleted) Activity rows for a lead, newest-archived first."""
    stmt = (
        select(Activity)
        .where(
            Activity.lead_id == lead_id,
            Activity.archived_at.is_not(None),
        )
        .order_by(Activity.archived_at.desc())
    )
    return list((await db.execute(stmt)).scalars().all())
