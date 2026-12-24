// TypeScript types mirroring backend Pydantic schemas.

export type DealType =
  | "enterprise_direct"
  | "qsr"
  | "distributor_partner"
  | "raw_materials"
  | "private_small"
  | "service_repeat";

export type CommercialModel = "sale" | "rental";

export const DEAL_BRANDS = ["AeroMilk", "DrinkX"] as const;
export type DealBrand = (typeof DEAL_BRANDS)[number];

export type ContactRoleType =
  | "economic_buyer"
  | "champion"
  | "technical"
  | "operational";

export type ContactConfidence = "low" | "medium" | "high";
export type ContactVerifiedStatus = "to_verify" | "verified" | "invalid";
export type Priority = "A" | "B" | "C" | "D";
export type AssignmentStatus = "pool" | "assigned" | "transferred";

export interface Stage {
  id: string;
  pipeline_id: string;
  name: string;
  position: number;
  color: string;
  rot_days: number;
  probability: number;
  is_won: boolean;
  is_lost: boolean;
  gate_criteria_json: string[];
}

export interface Pipeline {
  id: string;
  workspace_id: string;
  name: string;
  type: string;
  position: number;
  stages: Stage[];
  // `is_default` removed in Sprint 2.4 G1 (backend dropped the
  // column via migration 0017). Compare pipeline.id to
  // me.workspace.default_pipeline_id to render the «по умолчанию»
  // badge.
}

// ---- Pipeline write shapes (Sprint 2.3 G3) ----
//
// Mirrors apps/api/app/pipelines/schemas.py — StageIn / PipelineCreateIn /
// PipelineUpdateIn. The PipelineEditor's «Цель (дней)» row label binds
// to `rot_days` (the existing rotting threshold) rather than a new
// `target_dwell_days` column — adding a separate column is a 2.4+
// schema change and the rot_days semantics already match what the
// editor surfaces.

export interface StageIn {
  /** Existing stage — keeps its leads; omitted for a new stage. */
  id?: string;
  name: string;
  position: number;
  color?: string;
  rot_days?: number;
  probability?: number;
  is_won?: boolean;
  is_lost?: boolean;
  gate_criteria_json?: string[];
}

export interface PipelineCreateIn {
  name: string;
  type?: string;
  stages: StageIn[];
}

export interface PipelineUpdateIn {
  name?: string;
  type?: string;
  stages?: StageIn[];
}

// Structured 409 detail emitted by DELETE /api/pipelines/{id} when the
// pipeline can't be safely removed. The router carries either
// `pipeline_has_leads` (with a lead_count) or `pipeline_is_default`.
export type PipelineDeleteConflict =
  | { code: "pipeline_has_leads"; lead_count: number; message: string }
  | { code: "pipeline_is_default"; message: string };

export interface LeadOut {
  id: string;
  workspace_id: string;
  pipeline_id: string | null;
  stage_id: string | null;
  company_name: string;
  segment: string | null;
  city: string | null;
  country: string | null;
  address: string | null;
  email: string | null;
  phone: string | null;
  website: string | null;
  inn: string | null;
  source: string | null;
  source_id: string | null;
  tags_json: string[];
  deal_type: DealType | null;
  priority: Priority | null;
  score: number;
  fit_score: number | null;
  blocker: string | null;
  next_step: string | null;
  next_action_at: string | null;
  assignment_status: AssignmentStatus;
  assigned_to: string | null;
  assigned_at: string | null;
  transferred_from: string | null;
  transferred_at: string | null;
  is_rotting_stage: boolean;
  is_rotting_next_step: boolean;
  last_activity_at: string | null;
  archived_at: string | null;
  won_at: string | null;
  lost_at: string | null;
  lost_reason: string | null;
  // Primary contact pin (Sprint Lead Card Redesign).
  primary_contact_id: string | null;
  primary_contact_name: string | null;
  // Sprint 3.6 G1 — landing-form attribution. Backend resolves these
  // at the read path; they are read-only on the frontend.
  source_form_id: string | null;
  source_form_name: string | null;
  latest_utm: Record<string, string> | null;
  // Open work counters, surfaced on the pipeline card. Splits
  // (manager-kind = task) vs (auto_email / ai_hint = followup).
  open_followups_count: number;
  open_tasks_count: number;
  // Deal-value strip (Sprint Lead Card v2).
  commercial_model: CommercialModel | null;
  deal_amount: number | string | null;
  /** Позиции поставки — источник правды. deal_quantity / deal_equipment —
   *  сводка по ним (сумма штук, оборудование через запятую). */
  deal_items?: DealItem[];
  deal_quantity: number | null;
  deal_equipment: string | null;
  deal_brand: DealBrand | null;
  /** Ожидаемый месяц подписания, YYYY-MM-01. */
  expected_close_month: string | null;
  // Russian label derived from `priority` letter server-side via
  // `app.leads.scoring.priority_label`. The LeadCard reads this
  // instead of the raw letter so the UI never has to translate.
  priority_label: string | null;
  // Sprint 3.7 G1 — TRUE on AI auto-created leads. Surfaced as a pill
  // in /leads-pool with one-click confirm / reject buttons.
  needs_review: boolean;
  // Days on the current stage — populated on the single-lead read path.
  current_stage_days: number | null;
  created_at: string;
  updated_at: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  ai_data?: Record<string, any> | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  pilot_contract_json?: Record<string, any> | null;
}

export interface LeadCreate {
  company_name: string;
  segment?: string | null;
  city?: string | null;
  email?: string | null;
  phone?: string | null;
  deal_type?: DealType | null;
  priority?: Priority | null;
  pipeline_id?: string | null;
  stage_id?: string | null;
  // Sprint 3.3: optional company link. Backend copies
  // `companies.name` → `leads.company_name` when set, so the snapshot
  // stays in sync from the start.
  company_id?: string | null;
  // Sprint CEO G2: «откуда появился лид» — FK into the lead_sources dictionary.
  source_id?: string | null;
}

/** Lead-source dictionary row (Sprint CEO G1). */
export interface LeadSource {
  id: string;
  name: string;
  is_active: boolean;
  is_paid: boolean;
  is_system: boolean;
  sort_order: number;
  /** «Метка с сайта»: заявка с таким utm_source получает этот источник. */
  utm_key: string | null;
}

export interface LeadSourceCreate {
  name: string;
  is_paid?: boolean;
  sort_order?: number;
  utm_key?: string | null;
}

export interface LeadSourceUpdate {
  name?: string;
  is_active?: boolean;
  is_paid?: boolean;
  sort_order?: number;
  /** "" снимает метку. */
  utm_key?: string;
}

/** CEO overview (Sprint CEO G4/G5). */
export interface SourceBreakdown {
  source_id: string | null;
  name: string;
  is_paid: boolean;
  leads: number;
  qualified: number;
  conversion_pct: number;
  prev_leads: number;
}

export interface DailyPoint {
  date: string; // ISO date
  source_id: string | null;
  count: number;
}

/** One bar segment of `/company/inflow`: new leads in a local day or month. */
export interface InflowPoint {
  bucket: string; // YYYY-MM-DD — the day, or the first day of the month
  source: string;
  count: number;
}

export interface InflowSource {
  name: string;
  is_paid: boolean;
  /** «Вручную и загрузка базы» — no lead source and no web form. */
  is_manual: boolean;
  total: number; // over the 12-month window
}

export interface ReactionWindow {
  total: number; // incoming leads that arrived in the window
  touched: number; // of them, how many got a first touch
  median_hours: number | null; // null when nobody was touched
  within_hour: number;
}

export interface WaitingLead {
  lead_id: string;
  company_name: string;
  source: string;
  hours: number; // since the lead arrived
}

/** Speed of the first touch on incoming (web-form / paid-source) leads. */
export interface InflowReaction {
  current: ReactionWindow; // last 30 days
  previous: ReactionWindow; // the 30 days before
  waiting_count: number;
  waiting: WaitingLead[]; // oldest untouched, up to 5
}

/** «Голос клиентов» — AI tags on manager comments, summed per category. */
export interface VoiceQuote {
  lead_id: string;
  company_name: string;
  author: string | null;
  quote: string;
  at: string;
}

export interface VoiceItem {
  key: string; // category key, or "competitor:<name>"
  label: string;
  leads: number; // distinct leads in the period
  previous: number; // the same for the period before
  quotes: VoiceQuote[]; // newest first, up to 5
}

export interface VoiceGroup {
  group: "objection" | "question" | "interest" | "competitor" | "contact";
  label: string;
  items: VoiceItem[];
}

/** `/company/digest` — «Сводка за 5 дней». */
export interface DigestItem {
  client: string | null; // null in digests written before the label existed
  text: string;
  leads: { id: string; company_name: string }[];
  /** Дата последнего комментария, по которому написана строка. */
  last_comment_at?: string | null;
  /** Комментарий появился после предыдущей сводки. */
  is_new?: boolean;
}

