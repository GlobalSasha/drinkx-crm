"""Company overview orchestration — assembles the CEO /today payload."""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.periods import local_day_start
from app.common.periods import safe_tz as _tz

from app.company import repositories as repo
from app.company.cities_products import (
    PRODUCTS,
    city_from_payload,
    find_products,
    normalize_city,
    products_from_payload,
)
from app.presence import repositories as presence_repo
from app.team import repositories as team_repo

VALID_PERIODS = ("week", "month")
MANAGER_PERIODS = ("day", "week", "month")
NO_SOURCE_LABEL = "Без источника"

_PERIOD_DAYS = {"day": 0, "week": 6, "month": 29}


def _pct(part: int, whole: int) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


def _period_start(
    period: str, *, valid: tuple[str, ...] = VALID_PERIODS, tz: str | None = None
) -> datetime:
    if period not in valid:
        raise ValueError(f"invalid period: {period}")
    return local_day_start(tz, days_back=_PERIOD_DAYS[period])


def _ad_conversion(rows: list[dict]) -> float | None:
    paid_leads = sum(s["leads"] for s in rows if s["is_paid"])
    paid_qualified = sum(s["qualified"] for s in rows if s["is_paid"])
    return _pct(paid_qualified, paid_leads) if paid_leads else None


async def summary(db: AsyncSession, *, workspace_id: uuid.UUID, period: str) -> dict:
    from_ = _period_start(period)
    today_start = local_day_start()
    yesterday_start = today_start - timedelta(days=1)
    week_start = today_start - timedelta(days=6)
    prior_week_start = week_start - timedelta(days=7)
    daily_start = today_start - timedelta(days=13)
    # Prior comparable window for the source/conversion deltas: same length as
    # the selected period, immediately before it.
    period_days = 7 if period == "week" else 30
    prior_from = from_ - timedelta(days=period_days)

    pulse = await repo.pulse_counts(
        db, workspace_id=workspace_id,
        today_start=today_start, yesterday_start=yesterday_start,
        week_start=week_start, prior_week_start=prior_week_start,
    )
    stuck = await repo.stuck_count(db, workspace_id=workspace_id)
    first_stage_idle = await repo.first_stage_idle_count(db, workspace_id=workspace_id)
    raw_sources = await repo.source_breakdown(db, workspace_id=workspace_id, from_=from_)
    prior_sources = await repo.source_breakdown(
        db, workspace_id=workspace_id, from_=prior_from, to_=from_
    )
    daily = await repo.daily_by_source(db, workspace_id=workspace_id, from_=daily_start)

    prior_leads_by_source = {s["source_id"]: s["leads"] for s in prior_sources}
    sources = [
        {
            "source_id": s["source_id"],
            "name": s["name"] or NO_SOURCE_LABEL,
            "is_paid": s["is_paid"],
            "leads": s["leads"],
            "qualified": s["qualified"],
            "conversion_pct": _pct(s["qualified"], s["leads"]),
            "prev_leads": prior_leads_by_source.get(s["source_id"], 0),
        }
        for s in raw_sources
    ]

    return {
        "period": period,
        "leads_today": pulse["today"],
        "leads_yesterday": pulse["yesterday"],
        "leads_7d": pulse["week"],
        "leads_7d_prior": pulse["week_prior"],
        "avg_per_day_7d": round(pulse["week"] / 7, 1),
        "stuck_count": stuck,
        "first_stage_idle_count": first_stage_idle,
        "ad_conversion_pct": _ad_conversion(raw_sources),
        "ad_conversion_pct_prior": _ad_conversion(prior_sources),
        "sources": sources,
        "daily": daily,
    }


INFLOW_DAYS = 62  # two 30-day windows (current vs previous) plus today
INFLOW_MONTHS = 12


