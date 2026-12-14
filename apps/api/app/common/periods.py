"""Period boundaries shared by every card on the head's /today.

One rule everywhere: «сегодня» starts at local midnight in the user's
timezone, «неделя» is today plus the six days before it, «месяц» — today plus
the 29 before. Before this, some cards cut days at UTC midnight (03:00 in
Moscow), one counted the week from Monday and one went 7×24 hours back.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TZ = "Europe/Moscow"


def safe_tz(name: str | None) -> str:
    """The user's timezone if it is a real one, otherwise Moscow."""
    try:
        ZoneInfo(name or DEFAULT_TZ)
        return name or DEFAULT_TZ
    except (ZoneInfoNotFoundError, ValueError):
        return DEFAULT_TZ


def local_day_start(tz: str | None = None, *, days_back: int = 0) -> datetime:
    """Local midnight `days_back` days before today."""
    zone = ZoneInfo(safe_tz(tz))
    today = datetime.now(zone).date()
    return datetime.combine(today - timedelta(days=days_back), datetime.min.time(), zone)