export type BudgetTierKey = "contract" | "close" | "thinking";

export interface CompanyBudget {
  /** Только продажи (разовые суммы). Аренда — отдельно, в total_rental_mrr. */
  total_amount: number;
  /** Аренда, ₽ в месяц. С продажами не складывается. */
  total_rental_mrr?: number;
  tiers: {
    key: BudgetTierKey;
    label: string;
    deals: number;
    with_amount: number;
    amount: number;
    rental_mrr?: number;
  }[];
  /** month — первое число месяца (YYYY-MM-DD); null — месяц не указан. */
  months: { month: string | null; contract: number; close: number; thinking: number }[];
  gaps: {
    lead_id: string;
    company_name: string;
    stage_name: string;
    tier: BudgetTierKey;
    manager_name: string | null;
    has_amount: boolean;
    has_month: boolean;
  }[];
  gaps_total: number;
  /** Подсказки ИИ из комментариев — ждут, пока руководитель примет или скроет. */
  suggestions?: BudgetSuggestion[];
  suggestions_total?: number;
}

export interface BudgetSuggestion {
  id: string;
  lead_id: string;
  company_name: string;
  stage_name: string;
  amount: number | null;
  quantity: number | null;
  close_month: string | null;
  quote: string;
  /** Когда написан комментарий с цитатой; у старых подсказок нет. */
  quote_at?: string | null;
}

export interface CompanyDigest {
  digest: {
    created_at: string;
    period_from: string;
    period_to: string;
    comments: number;
    leads: number;
    sections: { key: string; title: string; items: DigestItem[] }[];
  } | null;
  stale: boolean;
  new_leads_from: string;
  new_leads: {
    id: string;
    company_name: string;
    city: string | null;
    source: string | null;
    manager: string | null;
    created_at: string;
  }[];
}

export interface CompanyVoice {
  period: "week" | "month";
  days: number;
  groups: VoiceGroup[];
  lost_reasons: { reason: string; count: number }[];
  comments_total: number;
  comments_pending: number;
  last_scan_at: string | null;
}

/** One kind of lead in one period of «Скорость обработки». */
export interface SpeedStats {
  total: number; // came in / were created in the period
  handled: number; // with the comment that counts
  hanging: number; // due but with no such comment yet
  median_hours: number | null; // calendar hours
  median_work_hours: number | null; // working hours, Mon–Fri 9–19 MSK
}

export interface SpeedPeriod {
  forms: SpeedStats; // web requests: until the first comment
  own: SpeedStats; // leads the manager created: until the first comment after 30 min
}

export interface HangingLead {
  lead_id: string;
  company_name: string;
  kind: "form" | "own";
  hours: number; // since the lead came in
}

export interface SpeedDay {
  day: string; // YYYY-MM-DD, Monday … today
  forms: number | null; // median working hours for requests that came that day
  own: number | null;
}

export interface ManagerSpeedRow {
  manager_id: string;
  name: string;
  today: SpeedPeriod;
  week: SpeedPeriod;
  days: SpeedDay[]; // the last 7 local days, today last
  /** Unanswered leads of the last 30 days, per kind. */
  hanging_total: { form: number; own: number };
  hanging: HangingLead[]; // oldest five of each kind
}

/** `/company/manager-speed` — handling speed per manager, today and this week. */
export interface CompanyManagerSpeed {
  timezone: string;
  today: string; // YYYY-MM-DD
  week_from: string; // first of the last 7 local days, YYYY-MM-DD
  managers: ManagerSpeedRow[];
}

/** `/company/inflow` — new leads by day (62 days) and month (12), per source. */
export interface CompanyInflow {
  timezone: string;
  today: string; // the user's local date, YYYY-MM-DD
  days: InflowPoint[];
  months: InflowPoint[];
  sources: InflowSource[];
  reaction: InflowReaction;
}

/** `/company/brands` — active leads per brand. */
export interface CompanyCitiesProducts {
  from_date: string; // YYYY-MM-DD — leads created since this day
  total: number;
  cities: { name: string; count: number }[];
  no_city: number;
  products: { name: string; count: number }[];
  no_product: number;
}

export interface CompanyBrands {
  aeromilk: number;
  drinkx: number;
  no_brand: number;
}

export interface CompanySummary {
  period: string;
  leads_today: number;
  leads_yesterday: number;
  leads_7d: number;
  leads_7d_prior: number;
  avg_per_day_7d: number;
  /** Дальше первого этапа и без действий 7+ дней. */
  stuck_count: number;
  /** Ещё на первом этапе и без действий 7+ дней — считаются отдельно. */
  first_stage_idle_count: number;
  ad_conversion_pct: number | null;
  ad_conversion_pct_prior: number | null;
  sources: SourceBreakdown[];
  daily: DailyPoint[];
}

// ── CEO /today: manager activity («труд ↔ результат») ──────────────
export type ManagerPeriod = "day" | "week" | "month";

export interface ManagerDailyPoint {
  date: string; // ISO date
  minutes: number;
}

export interface ManagerRow {
  user_id: string;
  name: string;
  role: string;
  active_minutes: number;
  active_daily: ManagerDailyPoint[];
  new_leads: number;
  actions: number;
  kp_sent: number;
  comments: number;
  stage_moves: number;
  tasks_done: number;
  tasks_overdue: number;
  in_work: number;
  stuck: number;
  oldest_stuck_days: number;
  /** Сделки без открытой задачи — следующий шаг не запланирован. */
  no_next_step: number;
  last_active_at: string | null;
}

export interface ManagerTotals {
  active_minutes: number;
  new_leads: number;
  actions: number;
  kp_sent: number;
  stuck: number;
}

export interface ManagerAlert {
  type: "silent" | "stuck";
  user_id: string;
  name: string;
  days?: number | null;
  count?: number | null;
}

export interface CompanyManagers {
  period: ManagerPeriod;
  totals: ManagerTotals;
  alerts: ManagerAlert[];
  managers: ManagerRow[];
}

export interface LeadUpdate {
  company_name?: string;
  segment?: string | null;
  city?: string | null;
  country?: string | null;
  address?: string | null;
  email?: string | null;
  phone?: string | null;
  deal_type?: DealType | null;
  priority?: Priority | null;
  score?: number;
  blocker?: string | null;
  next_step?: string | null;
  stage_id?: string | null;
  /** Manager-editable AI brief narrative; merged into ai_data server-side. */
  company_profile?: string | null;
}

/**
 * Одна строка списочного ответа (`GET /leads`, `/leads/pool`, `/leads/trash`)
 * — backend отдаёт там `LeadListItemOut`, а не полный `LeadOut`.
 *
 * Тонкая схема специально: `ai_data` (до 50 КБ на лид), `agent_state` и
 * `current_stage_days` в списке не приходят. Раньше `items` был типизирован
 * как `LeadOut[]`, и компонент, читавший из строки `ai_data`, компилировался
 * молча, а в рантайме получал undefined (ARCH-03 DRIFT-1). Поля, которых нет
 * в ответе, не должны быть в типе — тогда следующий такой читатель упадёт на
 * typecheck, а не в глазах у руководителя.
 *
 * Полную карточку даёт `GET /leads/{id}`.
 */
export type LeadListItem = Omit<LeadOut, "ai_data" | "pilot_contract_json" | "current_stage_days"> & {
  /**
   * `ai_data.auto_create_confidence` отдельным числом — всё, что списку
   * нужно от AI-payload'а (бейдж «AI создал · N%»). `null` — карточку
   * создал не AI.
   */
  ai_confidence: number | null;
  /** Когда лид удалён; заполнено только у строк GET /leads/trash. */
  deleted_at?: string | null;
  /** Только GET /leads: срок ближайшей открытой задачи (null — без срока или задач нет). */
  next_task_due_at?: string | null;
  /** Только GET /leads: есть ли открытая задача (в том числе без срока). */
  has_open_task?: boolean;
  /** Только GET /leads: телефон основного контакта. */
  primary_contact_phone?: string | null;
};

export interface LeadListOut {
  items: LeadListItem[];
  total: number;
  page: number;
  page_size: number;
}

/** One row of «Каналы привлечения» — leads grouped by UTM source.
 *  `source` is null for direct / unattributed leads. */
export interface UtmSourceStat {
  source: string | null;
  leads: number;
  won: number;
  won_sum: number; // sale (one-off) revenue — plan 025
  won_rental_mrr?: number; // rental monthly recurring — plan 025
}

/** One row of «Где застревают сделки» — dwell stats for one active stage.
 *  `*_days` are null when no lead has completed the stage yet. */
export interface StageDwellStat {
  stage_id: string;
  stage_name: string;
  position: number;
  completed_count: number;
  avg_days: number | null;
  median_days: number | null;
  p90_days: number | null;
  stuck_count: number;
}

/** Прогноз по всей доступной выборке (`GET /leads/forecast`).
 *  Суммы считает сервер — страница их не пересобирает из списка лидов. */