def _month_start(d: date, back: int) -> date:
    """First day of the month `back` months before `d`'s month."""
    idx = d.year * 12 + (d.month - 1) - back
    return date(idx // 12, idx % 12 + 1, 1)


async def inflow(db: AsyncSession, *, workspace_id: uuid.UUID, tz: str | None) -> dict:
    """New leads by local day (last 62 days) and month (last 12), per source.

    One honest definition for the whole block: every new (non-archived) lead,
    labelled by where it came from. Hand-typed leads and file loads share the
    «Вручную и загрузка базы» label — the UI lets you hide it, since a base
    load spikes a single day.
    """
    zone_name = _tz(tz)
    zone = ZoneInfo(zone_name)
    today = datetime.now(zone).date()
    day_from = datetime.combine(today - timedelta(days=INFLOW_DAYS - 1), datetime.min.time(), zone)
    month_from = datetime.combine(
        _month_start(today, INFLOW_MONTHS - 1), datetime.min.time(), zone
    )

    days = await repo.inflow_points(db, workspace_id=workspace_id, from_=day_from, unit="day", tz=zone_name)
    months = await repo.inflow_points(
        db, workspace_id=workspace_id, from_=month_from, unit="month", tz=zone_name
    )

    totals: dict[str, dict] = {}
    for p in months:
        name = p["label"] or repo.MANUAL_SOURCE_LABEL
        t = totals.setdefault(
            name, {"name": name, "is_paid": False, "is_manual": p["label"] is None, "total": 0}
        )
        t["total"] += p["count"]
        t["is_paid"] = t["is_paid"] or p["is_paid"]
    # Biggest real sources first; the manual bucket always last.
    sources = sorted(totals.values(), key=lambda t: (t["is_manual"], -t["total"], t["name"]))

    def points(rows: list[dict]) -> list[dict]:
        return [
            {"bucket": p["bucket"], "source": p["label"] or repo.MANUAL_SOURCE_LABEL, "count": p["count"]}
            for p in rows
        ]

    return {
        "timezone": zone_name,
        "today": today,
        "days": points(days),
        "months": points(months),
        "sources": sources,
        "reaction": await _reaction(db, workspace_id=workspace_id),
    }


REACTION_WINDOW_DAYS = 30
REACTION_WAITING_PREVIEW = 5


def _hours(delta: timedelta) -> float:
    return round(delta.total_seconds() / 3600, 1)


async def _reaction(db: AsyncSession, *, workspace_id: uuid.UUID) -> dict:
    """Time to the first touch on incoming leads: last 30 days vs the 30 before,
    plus the incoming leads of the last 30 days nobody has touched yet."""
    now = datetime.now(timezone.utc)
    cur_from = now - timedelta(days=REACTION_WINDOW_DAYS)
    prev_from = cur_from - timedelta(days=REACTION_WINDOW_DAYS)
    rows = await repo.inbound_reaction(db, workspace_id=workspace_id, from_=prev_from)

    def window(lo: datetime, hi: datetime) -> dict:
        leads = [r for r in rows if lo <= r["created_at"] < hi]
        waits = [_hours(r["first_touch"] - r["created_at"]) for r in leads if r["first_touch"]]
        return {
            "total": len(leads),
            "touched": len(waits),
            "median_hours": round(median(waits), 1) if waits else None,
            "within_hour": sum(1 for w in waits if w <= 1),
        }

    waiting = sorted(
        (r for r in rows if r["created_at"] >= cur_from and r["first_touch"] is None),
        key=lambda r: r["created_at"],
    )
    return {
        "current": window(cur_from, now),
        "previous": window(prev_from, cur_from),
        "waiting_count": len(waiting),
        "waiting": [
            {
                "lead_id": r["lead_id"],
                "company_name": r["company_name"],
                "source": r["label"],
                "hours": _hours(now - r["created_at"]),
            }
            for r in waiting[:REACTION_WAITING_PREVIEW]
        ],
    }


# «Скорость обработки» по менеджерам. Рабочее время — пн–пт с 9 до 19 по
# Москве (решение владельца 14.11); праздники не учитываются.
WORK_TZ = "Europe/Moscow"
WORK_START_HOUR = 9
WORK_END_HOUR = 19
SPEED_HANGING_PREVIEW = 5  # per kind: forms and own leads each get their own list
# A request nobody answered keeps «hanging» past the week it came in: the list
# looks back a month, so a Friday request is still there on Monday morning.
SPEED_HANGING_DAYS = 30


def business_hours(start: datetime, end: datetime, tz: str = WORK_TZ) -> float:
    """Working hours between two moments: weekdays WORK_START_HOUR–WORK_END_HOUR
    in `tz`. A request on Friday at 22:00 answered on Monday at 10:00 gives 1."""
    if end <= start:
        return 0.0
    zone = ZoneInfo(tz)
    a, b = start.astimezone(zone), end.astimezone(zone)
    total = 0.0
    day = a.date()
    while day <= b.date():
        if day.weekday() < 5:
            open_ = datetime.combine(day, datetime.min.time(), zone).replace(hour=WORK_START_HOUR)
            close = open_.replace(hour=WORK_END_HOUR)
            lo, hi = max(a, open_), min(b, close)
            if hi > lo:
                total += (hi - lo).total_seconds()
        day += timedelta(days=1)
    return round(total / 3600, 1)


def _speed_stats(rows: list[dict], now: datetime) -> dict:
    handled = [r for r in rows if r["handled_at"] is not None]
    hanging = [r for r in rows if r["handled_at"] is None and _is_due(r, now)]
    calendar = [_hours(r["handled_at"] - r["created_at"]) for r in handled]
    work = [business_hours(r["created_at"], r["handled_at"]) for r in handled]
    return {
        "total": len(rows),
        "handled": len(handled),
        "hanging": len(hanging),
        "median_hours": round(median(calendar), 1) if calendar else None,
        "median_work_hours": round(median(work), 1) if work else None,
    }


def _is_due(row: dict, now: datetime) -> bool:
    """A lead «hangs» once it could have been handled: a web request right
    away, an own lead after the pause for the first note of the call."""
    if row["kind"] == "form":
        return True
    return now - row["created_at"] >= timedelta(minutes=repo.OWN_LEAD_GRACE_MINUTES)


async def manager_speed(db: AsyncSession, *, workspace_id: uuid.UUID, tz: str | None) -> dict:
    """Per manager, today and the last 7 days: web requests until the first
    comment, own leads until the first comment after the pause. Both in
    calendar and in working hours; leads handed out from the base are not
    counted. Unanswered leads of the last 30 days are listed separately."""
    zone_name = _tz(tz)
    zone = ZoneInfo(zone_name)
    now = datetime.now(timezone.utc)
    today = now.astimezone(zone).date()
    week_from_day = today - timedelta(days=_PERIOD_DAYS["week"])
    day_start = datetime.combine(today, datetime.min.time(), zone)
    week_start = datetime.combine(week_from_day, datetime.min.time(), zone)
    hanging_from = datetime.combine(
        today - timedelta(days=SPEED_HANGING_DAYS - 1), datetime.min.time(), zone
    )

    rows = await repo.manager_speed_rows(db, workspace_id=workspace_id, from_=hanging_from)

    by_manager: dict[uuid.UUID, list[dict]] = {}
    for r in rows:
        by_manager.setdefault(r["manager_id"], []).append(r)

    def period(items: list[dict]) -> dict:
        return {
            "forms": _speed_stats([r for r in items if r["kind"] == "form"], now),
            "own": _speed_stats([r for r in items if r["kind"] == "own"], now),
        }

    week_days = [week_from_day + timedelta(days=i) for i in range((today - week_from_day).days + 1)]

    def days(items: list[dict]) -> list[dict]:
        """Median working hours per local day of the week, by the day a lead
        came in — for the mini chart. None where nobody was handled."""
        out = []
        for d in week_days:
            on_day = [r for r in items if r["created_at"].astimezone(zone).date() == d]
            out.append({
                "day": d,
                "forms": _speed_stats([r for r in on_day if r["kind"] == "form"], now)["median_work_hours"],
                "own": _speed_stats([r for r in on_day if r["kind"] == "own"], now)["median_work_hours"],
            })
        return out

    managers = []
    for mid, all_items in by_manager.items():
        items = [r for r in all_items if r["created_at"] >= week_start]
        hanging = sorted(
            (r for r in all_items if r["handled_at"] is None and _is_due(r, now)),
            key=lambda r: r["created_at"],
        )
        if not items and not hanging:
            continue  # only old, already handled leads — nothing to show
        by_kind = {k: [r for r in hanging if r["kind"] == k] for k in ("form", "own")}
        managers.append({
            "manager_id": mid,
            "name": all_items[0]["manager_name"],
            "today": period([r for r in items if r["created_at"] >= day_start]),
            "week": period(items),
            "days": days(items),
            "hanging_total": {k: len(v) for k, v in by_kind.items()},
            "hanging": [
                {
                    "lead_id": r["lead_id"],
                    "company_name": r["company_name"],
                    "kind": r["kind"],
                    "hours": _hours(now - r["created_at"]),
                }
                for k in ("form", "own")
                for r in by_kind[k][:SPEED_HANGING_PREVIEW]
            ],
        })
    managers.sort(key=lambda m: m["name"])

    return {
        "timezone": zone_name,
        "today": today,
        "week_from": week_from_day,
        "managers": managers,
    }


async def brands(db: AsyncSession, *, workspace_id: uuid.UUID) -> dict:
    return await repo.brand_counts(db, workspace_id=workspace_id)


# «Города и продукты» counts leads that came in over roughly the last three
# months, not the whole base: the old base would drown out recent demand.
CITIES_PRODUCTS_DAYS = 90


async def cities_products(db: AsyncSession, *, workspace_id: uuid.UUID) -> dict:
    from_ = datetime.now(timezone.utc) - timedelta(days=CITIES_PRODUCTS_DAYS)
    leads, submissions = await repo.leads_for_city_product_stats(
        db, workspace_id=workspace_id, from_=from_
    )
    form_city: dict[uuid.UUID, str] = {}
    form_products: dict[uuid.UUID, set[str]] = {}
    for sub in submissions:  # newest first: setdefault keeps the latest city
        city = normalize_city(city_from_payload(sub.raw_payload))
        if city:
            form_city.setdefault(sub.lead_id, city)
        form_products.setdefault(sub.lead_id, set()).update(
            products_from_payload(sub.raw_payload)
        )

    cities: Counter[str] = Counter()
    products: Counter[str] = Counter()
    no_city = no_product = 0
    for lead in leads:
        city = normalize_city(lead.city) or form_city.get(lead.id)
        if city:
            cities[city] += 1
        else:
            no_city += 1
        # A lead interested in two models counts once under each.
        found = find_products(lead.deal_equipment, lead.deal_brand) | form_products.get(
            lead.id, set()
        )
        if found:
            products.update(found)
        else:
            no_product += 1

    return {
        "from_date": from_.date(),
        "total": len(leads),
        "cities": [
            {"name": name, "count": count}
            for name, count in sorted(cities.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "no_city": no_city,
        "products": [{"name": name, "count": products[name]} for name in PRODUCTS],
        "no_product": no_product,
    }


async def attention(db: AsyncSession, *, workspace_id: uuid.UUID) -> dict:
    stuck = await repo.stuck_leads(db, workspace_id=workspace_id)
    managers = await repo.manager_load(db, workspace_id=workspace_id)
    oldest_days_idle = max((s["days_idle"] for s in stuck), default=0)
    return {"stuck": stuck, "managers": managers, "oldest_days_idle": oldest_days_idle}


async def managers(
    db: AsyncSession, *, workspace_id: uuid.UUID, period: str, tz: str | None = None
) -> dict:
    """Per-manager work + result metrics for the CEO/head dashboard."""
    from_ = _period_start(period, valid=MANAGER_PERIODS, tz=tz)
    now = datetime.now(timezone.utc)
    daily_from = local_day_start(tz, days_back=13)

    roster = await repo.manager_roster(db, workspace_id=workspace_id)
    if not roster:
        return {
            "period": period,
            "totals": {
                "active_minutes": 0,
                "new_leads": 0,
                "actions": 0,
                "kp_sent": 0,
                "stuck": 0,
            },
            "alerts": [],
            "managers": [],
        }

    user_ids = [r["user_id"] for r in roster]

    active_minutes = await presence_repo.active_minutes_range(
        db, workspace_id=workspace_id, user_ids=user_ids, from_=from_, to=now
    )
    new_leads = await repo.new_leads_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids, from_=from_, to=now
    )
    actions = await repo.actions_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids, from_=from_, to=now
    )
    kp_sent = await team_repo.kp_sent_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids, from_=from_, to=now
    )
    stage_moves = await team_repo.leads_moved_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids, from_=from_, to=now
    )
    tasks_done = await team_repo.tasks_completed_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids, from_=from_, to=now
    )
    comments = await repo.comments_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids, from_=from_, to=now
    )
    tasks_overdue = await repo.tasks_overdue_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids
    )
    portfolio = await repo.portfolio_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids
    )
    last_active = await team_repo.last_active_per_user(
        db, workspace_id=workspace_id, user_ids=user_ids
    )
    # The 14-day activity chart is drawn only when there is a single manager
    # (the spotlight card); a table of several never shows it.
    active_daily = (
        await presence_repo.active_daily(
            db, workspace_id=workspace_id, user_id=user_ids[0], from_=daily_from, to=now,
            tz=_tz(tz),
        )
        if len(user_ids) == 1
        else []
    )

    empty_portfolio = {"in_work": 0, "stuck": 0, "oldest_stuck_days": 0, "no_next_step": 0}
    managers_out: list[dict] = []
    alerts: list[dict] = []

    for r in roster:
        uid = r["user_id"]
        port = portfolio.get(uid, empty_portfolio)
        mins = active_minutes.get(uid, 0)
        nl = new_leads.get(uid, 0)
        act = actions.get(uid, 0)
        kp = kp_sent.get(uid, 0)
        # «Был активен» — про присутствие в CRM, а не про работу с лидами,
        # поэтому берём самый свежий сигнал, а не первый непустой. Раньше тут
        # стоял `or`: любое действие по лиду полностью перекрывало дату входа,
        # и менеджер, который сидит в CRM каждый день, но давно не трогал
        # лидов, попадал в алерт «не заходил N дней». last_login_at обновляется
        # на каждом запросе, включая пинг трекера активного времени, — он и
        # есть самая надёжная отметка присутствия.
        seen = [t for t in (last_active.get(uid), r["last_login_at"]) if t is not None]
        last_active_at = max(seen) if seen else None
        managers_out.append({
            "user_id": uid,
            "name": r["name"],
            "role": r["role"],
            "active_minutes": mins,
            "active_daily": active_daily,  # filled only for a single manager
            "new_leads": nl,
            "actions": act,
            "kp_sent": kp,
            "comments": comments.get(uid, 0),
            "stage_moves": stage_moves.get(uid, 0),
            "tasks_done": tasks_done.get(uid, 0),
            "tasks_overdue": tasks_overdue.get(uid, 0),
            "in_work": port["in_work"],
            "stuck": port["stuck"],
            "oldest_stuck_days": port["oldest_stuck_days"],
            "no_next_step": port["no_next_step"],
            "last_active_at": last_active_at,
        })

        stuck_n = port["stuck"]
        if stuck_n > 0:
            alerts.append({
                "type": "stuck",
                "user_id": uid,
                "name": r["name"],
                "count": stuck_n,
            })
        silent = last_active_at is None or (now - last_active_at) >= timedelta(hours=48)
        # Молчание важно только у того, кто ведёт сделки: сотрудник без своих
        # лидов, который не заходит, ничего не тормозит.
        if silent and port["in_work"] > 0:
            # None = ни разу не входил: экран пишет «ещё ни разу не заходил».
            days = (
                None
                if last_active_at is None
                else int((now - last_active_at).total_seconds() // 3600) // 24
            )
            alerts.append({
                "type": "silent",
                "user_id": uid,
                "name": r["name"],
                "days": days,
            })

    managers_out.sort(key=lambda m: (-m["active_minutes"], m["name"]))

    totals = {
        "active_minutes": sum(m["active_minutes"] for m in managers_out),
        "new_leads": sum(m["new_leads"] for m in managers_out),
        "actions": sum(m["actions"] for m in managers_out),
        "kp_sent": sum(m["kp_sent"] for m in managers_out),
        "stuck": sum(m["stuck"] for m in managers_out),
    }
    return {
        "period": period,
        "totals": totals,
        "alerts": alerts,
        "managers": managers_out,
    }
