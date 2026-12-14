"""Pydantic schemas for the company overview (CEO /today)."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel


class SourceBreakdown(BaseModel):
    source_id: uuid.UUID | None
    name: str  # «Без источника» for null
    is_paid: bool
    leads: int
    qualified: int
    conversion_pct: float  # qualified / leads * 100, 0 when leads == 0
    prev_leads: int  # leads in the prior comparable period — powers the WoW arrow


class DailyPoint(BaseModel):
    date: date
    source_id: uuid.UUID | None
    count: int


class CompanySummaryOut(BaseModel):
    period: str
    leads_today: int
    leads_yesterday: int
    leads_7d: int
    leads_7d_prior: int  # the 7 days before the trailing week — week-over-week delta
    avg_per_day_7d: float
    stuck_count: int  # past the first stage, no touch for 7+ days
    first_stage_idle_count: int  # still on the first stage, no touch for 7+ days
    ad_conversion_pct: float | None  # over paid sources in the period; None if no paid leads
    ad_conversion_pct_prior: float | None  # same metric over the prior comparable period
    sources: list[SourceBreakdown]
    daily: list[DailyPoint]  # last 14 days, per source


class StuckLead(BaseModel):
    lead_id: uuid.UUID
    company_name: str
    source_name: str | None
    manager_name: str | None
    stage_name: str | None  # stage the lead is stuck on — the "why" hint
    days_idle: int


class ManagerLoad(BaseModel):
    user_id: uuid.UUID
    name: str
    max_active_deals: int | None  # capacity ceiling → load% zones; None falls back to stuck>0
    in_work: int
    new_week: int
    stuck: int


class CompanyAttentionOut(BaseModel):
    stuck: list[StuckLead]
    managers: list[ManagerLoad]
    oldest_days_idle: int  # MAX(days_idle) across stuck leads, 0 when none


class ManagerAlert(BaseModel):
    type: str  # "silent" | "stuck"
    user_id: uuid.UUID
    name: str
    days: int | None = None
    count: int | None = None


class ManagerDailyPoint(BaseModel):
    date: date
    minutes: int


class ManagerRow(BaseModel):
    user_id: uuid.UUID
    name: str
    role: str
    active_minutes: int
    active_daily: list[ManagerDailyPoint]
    new_leads: int
    actions: int
    kp_sent: int
    comments: int = 0
    stage_moves: int
    tasks_done: int
    tasks_overdue: int
    in_work: int
    stuck: int
    oldest_stuck_days: int
    no_next_step: int = 0  # open deals with no open task
    last_active_at: datetime | None


class ManagerTotals(BaseModel):
    active_minutes: int
    new_leads: int
    actions: int
    kp_sent: int
    stuck: int


class CompanyManagersOut(BaseModel):
    period: str
    totals: ManagerTotals
    alerts: list[ManagerAlert]
    managers: list[ManagerRow]


class InflowPoint(BaseModel):
    bucket: date  # local day, or the first day of a local month
    source: str
    count: int


class InflowSource(BaseModel):
    name: str
    is_paid: bool
    is_manual: bool  # «Вручную и загрузка базы» — no source and no web form
    total: int  # over the 12-month window


class ReactionWindow(BaseModel):
    total: int  # incoming leads that arrived in the window
    touched: int  # of them, how many got a first touch
    median_hours: float | None  # median hours to the first touch; None if nobody was touched
    within_hour: int  # touched within an hour


class WaitingLead(BaseModel):
    lead_id: uuid.UUID
    company_name: str
    source: str
    hours: float  # since the lead arrived


class InflowReaction(BaseModel):
    current: ReactionWindow  # last 30 days
    previous: ReactionWindow  # the 30 days before
    waiting_count: int  # incoming leads of the last 30 days with no touch yet
    waiting: list[WaitingLead]  # the oldest of them, up to 5


class CompanyBrandsOut(BaseModel):
    aeromilk: int
    drinkx: int
    no_brand: int


class NamedCount(BaseModel):
    name: str
    count: int


class CompanyCitiesProductsOut(BaseModel):
    from_date: date  # leads created on or after this day are counted
    total: int
    cities: list[NamedCount]  # most leads first
    no_city: int
    products: list[NamedCount]  # fixed order; one lead may count under several
    no_product: int


class CompanyInflowOut(BaseModel):
    timezone: str
    today: date  # the user's local date — the client zero-fills ranges from it
    days: list[InflowPoint]  # last 62 local days
    months: list[InflowPoint]  # last 12 local months
    sources: list[InflowSource]  # real sources by volume, manual bucket last
    reaction: InflowReaction  # web-form and paid-source leads only


class SpeedStats(BaseModel):
    total: int  # leads that came in / were created in the period
    handled: int  # of them, with the comment that counts
    hanging: int  # due but with no such comment yet
    median_hours: float | None  # calendar hours to that comment; None if none handled
    median_work_hours: float | None  # the same in working hours (Mon–Fri 9–19 MSK)


class SpeedPeriod(BaseModel):
    forms: SpeedStats  # web-form requests: until the first comment
    own: SpeedStats  # leads the manager created: until the first comment after 30 min


class HangingLead(BaseModel):
    lead_id: uuid.UUID
    company_name: str
    kind: str  # "form" | "own"
    hours: float  # since the lead came in


class SpeedDay(BaseModel):
    day: date  # local day of the current week, Monday first
    forms: float | None  # median working hours for requests that came that day
    own: float | None  # the same for own leads


class ManagerSpeedRow(BaseModel):
    manager_id: uuid.UUID
    name: str
    today: SpeedPeriod
    week: SpeedPeriod
    days: list[SpeedDay]  # the last 7 local days, today last
    # Unanswered leads of the last 30 days: the count per kind and the oldest
    # five of each kind.
    hanging_total: dict[str, int] = {"form": 0, "own": 0}
    hanging: list[HangingLead]


class CompanyManagerSpeedOut(BaseModel):
    timezone: str
    today: date
    week_from: date  # first of the last 7 local days
    managers: list[ManagerSpeedRow]  # only managers with leads this week


class BudgetTierOut(BaseModel):
    key: str = ""  # contract | close | thinking
    label: str = ""
    deals: int = 0
    with_amount: int = 0
    amount: float = 0.0  # только продажи (разовая сумма)
    rental_mrr: float = 0.0  # аренда, ₽ в месяц — с продажами не складывается


class BudgetMonthOut(BaseModel):
    month: date | None = None  # None = месяц не указан
    contract: float = 0.0
    close: float = 0.0
    thinking: float = 0.0


class BudgetGapOut(BaseModel):
    lead_id: uuid.UUID
    company_name: str = ""
    stage_name: str = ""
    tier: str = ""
    manager_name: str | None = None
    has_amount: bool = False
    has_month: bool = False


class BudgetSuggestionOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    company_name: str = ""
    stage_name: str = ""
    amount: float | None = None
    quantity: int | None = None
    close_month: date | None = None
    quote: str = ""
    # Когда написан комментарий с цитатой; у старых подсказок пусто.
    quote_at: datetime | None = None


class BudgetSuggestionDecisionOut(BaseModel):
    status: str = ""  # accepted | dismissed
    lead_id: uuid.UUID


class CompanyBudgetOut(BaseModel):
    total_amount: float = 0.0
    total_rental_mrr: float = 0.0
    tiers: list[BudgetTierOut] = []
    months: list[BudgetMonthOut] = []
    gaps: list[BudgetGapOut] = []
    gaps_total: int = 0
    suggestions: list[BudgetSuggestionOut] = []
    suggestions_total: int = 0