export interface ForecastStageBar {
  stage_id: string;
  name: string;
  total: number;
  count: number;
}

export interface ForecastAtRiskDeal {
  id: string;
  company_name: string;
  amount: number;
  overdue_days: number;
  stage_name: string;
}

export interface ForecastSummary {
  pipeline_total: number;
  weighted_total: number;
  at_risk_total: number;
  won_recent: number;
  stage_bars: ForecastStageBar[];
  at_risk_deals: ForecastAtRiskDeal[];
}

/** A manager's active-deal portfolio (`GET /team/{id}/portfolio`). */
export interface ManagerPortfolio {
  user_id: string;
  name: string;
  email: string;
  kpi: {
    active_count: number;
    total_amount: number; // sale (one-off) potential — plan 025
    rental_mrr?: number; // rental monthly recurring — plan 025
    total_quantity: number;
    avg_amount: number | null;
    new_7d: number;
    new_30d: number;
    at_risk_count: number;
    at_risk_amount: number;
  };
  by_segment: { segment: string; count: number; amount: number; quantity: number }[];
  by_stage: { stage_id: string; stage_name: string; position: number; count: number; amount: number }[];
  by_priority: { priority: string; label: string; count: number; amount: number }[];
  top_deals: { lead_id: string; company_name: string; segment: string | null; amount: number }[];
}

export interface SprintCreateIn {
  cities: string[];
  segment?: string | null;
  limit?: number | null;
}

export interface SprintCreateOut {
  claimed_count: number;
  requested: number;
  items: LeadOut[];
}

export interface MoveStageIn {
  stage_id: string;
  gate_skipped?: boolean;
  skip_reason?: string | null;
  lost_reason?: string | null;
}

export interface GateViolationOut {
  code: string;
  message: string;
  hard: boolean;
}

export interface MoveStageBlockedDetail {
  message: string;
  violations: GateViolationOut[];
}

/**
 * Тело ответа 409 на смену этапа. FastAPI заворачивает его в `detail`:
 * `{ detail: { message, violations } }`. Экраны читали `message` и
 * `violations` с верхнего уровня и не находили — список невыполненных
 * условий не показывался никогда (BUG-16).
 */
export function gateBlockDetail(body: unknown): Partial<MoveStageBlockedDetail> | null {
  if (!body || typeof body !== "object") return null;
  const raw = body as Partial<MoveStageBlockedDetail> & { detail?: unknown };
  if (raw.detail && typeof raw.detail === "object") {
    return raw.detail as Partial<MoveStageBlockedDetail>;
  }
  return raw;
}

// LeadUpdate extended with pilot and next_action_at
export interface LeadUpdateExtended extends LeadUpdate {
  next_action_at?: string | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  pilot_contract_json?: Record<string, any> | null;
  website?: string | null;
  inn?: string | null;
}

// ---- Contacts ----

export interface ContactOut {
  id: string;
  lead_id: string;
  name: string;
  title: string | null;
  role_type: ContactRoleType | null;
  email: string | null;
  phone: string | null;
  telegram_url: string | null;
  linkedin_url: string | null;
  source: string | null;
  confidence: ContactConfidence;
  verified_status: ContactVerifiedStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ContactCreate {
  name: string;
  title?: string | null;
  role_type?: ContactRoleType | null;
  email?: string | null;
  phone?: string | null;
  telegram_url?: string | null;
  linkedin_url?: string | null;
  source?: string | null;
  confidence?: ContactConfidence;
  verified_status?: ContactVerifiedStatus;
  notes?: string | null;
}

export interface ContactUpdate {
  name?: string;
  title?: string | null;
  role_type?: ContactRoleType | null;
  email?: string | null;
  phone?: string | null;
  telegram_url?: string | null;
  linkedin_url?: string | null;
  source?: string | null;
  confidence?: ContactConfidence | null;
  verified_status?: ContactVerifiedStatus | null;
  notes?: string | null;
}

// ---- Activities ----

export interface ActivityOut {
  id: string;
  lead_id: string;
  user_id: string | null;
  assignee_user_id: string | null;
  type: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  payload_json: Record<string, any>;
  task_due_at: string | null;
  reminder_trigger_at: string | null;
  file_url: string | null;
  file_kind: string | null;
  channel: string | null;
  direction: string | null;
  subject: string | null;
  body: string | null;
  // Email-specific (Sprint 2.0)
  from_identifier: string | null;
  to_identifier: string | null;
  gmail_message_id: string | null;
  task_done: boolean;
  task_completed_at: string | null;
  archived_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ActivityCreate {
  type: string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  payload_json?: Record<string, any>;
  task_due_at?: string | null;
  reminder_trigger_at?: string | null;
  file_url?: string | null;
  file_kind?: string | null;
  channel?: string | null;
  direction?: string | null;
  subject?: string | null;
  body?: string | null;
}

export interface ActivityListOut {
  items: ActivityOut[];
  next_cursor: string | null;
}

// ---- My tasks (cross-lead, manager-entered only) ----

export interface MyTaskOut {
  id: string;
  /** Задача может не относиться к лиду («сдать отчёт за неделю»). */
  lead_id: string | null;
  lead_company_name: string | null;
  text: string;
  task_due_at: string | null;
  task_done: boolean;
  task_completed_at: string | null;
  created_at: string;
  /** Уже разрешённый исполнитель: явный, иначе владелец лида, иначе автор. */
  assignee_user_id: string | null;
  assignee_name: string | null;
  /**
   * Исполнитель, записанный в самой задаче, до применения лестницы. Пусто =
   * «делает владелец лида». Селектор «Поручить» работает именно с ним:
   * подставь туда вычисленного владельца — и первое же сохранение
   * превратит неявное назначение в явное.
   */
  explicit_assignee_user_id: string | null;
  author_user_id: string | null;
  author_name: string | null;
}

/** Размеры полной серверной выборки, а не загруженной страницы. */
export interface TaskCounts {
  total: number;
  open: number;
  done: number;
  overdue: number;
}

/** Ответ `/tasks`, `/me/tasks` и `/leads/{id}/tasks`. */
export interface TaskListOut {
  items: MyTaskOut[];
  /** Пусто — страница последняя. Курсор непрозрачный: вернуть как есть. */
  next_cursor: string | null;
  counts: TaskCounts;
}

export interface TaskCreateIn {
  text: string;
  task_due_at?: string | null;
  assignee_user_id?: string | null;
  lead_id?: string | null;
}

export interface TaskPatchIn {
  text?: string;
  task_due_at?: string | null;
  assignee_user_id?: string | null;
}

export type TaskStatusFilter = "all" | "open" | "done" | "overdue";

// ---- Раздача лидов из базы (POST /leads/assign) ----

/**
 * Описание выборки базы лидов в теле запроса — то, что backend читает
 * `LeadSelection.from_json` (`app/leads/selection.py`). Один и тот же набор
 * у экспорта и у «Выдать по фильтру»: тринадцать полей, а не три.
 *
 * Собирает его `poolFilterBody()` из состояния экрана — единственное место,
 * где фильтры превращаются в запрос (`lib/leads-pool-filters.ts`).
 */
export interface LeadSelectionBody {
  /** Область выборки. У базы лидов всегда `"pool"`. */
  assignment_status?: string;
  cities?: string[];
  countries?: string[];
  segments?: string[];
  priorities?: string[];
  tiers?: string[];
  deal_types?: string[];
  deal_brands?: string[];
  sources?: string[];
  tags?: string[];
  fit_min?: number | null;
  has_email?: boolean;
  has_phone?: boolean;
  form_id?: string | null;
  needs_review?: boolean;
  q?: string | null;
}

/**
 * Тело `POST /leads/assign`.
 *
 * Фильтр здесь — тот же `LeadSelectionBody`, что у списка и экспорта. До
 * этого тип описывал контракт до аудита G6 (`cities`, одиночный `segment`,
 * `fit_min`) — экран слал другое, потому что собирал payload через
 * `Record<string, unknown>` и типом не проверялся вовсе. Читающий `types.ts`
 * видел выборку, которой давно нет (ARCH-03 DRIFT-2).
 */
export type LeadAssignIn = LeadSelectionBody & {
  to_user_id: string;
  /** Явный режим: `ids` требует непустой `lead_ids`, `filter` — хотя бы один фильтр или limit. */
  mode: "ids" | "filter";
  /** В режиме `ids` пропускать карточки, которые уже кто-то взял (по умолчанию true). */
  only_pool?: boolean;
  lead_ids?: string[];
  limit?: number | null;
  comment?: string | null;
};

export interface LeadAssignOut {
  assigned_count: number;
  requested: number;
  skipped: number;
  items: LeadOut[];
}

// ---- Lead notes ----

export interface NoteOut {
  id: string;
  lead_id: string;
  text: string;
  created_at: string;
  updated_at: string;
  author_id: string | null;
  author_name: string;
}

// ---- Followups ----

export interface FollowupOut {
  id: string;
  lead_id: string;
  name: string;
  due_at: string | null;
  status: string;
  reminder_kind: string;
  notes: string | null;
  position: number;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface FollowupCreate {
  name: string;
  due_at?: string | null;
  status?: string;
  reminder_kind?: string;
  notes?: string | null;
  position?: number;
}

export interface FollowupUpdate {
  name?: string;
  due_at?: string | null;
  status?: string | null;
  reminder_kind?: string | null;
  notes?: string | null;
  position?: number | null;
}

export interface FollowupsPendingOut {
  pending_count: number;
  overdue_count: number;
}

// ---- Scoring ----

export interface ScoringCriterion {
  key: string;
  label: string;
  weight: number;
  max_value: number;
}

export const DEFAULT_SCORING_CRITERIA: ScoringCriterion[] = [
  { key: "scale_potential",       label: "Масштаб потенциала",       weight: 20, max_value: 5 },
  { key: "pilot_probability_90d", label: "Вероятность пилота 90д",   weight: 15, max_value: 5 },
  { key: "economic_buyer",        label: "Экономический покупатель", weight: 15, max_value: 5 },
  { key: "reference_value",       label: "Референсная ценность",     weight: 15, max_value: 5 },
  { key: "standard_product",      label: "Стандартный продукт",      weight: 10, max_value: 5 },
  { key: "data_readiness",        label: "Готовность данных",        weight: 10, max_value: 5 },
  { key: "partner_potential",     label: "Партнёрский потенциал",    weight: 10, max_value: 5 },
  { key: "budget_confirmed",      label: "Бюджет подтверждён",       weight: 5,  max_value: 5 },
];

// Quote catalog (Phase 1). Keep in sync with app/quote/models.py PRODUCT_CATEGORIES.
export const PRODUCT_CATEGORIES = [
  "station",
  "service",
  "install",
  "option",
  "other",
] as const;

export interface ProductOut {
  id: string;
  name: string;
  category: string;
  unit_price: number;
  is_active: boolean;
}

// Quote / КП (Phase 2 API → Phase 3 UI). Mirror app/quote/schemas.py.
export type QuoteStatus = "draft" | "sent" | "accepted" | "rejected";

export interface QuoteLineIn {
  product_id_ref: string | null;
  product_name: string;
  description: string | null;
  quantity: number;
  unit_price: number;
  line_discount_pct: number;
}

export interface QuoteLineOut {
  id: string;
  position: number;
  product_id_ref: string | null;
  product_name: string;
  description: string | null;
  quantity: number;
  unit_price: number;
  line_discount_pct: number;
  total: number;
}

export interface QuoteCreate {
  recipient_contact_id?: string | null;
  valid_until?: string | null;
  vat_rate?: number;
  discount?: number;
  lines?: QuoteLineIn[];
}

export interface QuoteUpdate {
  recipient_contact_id?: string | null;
  valid_until?: string | null;
  vat_rate?: number;
  discount?: number;
  lines?: QuoteLineIn[];
}

export interface QuoteOut {
  id: string;
  lead_id: string;
  number: string;
  status: QuoteStatus;
  recipient_contact_id: string | null;
  valid_until: string | null;
  vat_rate: number;
  discount: number;
  subtotal: number;
  total: number;
  sent_at: string | null;
  accepted_at: string | null;
  created_at: string;
  lines: QuoteLineOut[];
}

export interface QuoteListItemOut {
  id: string;
  number: string;
  status: QuoteStatus;
  total: number;
  valid_until: string | null;
  created_at: string;
}

export const DEFAULT_GATE_CRITERIA: Record<number, string[]> = {
  1: ["ICP соответствие подтверждено", "ЛПР идентифицирован", "Сегмент и тип сделки определены", "Приоритет A/B/C/D присвоен"],
  2: ["Проведён discovery-звонок (≥30 мин)", "Боль/потребность зафиксирована", "Бюджет предварительно обсуждён"],
  3: ["Solution fit подтверждён", "Pilot feasibility оценена", "Технический покупатель вовлечён"],
  4: ["КП отправлено", "ROI-расчёт согласован", "Следующий шаг назначен с датой"],
  5: ["Экономический покупатель идентифицирован", "Все стейкхолдеры вовлечены", "Внутренний чемпион активен"],
  6: ["Договор отправлен", "Юридическое согласование начато", "Пилот-план согласован"],
  7: ["Договор подписан", "Производство запущено", "Pilot Success Contract заполнен"],
  8: ["Оборудование доставлено", "Установка подтверждена", "Пилотные цели зафиксированы"],
  9: ["Пилот завершён", "KPI зафиксированы", "Решение о масштабировании принято"],
  10: [],
};

/** Одно значение фильтра и его размер в серверной выборке. */
export interface FacetValue {
  value: string;
  count: number;
}

/**
 * Значения фильтров базы лидов и их размеры — GET /leads/pool/facets.
 * Считаются на сервере по всей базе, а не по загруженной странице.
 */
export interface PoolFacets {
  cities: FacetValue[];
  countries: FacetValue[];
  segments: FacetValue[];
  priorities: FacetValue[];
  tiers: FacetValue[];
  deal_types: FacetValue[];
  deal_brands: FacetValue[];
  sources: FacetValue[];
  tags: FacetValue[];
  total: number;
}

/**
 * Порог tier для показа. Источник правды — бэкенд
 * (`app/leads/selection.py`), он же отбирает по tier; здесь значения
 * нужны только чтобы нарисовать бейдж у уже полученной строки.
 */
export function tierFromScore(score: number): "A" | "B" | "C" | "D" {
  if (score >= 80) return "A";
  if (score >= 60) return "B";
  if (score >= 40) return "C";
  return "D";
}

// ---- Enrichment ----

export type EnrichmentStatus = "running" | "succeeded" | "failed" | "skipped";

export interface DecisionMakerHint {
  name: string;
  title: string;
  role: string; // canonical: economic_buyer/champion/technical_buyer/operational_buyer/"" — but backend accepts any
  confidence: string; // canonical: high/medium/low — backend permissive
  source: string;
}

export interface ResearchOutput {
  company_profile: string;
  network_scale: string;
  geography: string;
  // Backend may return either a string or a list of strings — frontend
  // normalizes via asList/asText helpers in AIBriefTab.
  formats: string | string[];
  coffee_signals: string | string[];
  growth_signals: string[];
  risk_signals: string[];
  decision_maker_hints: DecisionMakerHint[];
  fit_score: number;
  next_steps: string[];
  // Loosened from Literal — backend accepts any string now (LLMs return
  // Russian words sometimes); UI maps known values, leaves rest as-is.
  urgency: string;
  sources_used: string[];
  notes: string;
  score_rationale?: string;
}

export interface EnrichmentRun {
  id: string;
  lead_id: string;
  user_id: string | null;
  status: EnrichmentStatus;
  provider: string | null;
  model: string | null;
  duration_ms: number;
  sources_used: string[];
  error: string | null;
  result_json: ResearchOutput | null;
  started_at: string;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface EnrichmentTriggerResponse {
  enrichment_run_id: string;
  status: EnrichmentStatus;
}

// ---- Daily Plan ----

export type TimeBlock = "morning" | "midday" | "afternoon" | "evening";
export type TaskKind = "call" | "email" | "meeting" | "research" | "follow_up";
export type DailyPlanStatus = "pending" | "generating" | "ready" | "failed";

export interface DailyPlanItem {
  id: string;
  daily_plan_id: string;
  lead_id: string | null;
  position: number;
  priority_score: number;
  estimated_minutes: number;
  time_block: TimeBlock | null;
  task_kind: TaskKind;
  hint_one_liner: string;
  done: boolean;
  done_at: string | null;
  // joined
  lead_company_name: string | null;
  lead_segment: string | null;
  lead_city: string | null;
}

export interface DailyPlanSummary {
  total_minutes?: number;
  count?: number;
  urgency_breakdown?: { high?: number; medium?: number; low?: number };
}

export interface DailyPlan {
  id: string;
  workspace_id: string;
  user_id: string;
  plan_date: string;        // YYYY-MM-DD
  generated_at: string | null;
  status: DailyPlanStatus;
  generation_error: string | null;
  summary_json: DailyPlanSummary;
  items: DailyPlanItem[];
  created_at: string;
  updated_at: string;
}

export interface RegenerateResponse {
  plan_id: string | null;
  status: DailyPlanStatus;
  task_id: string | null;
}

// ---- Notifications (Sprint 1.5) ----

export type NotificationKind =
  | "lead_transferred"
  | "lead_participant"
  | "enrichment_done"
  | "enrichment_failed"
  | "daily_plan_ready"
  | "followup_due"
  | "mention"
  | "lead_inbound"
  | "email_inbound"
  | "project_due"
  | "system";

export interface NotificationOut {
  id: string;
  kind: NotificationKind | string; // backend permissive
  title: string;
  body: string;
  lead_id: string | null;
  /** Есть — уведомление ведёт в проект, а не в лид. */
  project_id: string | null;
  read_at: string | null;
  created_at: string;
}

export interface NotificationListOut {
  items: NotificationOut[];
  total: number;
  unread: number;
  page: number;
  page_size: number;
}

export interface MarkAllReadOut {
  affected: number;
}

// ---- Auth: /auth/me ----

export interface WorkspaceOut {
  id: string;
  name: string;
  plan: string;
  sprint_capacity_per_week: number;
  // Sprint 2.3 G2: workspace's canonical default pipeline. Null while
  // the bootstrap path hasn't run yet (impossible in practice — auth
  // bootstrap creates one on first sign-in).
  default_pipeline_id: string | null;
}

export type UserRole = "admin" | "head" | "manager";

export interface MeOut {
  can_access_lead_pool: boolean;
  id: string;
  email: string;
  name: string;
  role: UserRole | string; // backend stores any 20-char string; coerce on read
  timezone: string;
  max_active_deals: number;
  specialization: string[];
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  working_hours_json: Record<string, any>;
  onboarding_completed: boolean;
  last_login_at: string | null;
  phone: string | null;
  avatar_url: string | null;
  ui_prefs: UiPrefs;
  created_at: string;
  workspace: WorkspaceOut;
}

// ---- UI prefs (Settings → Appearance) ----

export type SidebarColor = "white" | "cream" | "beige" | "graphite" | "coffee";
export type BackgroundColor = "cream" | "white";
export type Density = "comfortable" | "compact";
export type FontSize = "sm" | "md" | "lg";

export interface UiPrefs {
  sidebar_color: SidebarColor;
  background_color: BackgroundColor;
  density: Density;
  font_size: FontSize;
}

/** Patch shape for PATCH /auth/me/ui-prefs — any subset of UiPrefs. */
export type UiPrefsPatch = Partial<UiPrefs>;

// ---- Unified Activity Feed (Sprint) ----

export type FeedItemType =
  | "comment"
  | "task"
  | "reminder"
  | "file"
  | "email"
  | "tg"
  | "phone"
  | "system"
  | "stage_change"
  | "score_update"
  | "form_submission"
  | "ai_suggestion"
  | "lead_assigned"
  | "enrichment_done";

export interface FeedItemOut {
  id: string;
  lead_id: string;
  user_id: string | null;
  type: FeedItemType | string;
  // Resolved on the backend via LEFT JOIN on users; "Блейк" for AI rows.
  author_name: string | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  payload_json: Record<string, any>;
  task_due_at: string | null;
  task_done: boolean;
  task_completed_at: string | null;
  reminder_trigger_at: string | null;
  file_url: string | null;
  file_kind: string | null;
  channel: string | null;
  direction: string | null;
  subject: string | null;
  body: string | null;
  from_identifier: string | null;
  to_identifier: string | null;
  gmail_message_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface FeedListOut {
  items: FeedItemOut[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface AskBlakeOut {
  question_activity: FeedItemOut;
  answer_activity: FeedItemOut;
}

// ---- Lead Card v2 ----

export interface StageDurationOut {
  stage_id: string;
  stage_name: string;
  position: number;
  days: number | null;
  status: "done" | "current" | "pending";
}

export interface ScoreCriterionOut {
  key: string;
  label: string;
  weight: number;
  max_value: number;
  current_value: number;
  contribution: number;
}

export interface ScoreBreakdownOut {
  total: number;
  max: number;
  priority: string | null;
  priority_label: string | null;
  criteria: ScoreCriterionOut[];
}

/** Позиция поставки: оборудование, количество штук и сумма, ₽.
 *  Суммы позиций сервер складывает в `deal_amount` лида. */
export interface DealItem {
  equipment: string | null;
  quantity: number | null;
  amount?: number | null;
}

export interface DealPatchIn {
  commercial_model?: CommercialModel | null;
  deal_amount?: number | null;
  /** Заменяет весь список позиций. */
  deal_items?: DealItem[];
  deal_quantity?: number | null;
  deal_equipment?: string | null;
  deal_brand?: DealBrand | null;
  expected_close_month?: string | null;
}

// ---- Audit (Sprint 1.5 group 4) ----

export type AuditAction =
  | "lead.create"
  | "lead.transfer"
  | "lead.move_stage"
  | "enrichment.trigger"
  | "daily_plan.regenerate";

export interface AuditLogOut {
  id: string;
  workspace_id: string;
  user_id: string | null;
  // Sprint 2.4 G5: server-joined from users table. Both NULL when
  // user_id is NULL (system event) or the user has been deleted —
  // the audit table falls back to first-8-chars of user_id.
  user_full_name: string | null;
  user_email: string | null;
  action: AuditAction | string;
  entity_type: string;
  entity_id: string | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  delta_json: Record<string, any> | null;
  created_at: string;
}

export interface AuditLogPageOut {
  items: AuditLogOut[];
  total: number;
  page: number;
  page_size: number;
}

// ---- Inbox (Sprint 2.0) ----

export type InboxItemStatus = "pending" | "matched" | "dismissed" | "created_lead";
export type EmailDirection = "inbound" | "outbound";
export type InboxAction = "match_lead" | "create_lead" | "add_contact";

export interface SuggestedAction {
  action: InboxAction | "ignore" | string;
  company_name: string;
  contact_name: string;
  confidence: number;          // 0..1
  lead_id: string | null;
}

export interface InboxItemOut {
  id: string;
  workspace_id: string;
  user_id: string | null;
  gmail_message_id: string;
  from_email: string;
  to_emails: string[];
  subject: string | null;
  body_preview: string | null;
  received_at: string;
  direction: EmailDirection | string;
  status: InboxItemStatus | string;
  suggested_action: SuggestedAction | null;
  created_at: string;
}

export interface InboxPageOut {
  items: InboxItemOut[];
  total: number;
  page: number;
  page_size: number;
}

export interface InboxConfirmIn {
  action: InboxAction;
  lead_id?: string | null;
  company_name?: string | null;
  contact_name?: string | null;
}

export interface InboxCountOut {
  pending: number;
}

// ---- Multi-channel inbox (Sprint 3.4) ----

export type InboxChannel = "email" | "telegram" | "max" | "phone";
export type InboxDirection = "inbound" | "outbound";

/** A row in GET /leads/{id}/inbox merged feed. */
export interface InboxFeedEntry {
  id: string;
  channel: InboxChannel | string;
  direction: InboxDirection | string;
  body?: string | null;
  subject?: string | null;        // email only
  sender_id?: string | null;
  from_email?: string | null;
  media_url?: string | null;      // phone recording
  call_duration?: number | null;
  call_status?: "answered" | "missed" | "busy" | string | null;
  transcript?: string | null;
  summary?: string | null;
  created_at: string;
}

export interface InboxFeedChannelLink {
  linked: boolean;
  address?: string | null;
  chat_id?: string | null;
  user_id?: string | null;
  number?: string | null;
}

export interface InboxFeedOut {
  messages: InboxFeedEntry[];
  channels_linked: Partial<Record<InboxChannel, InboxFeedChannelLink>>;
}

export interface InboxSendIn {
  channel: InboxChannel | string;
  body: string;
  subject?: string | null;
}

export interface InboxMessageOut {
  id: string;
  workspace_id: string;
  lead_id: string | null;
  channel: string;
  direction: string;
  external_id: string | null;
  sender_id: string | null;
  body: string | null;
  media_url: string | null;
  call_duration: number | null;
  call_status: string | null;
  transcript: string | null;
  summary: string | null;
  stt_provider: string | null;
  created_at: string;
}

export interface InboxCallIn {
  from_extension: string;
}

export interface InboxCallOut {
  status: string;
  detail?: Record<string, unknown> | null;
}

// ---- Import / export (Sprint 2.1) ----

export type ImportJobStatus =
  | "uploaded"
  | "mapping"
  | "previewed"
  | "running"
  | "succeeded"
  | "failed"
  | "cancelled";

export type ImportJobFormat =
  | "xlsx"
  | "csv"
  | "yaml"
  | "json"
  | "bitrix24"
  | "amocrm"
  | "bulk_update_yaml";

export interface ImportFieldDef {
  key: string;
  label_ru: string;
  required: boolean;
}

export interface DryRunStats {
  will_create: number;
  will_skip: number;
  errors: Record<string, string[]>; // row_index → list of messages
}

export interface ImportDiffPayload {
  // Distinguishes the regular /import flow from the AI bulk-update
  // flow. Only `bulk_update` is set explicitly; the regular flow
  // omits `type`, which the wizard treats as "regular".
  type?: "bulk_update";

  // ---- regular (column-mapper) shape ----
  headers?: string[];
  suggested_mapping?: Record<string, string | null>;
  rows?: Record<string, string>[];        // first 100 preview rows
  all_rows?: Record<string, string>[];    // full payload (kept for /apply)
  validation_errors?: Record<string, string[]>;
  field_catalog?: ImportFieldDef[];
  confirmed_mapping?: Record<string, string | null>;
  mapped_rows?: Record<string, string>[];
  dry_run_stats?: DryRunStats;

  // ---- bulk_update shape ----
  items?: BulkUpdateDiffItem[];
  stats?: {
    to_update: number;
    to_create: number;
    errors: number;
  };
}

export interface BulkUpdateChange {
  field: string;       // 'ai_data.growth_signals' | 'tags' | 'stage' | ...
  op: "add" | "remove" | "replace" | "set";
  value: unknown;
  current_value: unknown | null;
}

export interface BulkUpdateDiffItem {
  action: "update" | "create";
  company_name: string;
  inn: string | null;
  lead_id: string | null;
  changes: BulkUpdateChange[];
  match_confidence:
    | "exact_inn"
    | "exact_name"
    | "exact_id"
    | "not_found"
    | "ambiguous"
    | string;
  error: string | null;
}

export interface ImportJobOut {
  id: string;
  workspace_id: string;
  user_id: string | null;
  status: ImportJobStatus | string;
  format: ImportJobFormat | string;
  source_filename: string;
  upload_size_bytes: number;
  total_rows: number;
  processed: number;
  succeeded: number;
  failed: number;
  error_summary: string | null;
  diff_json: ImportDiffPayload | null;
  created_at: string;
  finished_at: string | null;
  /** Импорт оборвался на середине — «Продолжить» доделает остаток. */
  resumable: boolean;
}

// ---- Export ----

export type ExportJobStatus = "pending" | "running" | "done" | "failed";

export type ExportJobFormat = "xlsx" | "csv" | "json" | "yaml" | "md_zip";

export interface ExportJobOut {
  id: string;
  workspace_id: string;
  user_id: string | null;
  status: ExportJobStatus | string;
  format: ExportJobFormat | string;
  row_count: number | null;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  download_url: string | null;
}

export interface ExportRequestIn {
  format: ExportJobFormat;
  /** База лидов шлёт сюда `LeadSelectionBody`, воронка — свой набор. */
  filters?: LeadSelectionBody | Record<string, unknown>;
  include_ai_brief?: boolean;
}

// ---- WebForms (Sprint 2.2) ----

export type FieldType = "text" | "email" | "phone" | "textarea" | "select";

export interface FieldDefinition {
  key: string;
  label: string;
  type: FieldType;
  required: boolean;
  options?: string[] | null;
}

export interface WebFormOut {
  id: string;
  workspace_id: string;
  created_by: string | null;
  name: string;
  slug: string;
  fields_json: FieldDefinition[];
  target_pipeline_id: string | null;
  target_stage_id: string | null;
  redirect_url: string | null;
  is_active: boolean;
  submissions_count: number;
  created_at: string;
  updated_at: string;
  embed_snippet: string | null;
  default_assignee_id: string | null;
  contact_task_sla_hours: number;
  source_label: string | null;
  notify_email: string | null;
  ingest_token: string | null;
  autoreply_enabled: boolean;
  autoreply_subject: string | null;
  autoreply_body: string | null;
}

export interface WebFormCreateIn {
  name: string;
  fields_json: FieldDefinition[];
  target_pipeline_id?: string | null;
  target_stage_id?: string | null;
  redirect_url?: string | null;
  default_assignee_id?: string | null;
  contact_task_sla_hours?: number;
  source_label?: string | null;
  notify_email?: string | null;
  require_key?: boolean;
  autoreply_enabled?: boolean;
  autoreply_subject?: string | null;
  autoreply_body?: string | null;
}

export interface WebFormUpdateIn {
  name?: string;
  fields_json?: FieldDefinition[];
  target_pipeline_id?: string | null;
  target_stage_id?: string | null;
  redirect_url?: string | null;
  is_active?: boolean;
  default_assignee_id?: string | null;
  contact_task_sla_hours?: number;
  source_label?: string | null;
  notify_email?: string | null;
  require_key?: boolean;
  autoreply_enabled?: boolean;
  autoreply_subject?: string | null;
  autoreply_body?: string | null;
}

export interface WebFormPageOut {
  items: WebFormOut[];
  total: number;
  page: number;
  page_size: number;
}

export interface FormSubmissionOut {
  id: string;
  web_form_id: string;
  lead_id: string | null;
  utm_json: Record<string, string> | null;
  source_domain: string | null;
  created_at: string;
}

// ---- Users domain (Sprint 2.4 G1 — Settings «Команда») ----

export interface UserListItemOut {
  can_access_lead_pool: boolean;
  id: string;
  email: string;
  name: string;
  role: UserRole | string;
  last_login_at: string | null;
  avatar_url?: string | null;
  deactivated_at?: string | null;
}

export interface UserListOut {
  items: UserListItemOut[];
  total: number;
}

export interface UserInviteIn {
  email: string;
  role: UserRole;
}

export interface UserInviteOut {
  id: string;
  email: string;
  suggested_role: UserRole | string;
  invited_by_user_id: string | null;
  created_at: string;
  accepted_at: string | null;
  /**
   * Что произошло с письмом. Приходит только с POST /users/invite:
   * "invited" — ушло приглашение; "sign_in_link" — аккаунт уже был,
   * ушла ссылка для входа; "not_sent" — аккаунт уже был, письмо не ушло.
   * Доступ открыт во всех трёх случаях.
   */
  email_outcome?: "invited" | "sign_in_link" | "not_sent" | null;
}

export interface UserRoleUpdateIn {
  role: UserRole;
}

// Structured 409 detail emitted by PATCH /api/users/{id}/role when
// demoting the workspace's last admin would leave it without one.
export interface UserRoleConflict {
  code: "last_admin";
  message: string;
}

// Structured 502 detail emitted by POST /api/users/invite when the
// Supabase admin API call fails — UI shows a «retry later» state.
export interface UserInviteUpstreamError {
  code: "invite_send_failed";
  message: string;
  upstream: string;
}

// Structured 400 detail emitted by DELETE /api/users/{id} when the
// admin tries to delete themselves.
export interface UserDeleteSelfConflict {
  code: "cannot_delete_self";
  message: string;
}

// ---- Team stats (Sprint 3.4 G1) ----

export type TeamPeriod = "today" | "week" | "month";

export interface TeamStatsCounts {
  kp_sent: number;
  leads_taken_from_pool: number;
  leads_moved: number;
  tasks_completed: number;
}

export interface TeamManagerStats {
  user_id: string;
  name: string;
  email: string;
  avatar_url: string | null;
  role: UserRole | string;
  stats: TeamStatsCounts;
  last_active_at: string | null;
}

export interface TeamStatsOut {
  period: TeamPeriod;
  from: string;
  to: string;
  managers: TeamManagerStats[];
}

export interface TeamDailyRow {
  date: string;
  kp_sent: number;
  leads_taken_from_pool: number;
  leads_moved: number;
  tasks_completed: number;
}

export interface ManagerStatsOut {
  user_id: string;
  name: string;
  email: string;
  role: UserRole | string;
  period: TeamPeriod;
  from: string;
  to: string;
  stats: TeamStatsCounts;
  daily: TeamDailyRow[];
}

// ---- Team → Загрузка (manager × stage workload) ----

export interface WorkloadStage {
  id: string;
  name: string;
  position: number;
  color: string;
}

export interface WorkloadCell {
  count: number;
  sum_amount: number;
}

export interface WorkloadManager {
  user_id: string;
  name: string;
  email: string;
  by_stage: Record<string, WorkloadCell>;
  open_count: number;
  pipeline_sum: number;
  stuck_count: number;
}

export interface Workload {
  stages: WorkloadStage[];
  managers: WorkloadManager[];
}

// ---- Settings → Каналы (Sprint 2.4 G2) ----

export interface GmailChannelOut {
  /** Server has GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET in env. */
  configured: boolean;
  /** Current user has an active ChannelConnection row. */
  connected: boolean;
  last_sync_at: string | null;
}

export interface SmtpConfigOut {
  /** SMTP_HOST is non-empty — server is in stub mode otherwise. */
  configured: boolean;
  host: string;
  port: number;
  from_address: string;
  user: string;
}

export interface ChannelsStatusOut {
  gmail: GmailChannelOut;
  smtp: SmtpConfigOut;
}

// ---- Settings → AI (Sprint 2.4 G3) ----

export interface AISettingsOut {
  daily_budget_usd: number;
  primary_model: string;
  current_spend_usd_today: number;
  available_models: string[];
}

export interface AISettingsUpdateIn {
  daily_budget_usd?: number;
  primary_model?: string;
}

// ---- Custom Attributes (Sprint 2.4 G3) ----

export type AttributeKind = "text" | "number" | "date" | "select";

export interface AttributeOption {
  value: string;
  label: string;
}

export interface CustomAttributeDefinitionOut {
  id: string;
  key: string;
  label: string;
  kind: AttributeKind;
  options_json: AttributeOption[] | null;
  is_required: boolean;
  position: number;
}

export interface CustomAttributeDefinitionCreateIn {
  key: string;
  label: string;
  kind: AttributeKind;
  options_json?: AttributeOption[] | null;
  is_required?: boolean;
}

export interface CustomAttributeDefinitionUpdateIn {
  label?: string;
  options_json?: AttributeOption[] | null;
  is_required?: boolean;
  position?: number;
}

// ---- Sprint 2.6 G4: lead custom fields + reorder ----

export interface LeadAttributeOut {
  definition_id: string;
  key: string;
  label: string;
  kind: AttributeKind;
  options_json: AttributeOption[] | null;
  is_required: boolean;
  position: number;
  // string for text/select; number for number kind; ISO date string for date.
  // null when the manager hasn't set a value yet.
  value: string | number | null;
}

export interface LeadAttributeUpsertIn {
  definition_id: string;
  // Always sent as a string from the input element; backend parses
  // per the definition's kind. Null / empty string clears the value.
  value: string | null;
}

export interface CustomAttributeReorderIn {
  ordered_ids: string[];
}

// ---- Message Templates (Sprint 2.4 G4) ----

export type TemplateChannel = "email" | "tg" | "sms";

export interface MessageTemplateOut {
  id: string;
  name: string;
  channel: TemplateChannel;
  category: string | null;
  text: string;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface MessageTemplateCreate {
  name: string;
  channel: TemplateChannel;
  category?: string | null;
  text: string;
}

export interface MessageTemplateUpdate {
  name?: string;
  channel?: TemplateChannel;
  category?: string | null;
  text?: string;
}

// ---- Automation Builder (Sprint 2.5 G1) ----

export type AutomationTrigger =
  | "stage_change"
  | "form_submission"
  | "inbox_match";

export type AutomationAction =
  | "send_template"
  | "create_task"
  | "move_stage";

export type AutomationRunStatus =
  | "queued"
  | "success"
  | "skipped"
  | "failed";

// Sprint 2.7 G2 — multi-step automation chains.
export type AutomationStepType =
  | "delay_hours"
  | "send_template"
  | "create_task"
  | "move_stage";

export type AutomationStepRunStatus =
  | "pending"
  | "success"
  | "skipped"
  | "failed";

export interface AutomationStep {
  type: AutomationStepType;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  config: Record<string, any>;
}

export interface AutomationOut {
  id: string;
  name: string;
  trigger: AutomationTrigger;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  trigger_config_json: Record<string, any> | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  condition_json: Record<string, any> | null;
  action_type: AutomationAction;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  action_config_json: Record<string, any>;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  steps_json: Array<Record<string, any>> | null;
  is_active: boolean;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface AutomationCreate {
  name: string;
  trigger: AutomationTrigger;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  trigger_config_json?: Record<string, any> | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  condition_json?: Record<string, any> | null;
  action_type: AutomationAction;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  action_config_json: Record<string, any>;
  steps_json?: AutomationStep[] | null;
  is_active?: boolean;
}

export interface AutomationUpdate {
  name?: string;
  trigger?: AutomationTrigger;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  trigger_config_json?: Record<string, any> | null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  condition_json?: Record<string, any> | null;
  action_type?: AutomationAction;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  action_config_json?: Record<string, any>;
  steps_json?: AutomationStep[] | null;
  is_active?: boolean;
}

export interface AutomationRunOut {
  id: string;
  automation_id: string;
  lead_id: string | null;
  status: AutomationRunStatus;
  error: string | null;
  executed_at: string;
}

export interface AutomationStepRunOut {
  id: string;
  automation_run_id: string;
  step_index: number;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  step_json: Record<string, any>;
  scheduled_at: string;
  executed_at: string | null;
  status: AutomationStepRunStatus;
  error: string | null;
}

// Sprint 3.1 — Lead AI Agent. Backend contract lives in
// `apps/api/app/lead_agent/schemas.py`. Pure-JSON shapes; no
// timestamps because the runner is stateless across calls (the
// suggestion is overwritten in `lead.agent_state['suggestion']`
// rather than appended).
export interface AgentSuggestion {
  text: string;
  action_label: string | null;
  confidence: number;
}

export interface AgentSuggestionResponse {
  suggestion: AgentSuggestion | null;
}

export interface AgentChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AgentChatRequest {
  message: string;
  history: AgentChatMessage[];
}

export interface AgentChatResponse {
  reply: string;
  updated_history: AgentChatMessage[];
}

// ---------------------------------------------------------------------------
// Sprint 3.3 — Companies + Global Search
// ---------------------------------------------------------------------------

export interface CompanyOut {
  id: string;
  workspace_id: string;
  name: string;
  normalized_name: string;
  legal_name: string | null;
  inn: string | null;
  kpp: string | null;
  domain: string | null;
  website: string | null;
  phone: string | null;
  email: string | null;
  city: string | null;
  country: string | null;
  address: string | null;
  primary_segment: string | null;
  employee_range: string | null;
  notes: string | null;
  is_archived: boolean;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CompanyLeadSummary {
  id: string;
  company_name: string;
  stage_id: string | null;
  stage_name: string | null;
  stage_color: string | null;
  score: number;
  fit_score: number | null;
  assigned_to: string | null;
  manager_name: string | null;
  deal_amount: number | null;
  deal_type: string | null;
  last_activity_at: string | null;
  created_at: string;
}

export interface CompanyContactSummary {
  id: string;
  name: string;
  title: string | null;
  email: string | null;
  phone: string | null;
  lead_id: string;
}

export interface CompanyActivitySummary {
  id: string;
  lead_id: string;
  type: string;
  subject: string | null;
  body: string | null;
  created_at: string;
}

export interface CompanyCardOut extends CompanyOut {
  leads: CompanyLeadSummary[];
  contacts: CompanyContactSummary[];
  recent_activities: CompanyActivitySummary[];
}

export interface CompanyCreate {
  name: string;
  legal_name?: string | null;
  inn?: string | null;
  kpp?: string | null;
  website?: string | null;
  phone?: string | null;
  email?: string | null;
  city?: string | null;
  country?: string | null;
  address?: string | null;
  primary_segment?: string | null;
  employee_range?: string | null;
  notes?: string | null;
}

export type CompanyUpdate = Partial<CompanyCreate>;

export interface CompanyDuplicateCandidate {
  id: string;
  name: string;
  inn: string | null;
  leads_count: number;
}

export interface DuplicateWarningResponse {
  error: "duplicate_warning";
  candidates: CompanyDuplicateCandidate[];
}

export interface CompanyListOut {
  items: CompanyOut[];
  total: number;
}

export type SearchHitType = "company" | "lead" | "contact" | "file";

export interface SearchHit {
  type: SearchHitType;
  id: string;
  title: string;
  subtitle: string | null;
  lead_id: string | null;
  url: string;
  rank: number | null;
}

/** Someone else's lead matching the query — a manager's duplicate check.
 *  No link: the manager can't open it. */
export interface TakenLeadHit {
  id: string;
  title: string;
  owner_name: string | null;
  stage_name: string | null;
}

export interface SearchResponse {
  items: SearchHit[];
  taken?: TakenLeadHit[];
  total: number;
  query: string;
  mode: "ilike" | "trgm" | "empty";
}

// Sprint 3.6 G3 — per-form stats card.
export interface FormStatsOut {
  submissions_7d: number;
  submissions_30d: number;
  claimed_count: number;
  by_stage: Record<string, number>;
}

// Sprint 3.6 G4 — channel analytics table on /forms.
export type FormChannelStat = {
  form_id: string;
  channel: string;
  submissions: number;
  leads: number;
  won: number;
  conversion: number;
};

export type FormAnalytics = {
  rows: FormChannelStat[];
  total_submissions: number;
  total_leads: number;
  total_won: number;
};

// «Входящие заявки» (website-leads inbox).
export interface InboxItemOut {
  submission_id: string;
  lead_id: string | null;
  created_at: string;
  is_new: boolean;
  contact_name: string | null;
  question: string | null;
  summary: string;
  source_domain: string | null;
  utm_json: Record<string, string> | null;
  form_id: string;
  form_name: string;
  form_slug: string;
  channel: string;
  company_name: string | null;
  phone: string | null;
  email: string | null;
  assignment_status: string | null;
  assignee_name: string | null;
}

export interface InboxPageOut {
  items: InboxItemOut[];
  total: number;
  page: number;
  page_size: number;
  new_count: number;
}

export interface InboxBadgeOut {
  new: number;
}

// Sprint 4.0 G7 — admin LLM cost counter (Settings → Расходы).
export interface ProviderCost {
  provider: string;
  cost_usd: number;
  calls: number;
}

export interface LlmCosts {
  period: "this_month" | "last_month" | "all";
  total_usd: number;
  by_provider: ProviderCost[];
}

// ---------- base_update domain ----------

export type IngestJobStatus =
  | "pending"
  | "extracting"
  | "matching"
  | "ready"
  | "resolving"
  | "done"
  | "failed";

export interface IngestJobStats {
  files?: number;
  extracted?: number;
  groups?: number;
  records_created?: number;
  records_updated?: number;
  records_conflict?: number;
  conflicts_total?: number;
  extract_failures?: [string, string][];
  // additional dynamic keys allowed
  [k: string]: unknown;
}

export interface IngestJobOut {
  id: string;
  workspace_id: string;
  user_id: string | null;
  status: IngestJobStatus;
  file_count: number;
  source_filenames: string[] | null;
  stats_json: IngestJobStats | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export type IngestConflictType =
  | "company_ambiguous"
  | "field_mismatch"
  | "contact_mismatch"
  | "lead_target"
  | "low_confidence"
  | "batch_duplicate";

export type IngestConflictResolution =
  | "keep"
  | "overwrite"
  | "manual"
  | "add_separate"
  | "pick"
  | "skip";

export interface IngestConflictOut {
  id: string;
  ingest_job_id: string;
  ingest_record_id: string;
  type: IngestConflictType;
  target_kind: "company" | "lead" | "contact" | "brief";
  field_name: string | null;
  base_value: string | null;
  incoming_value: string | null;
  candidates_json: { id: string; name: string }[] | null;
  status: "open" | "resolved" | "skipped";
  resolution: IngestConflictResolution | null;
  resolved_value: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
}

export interface ResolveConflictIn {
  resolution: IngestConflictResolution;
  resolved_value?: string | null;
}

// ---------- task file attachments ----------

export type TaskFileKind = "pdf" | "image" | "audio" | "spreadsheet" | "text" | "document";

export interface TaskFileOut {
  id: string;
  type: "file";
  body: string | null;            // caption
  file_kind: TaskFileKind | string | null;
  file_name: string;              // original filename
  file_size: number;              // bytes
  parent_task_id: string | null;
  created_at: string;
}

export interface SignedDownloadOut {
  url: string;
  expires_in: number;
}

// ---- Участники лида ----
export interface LeadParticipantOut {
  user_id: string;
  name: string | null;
  added_at: string;
}

// ── Дубли лидов в воронке (GET /leads/duplicate-pairs) ─────────────
export type DuplicateReason = "inn" | "site" | "phone" | "email" | "name";

export interface DuplicateLeadBrief {
  id: string;
  company_name: string;
  assigned_to: string | null;
  owner_name: string | null;
  stage_id: string | null;
  stage_name: string | null;
  pipeline_id: string | null;
  city: string | null;
  website: string | null;
  phone: string | null;
  inn: string | null;
  created_at: string | null;
  open_tasks_count: number;
  comments_count: number;
}

export interface DuplicatePair {
  a: DuplicateLeadBrief;
  b: DuplicateLeadBrief;
  reasons: DuplicateReason[];
  /** Совпало что-то кроме названия. */
  strong: boolean;
}

// ─── Папка клиента на Google Диске (`/leads/{id}/drive`) ───────

export type DriveFileKind =
  | "word"
  | "excel"
  | "excel_macro"
  | "powerpoint"
  | "pdf"
  | "image"
  | "gdoc"
  | "gsheet"
  | "gslides"
  | "other";

export type DriveFileGroup =
  | "documents"
  | "tables"
  | "presentations"
  | "pdf"
  | "images"
  | "other";

export interface DriveFolder {
  id: string;
  name: string;
  /** От «Партнеры» до самой папки включительно. */
  path: string[];
  url: string;
  files_total: number;
  modified_at: string | null;
  /** У скольких других лидов уже стоит эта папка. */
  linked_leads: number;
}

export interface DriveFile {
  id: string;
  name: string;
  kind: DriveFileKind;
  size: number | null;
  modified_at: string | null;
  modified_by: string | null;
  url: string;
  /** Только в поиске: где файл лежит внутри папки клиента. */
  path: string[];
}

export interface LeadDrive {
  /** false — Диск не подключён, раздел скрыт. */
  enabled: boolean;
  ready: boolean;
  stale: boolean;
  synced_at: string | null;
  folder: DriveFolder | null;
  missing: boolean;
  shared_leads: number;
  latest: DriveFile | null;
  groups: DriveFileGroup[];
  suggestions: DriveFolder[];
}

export interface DriveCrumb {
  id: string;
  name: string;
}

export interface DriveListing {
  breadcrumbs: DriveCrumb[];
  url: string;
  folders: DriveFolder[];
  files: DriveFile[];
  total: number;
}

export interface DrivePick {
  breadcrumbs: DriveCrumb[];
  folders: (DriveFolder & { linkable: boolean; has_folders: boolean })[];
}

export interface DriveLeadBrief {
  id: string;
  company_name: string;
  city: string | null;
  owner_name: string | null;
  stage_name: string | null;
}

export interface DriveMatches {
  enabled: boolean;
  ready: boolean;
  items: {
    folder: DriveFolder;
    linked: DriveLeadBrief[];
    candidates: DriveLeadBrief[];
  }[];
}

// ---- Проекты (пилоты) — apps/api/app/projects/schemas.py ----

export type ProjectStatus = "preparation" | "running" | "won" | "lost";
export type ProjectPointStatus = "preparing" | "problem" | "ready" | "working" | "stopped";
/** Чего не хватает до запуска. */
export type ProjectMissing = "documents" | "locations" | "equipment" | "start";

export interface ProjectEquipmentItem {
  equipment: string | null;
  quantity: number | null;
}

export interface ProjectCriterion {
  name: string | null;
  target: string | null;
  fact: string | null;
  source: string | null;
}

export interface ProjectPerson {
  name: string | null;
  role: string | null;
  phone: string | null;
}

export interface ProjectDocument {
  title: string | null;
  url: string | null;
}

export interface ProjectStep {
  id: string;
  name: string;
  starts_on: string | null;
  ends_on: string | null;
  responsible: string | null;
  done: boolean;
  overdue: boolean;
}

export interface ProjectPoint {
  id: string;
  name: string;
  status: ProjectPointStatus;
  problem: string | null;
  started_on: string | null;
  note: string | null;
}

export interface ProjectBrief {
  id: string;
  lead_id: string;
  company_name: string;
  manager_id: string | null;
  manager_name: string | null;
  name: string;
  status: ProjectStatus;
  /** Какой идёт день пилота; до запуска — null. */
  day: number | null;
  planned_start: string | null;
  started_on: string | null;
  finished_at: string | null;
  created_at: string;
  overdue_steps: number;
  next_step: { name: string; ends_on: string } | null;
  problems: { point: string; problem: string }[];
  no_dates: boolean;
  steps: ProjectStep[];
}

export interface ProjectOut extends ProjectBrief {
  equipment: ProjectEquipmentItem[];
  criteria: ProjectCriterion[];
  people: ProjectPerson[];
  documents: ProjectDocument[];
  points: ProjectPoint[];
  missing: ProjectMissing[];
  lost_reason: string | null;
  /** Есть право на лид, и проект не завершён. */
  can_edit: boolean;
  /** Есть право менять лид при любом статусе проекта. */
  can_manage: boolean;
  lead_closed: boolean;
}

export interface ProjectListOut {
  items: ProjectBrief[];
}

export interface ProjectMark {
  project_id: string;
  status: ProjectStatus;
  day: number | null;
}

export interface ProjectCreateIn {
  name: string;
  planned_start?: string | null;
  move_to_pilot: boolean;
}

/** Меняются только присланные поля. Списки заменяются целиком; `name` и
 *  списки не принимают null. */
export interface ProjectPatchIn {
  name?: string;
  planned_start?: string | null;
  started_on?: string | null;
  equipment?: ProjectEquipmentItem[];
  criteria?: ProjectCriterion[];
  people?: ProjectPerson[];
  documents?: ProjectDocument[];
}

export interface ProjectStepPatchIn {
  name?: string;
  starts_on?: string | null;
  ends_on?: string | null;
  responsible?: string | null;
  done?: boolean;
}

export type ProjectStepCreateIn = ProjectStepPatchIn & { name: string };

export interface ProjectPointPatchIn {
  name?: string;
  status?: ProjectPointStatus;
  problem?: string | null;
  started_on?: string | null;
  note?: string | null;
}

export type ProjectPointCreateIn = ProjectPointPatchIn & { name: string };

export interface ProjectLaunchIn {
  started_on: string;
  /** Точки, которые заработали. */
  working_point_ids?: string[];
}

export interface ProjectConvertIn {
  /** Пусто — у лида остаются его прежние позиции и сумма. */
  deal_items: DealItem[];
  commercial_model: CommercialModel;
  /** Без него — этап договора. */
  stage_id?: string | null;
  gate_skipped?: boolean;
  skip_reason?: string | null;
}

export interface ProjectDeclineIn {
  reason: string;
  close_lead: boolean;
}
