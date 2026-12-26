"use client";

// /today руководителя. Сверху вниз: приветствие с неделей каждого менеджера
// (TeamPulse), сразу под ним — то, что требует действий: плашки «не заходил» /
// «застряло» и блок «Команда» с переключателем периода (день / неделя / месяц).
// Ниже — карточки про сделки и заявки, справочные «Бренды» и «Города» в конце.
// «Неделя» и «сегодня» везде считаются одинаково: местные сутки, последние
// 7 дней включая сегодня (app/common/periods.py).

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronRight, ArrowDown, ArrowUp } from "lucide-react";

import { pageContainerVariants } from "@/components/ui/PageContainer";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { C } from "@/lib/design-system";
import { useCompanyInflow, useCompanyManagers } from "@/lib/hooks/use-company";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyTitle } from "@/components/ui/Empty";
import { useMe } from "@/lib/hooks/use-me";
import { TodayHero } from "@/components/today/TodayHero";
import { TeamPulse } from "@/components/today/TeamPulse";
import { BrandsCard } from "@/components/today/BrandsCard";
import { BudgetCard } from "@/components/today/BudgetCard";
import { CitiesProductsCard } from "@/components/today/CitiesProductsCard";
import { DigestCard } from "@/components/today/DigestCard";
import { InflowCard } from "@/components/today/InflowCard";
import { ReactionCard } from "@/components/today/ReactionCard";
import { ManagerSpeedCard } from "@/components/today/ManagerSpeedCard";
import { VoiceCard } from "@/components/today/VoiceCard";
import { GREETING, dayPart, headSummary, plural } from "@/lib/today-summary";
import { relativeTime } from "@/lib/relative-time";
import type { ManagerRow, ManagerPeriod, ManagerAlert } from "@/lib/types";

const PERIODS: { key: ManagerPeriod; label: string }[] = [
  { key: "day", label: "Сегодня" },
  { key: "week", label: "Неделя" },
  { key: "month", label: "Месяц" },
];

// ── helpers ─────────────────────────────────────────────────────────
function fmtMinutes(total: number): string {
  if (!total || total <= 0) return "0м";
  const h = Math.floor(total / 60);
  const m = total % 60;
  if (h === 0) return `${m}м`;
  if (m === 0) return `${h}ч`;
  return `${h}ч ${String(m).padStart(2, "0")}м`;
}

function periodCaption(p: ManagerPeriod): string {
  return p === "day" ? "сегодня" : p === "week" ? "за неделю" : "за месяц";
}

function lastActiveText(iso: string | null): string {
  return iso ? relativeTime(iso) : "—";
}

/** Цвет «Был активен» по давности: сегодня-вчера — зелёный, до двух суток —
 *  обычный, дольше — красный (так же считает плашка «не заходил»). */
export function lastActiveTone(iso: string | null, now = Date.now()): string {
  if (!iso) return "text-rose";
  const hours = (now - Date.parse(iso)) / 3600_000;
  if (hours < 24) return "text-success";
  if (hours < 48) return "text-brand-muted-strong";
  return "text-rose";
}

// Подпись под именем. Панель показывает и менеджеров, и руководителей —
// «Менеджер по продажам» под руководителем отдела читался бы как ошибка.
const ROLE_CAPTION: Record<string, string> = {
  manager: "Менеджер по продажам",
  head: "Руководитель отдела",
  admin: "Администратор",
};

function roleCaption(role: string): string {
  return ROLE_CAPTION[role] ?? "Менеджер по продажам";
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (parts[0]?.[0] ?? "?").toUpperCase();
}

/** Fill the sparkline to 14 continuous days ending today. The server buckets
 *  minutes by local date, so the keys are local dates too. */
function fill14(daily: { date: string; minutes: number }[]): number[] {
  const byDate = new Map(daily.map((d) => [d.date, d.minutes]));
  const out: number[] = [];
  const today = new Date();
  for (let i = 13; i >= 0; i--) {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    out.push(byDate.get(key) ?? 0);
  }
  return out;
}

export function alertText(a: ManagerAlert): string {
  if (a.type === "silent") {
    if (a.days == null) return `${a.name} ещё ни разу не заходил`;
    const d = a.days;
    return `${a.name} не заходил ${d} ${plural(d, "день", "дня", "дней")}`;
  }
  const c = a.count ?? 0;
  // Имя в начале: «у Дмитрий» звучит криво, а склонять имена мы не умеем.
  return `${a.name}: ${c} ${plural(c, "лид стоит", "лида стоят", "лидов стоят")} без движения 7+ дней`;
}

// ── page ────────────────────────────────────────────────────────────
export function TeamOverview({ refreshedAt }: { refreshedAt?: number } = {}) {
  const [period, setPeriod] = useState<ManagerPeriod>("week");
  const { data, isLoading, isError } = useCompanyManagers(period);
  const managers = data?.managers ?? [];
  const me = useMe();
  // Шапка всегда показывает неделю, что бы ни было выбрано в таблице ниже.
  const week = useCompanyManagers("week");
  // Same counting as «Входящие заявки» below: local days, base loads excluded.
  const inflow = useCompanyInflow();

  // Hero summary: today's inbound; the team's week goes in TeamPulse below it.
  const heroSummary = useMemo(() => {
    if (inflow.isLoading) return null;
    const realToday = (day: string | undefined) => {
      if (!inflow.data || !day) return null;
      const manual = new Set(inflow.data.sources.filter((s) => s.is_manual).map((s) => s.name));
      return inflow.data.days
        .filter((p) => p.bucket === day && !manual.has(p.source))
        .reduce((acc, p) => acc + p.count, 0);
    };
    const today = inflow.data?.today;
    const yesterday = today
      ? new Date(Date.parse(`${today}T00:00:00Z`) - 86_400_000).toISOString().slice(0, 10)
      : undefined;
    return headSummary({
      leadsToday: realToday(today),
      leadsYesterday: realToday(yesterday),
    });
  }, [inflow.isLoading, inflow.data]);
  const firstName = me.data?.name?.split(" ")[0] || "коллега";

  const dateCaption = useMemo(() => {
    const d = new Date(refreshedAt ?? Date.now());
    const weekday = d.toLocaleDateString("ru-RU", { weekday: "long" });
    const date = d.toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
    const time = d.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
    return `${weekday}, ${date} · ${time}`;
  }, [refreshedAt]);

  return (
    <div className={pageContainerVariants({ surface: "data" })}>
      <TodayHero
        dateCaption={dateCaption}
        greeting={GREETING[dayPart(new Date().getHours())]}
        name={firstName}
        summary={heroSummary}
        primary={{ href: "/incoming", label: "Открыть заявки" }}
        secondary={{ href: "/pipeline", label: "Воронка" }}
      >
        {week.data?.managers.some((m) => m.in_work > 0) && <TeamPulse managers={week.data.managers} />}
      </TodayHero>

      {/* Самое срочное — сразу под шапкой: кто молчит, у кого застряло, и таблица. */}
      <section aria-labelledby="team-title" className="mb-8">
        <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 mb-4">
          <div>
            <h2 id="team-title" className={`type-section-title ${C.color.text}`}>Команда</h2>
            <p className={`type-caption ${C.color.mutedLight} mt-1`}>
              Кто сколько работает и что с их лидами · {periodCaption(period)}
            </p>
          </div>
          <div className="self-start sm:self-auto">
            <SegmentedControl
              ariaLabel="Период"
              options={PERIODS.map((p) => ({ value: p.key, label: p.label }))}
              value={period}
              onChange={(v) => setPeriod(v as ManagerPeriod)}
            />
          </div>
        </div>

        <AlertsStrip alerts={data?.alerts} />

        {isError ? (
          <p className="type-body text-rose py-6 text-center">Не удалось загрузить — обновите страницу.</p>
        ) : isLoading ? (
          <div className="bg-white border border-brand-border rounded-card p-6 space-y-4" aria-hidden>
            <div className="h-11 w-40 rounded-lg bg-brand-panel animate-pulse" />
            <div className="h-9 w-full rounded-lg bg-brand-panel animate-pulse" />
            <div className="h-9 w-full rounded-lg bg-brand-panel animate-pulse" />
          </div>
        ) : managers.length === 0 ? (
          <Empty>
            <EmptyHeader>
              <EmptyTitle>Пока нет менеджеров</EmptyTitle>
              <EmptyDescription>
                Добавьте менеджеров в команду — и здесь появится их работа и результаты.
              </EmptyDescription>
            </EmptyHeader>
            <EmptyContent>
              <Link
                href="/team"
                className={`inline-flex items-center gap-1 type-button text-brand-accent-text hover:underline ${C.focusRing}`}
              >
                Перейти в команду <ChevronRight size={14} aria-hidden />
              </Link>
            </EmptyContent>
          </Empty>
        ) : managers.length === 1 ? (
          <Spotlight m={managers[0]} period={period} />
        ) : (
          <ManagerTable managers={managers} />
        )}

        <p className="type-hint text-brand-muted text-center mt-4 px-4">
          «Активное время» — минуты реальной работы (мышь / клавиши / переходы), а не «вкладка
          открыта». Замер копится с момента запуска.
        </p>
      </section>

      <section aria-labelledby="deals-title">
        <h2 id="deals-title" className={`type-section-title ${C.color.text} mb-4`}>
          Сделки и заявки
        </h2>
        <BudgetCard />
        <DigestCard />
        <InflowCard />
        <ReactionCard />
        <ManagerSpeedCard />
        <VoiceCard />
        {/* Справочные карточки внизу грузятся, когда до них долистали:
            при открытии экрана меньше запросов, «Города» считаются тяжело. */}
        <WhenVisible>
          <BrandsCard />
          <CitiesProductsCard />
        </WhenVisible>
      </section>
    </div>
  );
}

/** Рисует детей, когда блок почти доскроллили (за 400px). Без
 *  IntersectionObserver (старый браузер, тесты) — сразу. */
function WhenVisible({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(() => typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (shown || !ref.current) return;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) setShown(true);
      },
      { rootMargin: "400px" },
    );
    io.observe(ref.current);
    return () => io.disconnect();
  }, [shown]);
  return <div ref={ref}>{shown ? children : <div className="h-32" aria-hidden />}</div>;
}

// ── alerts ──────────────────────────────────────────────────────────
function AlertsStrip({ alerts }: { alerts?: ManagerAlert[] }) {
  if (!alerts || alerts.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-2 mb-5">
      {alerts.map((a, i) => (
        // Ведёт к менеджеру, а не в воронку: она считает «застрявших» по сроку
        // этапа, и число там не сошлось бы с этим.
        <Link
          key={`${a.type}-${a.user_id}-${i}`}
          href={`/team/${a.user_id}` as `/team/${string}`}
          className={`inline-flex items-center gap-2 coarse:min-h-11 rounded-full bg-brand-soft border border-brand-accent/15 px-4 py-2 type-label text-brand-accent-text hover:border-brand-accent/40 transition-colors ${C.focusRing}`}
        >
          <span
            className={`size-1.5 rounded-full shrink-0 ${a.type === "silent" ? "bg-warning" : "bg-rose"}`}
            aria-hidden
          />
          {alertText(a)}
          <ChevronRight size={14} className="shrink-0" aria-hidden />
        </Link>
      ))}
    </div>
  );
}

// ── spotlight (1 manager) ───────────────────────────────────────────
function Spotlight({ m, period }: { m: ManagerRow; period: ManagerPeriod }) {
  const spark = fill14(m.active_daily);
  const sparkMax = Math.max(1, ...spark);
  return (
    <div className="bg-white border border-brand-border rounded-card p-6">
      {/* manager header */}
      <div className="flex items-center gap-3 mb-6">
        <span className="size-11 shrink-0 rounded-full bg-brand-soft text-brand-accent-text flex items-center justify-center type-card-title">
          {initials(m.name)}
        </span>
        <div className="min-w-0">
          <div className="type-card-title text-brand-primary truncate">{m.name}</div>
          <div className="type-hint not-italic text-brand-muted">{roleCaption(m.role)}</div>
        </div>
        <div className="ml-auto text-right shrink-0">
          <div className="type-caption text-brand-muted">был активен</div>
          <div className={`type-label ${lastActiveTone(m.last_active_at)}`}>
            {lastActiveText(m.last_active_at)}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-[1fr_1px_1fr] gap-6 md:gap-8">
        {/* ТРУД */}
        <div>
          <ColLabel accent>Труд</ColLabel>
          <div className="mb-4">
            <div className="type-kpi-number-lg tabular-nums text-brand-primary">
              {fmtMinutes(m.active_minutes)}
            </div>
            <div className="type-hint not-italic text-brand-muted mt-1">
              активное время в CRM · {periodCaption(period)}
            </div>
            <div className="flex items-end gap-0.5 h-9 mt-3" aria-hidden>
              {spark.map((v, i) => (
                <span
                  key={i}
                  className={`flex-1 rounded-t-sm ${
                    i === spark.length - 1 ? "bg-brand-accent" : "bg-brand-soft"
                  }`}
                  style={{ height: `${Math.max(8, Math.round((v / sparkMax) * 100))}%` }}
                />
              ))}
            </div>
          </div>
          <div>
            <MetricRow k="Новых лидов добавил сам" v={m.new_leads} />
            <MetricRow k="Действий всего" v={m.actions} />
            <MetricRow k="КП отправлено" v={m.kp_sent} last />
          </div>
        </div>

        <div className="hidden md:block bg-brand-border" aria-hidden />

        {/* РЕЗУЛЬТАТ */}
        <div>
          <ColLabel>Результат по его лидам</ColLabel>
          <div>
            <MetricRow k="В работе сейчас" v={m.in_work} />
            <MetricRow
              k="Продвинул вперёд по воронке"
              v={m.stage_moves}
              suffix={plural(m.stage_moves, "раз", "раза", "раз")}
            />
            <MetricRow k="Застряло 7+ дней" v={m.stuck} danger={m.stuck > 0} />
            <MetricRow
              k="Задач закрыто / просрочено"
              v={m.tasks_done}
              suffix={m.tasks_overdue > 0 ? `/ ${m.tasks_overdue} просроч.` : undefined}
              last
            />
          </div>
        </div>
      </div>
    </div>
  );
}

function ColLabel({ children, accent }: { children: React.ReactNode; accent?: boolean }) {
  return (
    <div
      className={`type-table-header mb-4 ${accent ? "text-brand-accent-text" : "text-brand-muted"}`}
    >
      {children}
    </div>
  );
}

function MetricRow({
  k,
  v,
  suffix,
  danger,
  last,
}: {
  k: string;
  v: number | string;
  suffix?: string;
  danger?: boolean;
  last?: boolean;
}) {
  return (
    <div
      className={`flex items-center justify-between gap-3 py-2.5 ${
        last ? "" : "border-b border-brand-bg"
      }`}
    >
      <span className="type-body text-brand-muted-strong">{k}</span>
      <span className="shrink-0 text-right">
        <span
          className={`type-card-title tabular-nums ${danger ? "text-rose" : "text-brand-primary"}`}
        >
          {v}
        </span>
        {suffix && <span className="type-hint not-italic text-brand-muted ml-1">{suffix}</span>}
      </span>
    </div>
  );
}

// ── table (many managers) ───────────────────────────────────────────
type SortKey =
  | "active_minutes"
  | "new_leads"
  | "actions"
  | "stage_moves"
  | "kp_sent"
  | "stuck"
  | "last_active";

const COLUMNS: { key: SortKey; label: string }[] = [
  { key: "active_minutes", label: "Активн. время" },
  { key: "new_leads", label: "Добавил лидов" },
  { key: "actions", label: "Действий" },
  { key: "stage_moves", label: "Продвинул" },
  { key: "kp_sent", label: "КП" },
  { key: "stuck", label: "Застряло" },
  { key: "last_active", label: "Был активен" },
];

function ManagerTable({ managers }: { managers: ManagerRow[] }) {
  const router = useRouter();
  const [sortKey, setSortKey] = useState<SortKey>("active_minutes");
  const [dir, setDir] = useState<"asc" | "desc">("desc");

  const sorted = useMemo(() => {
    const val = (m: ManagerRow): number =>
      sortKey === "last_active"
        ? m.last_active_at
          ? Date.parse(m.last_active_at)
          : 0
        : (m[sortKey] as number);
    return [...managers].sort((a, b) => (val(a) - val(b)) * (dir === "asc" ? 1 : -1));
  }, [managers, sortKey, dir]);

  const onSort = (k: SortKey) => {
    if (k === sortKey) setDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortKey(k);
      setDir("desc");
    }
  };

  return (
    <div className="bg-white border border-brand-border rounded-card overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full min-w-3xl border-collapse">
          <thead>
            <tr className="border-b border-brand-border">
              <th scope="col" className="type-table-header text-brand-muted text-left px-5 py-3">Менеджер</th>
              {COLUMNS.map((c) => (
                <th
                  key={c.key}
                  scope="col"
                  aria-sort={sortKey === c.key ? (dir === "asc" ? "ascending" : "descending") : "none"}
                  className="type-table-header text-brand-muted text-right px-4 py-3"
                >
                  <button
                    type="button"
                    onClick={() => onSort(c.key)}
                    className={`inline-flex items-center gap-1 ml-auto hover:text-brand-primary transition-colors ${C.focusRing} ${
                      sortKey === c.key ? "text-brand-primary" : ""
                    }`}
                  >
                    {c.label}
                    {sortKey === c.key &&
                      (dir === "asc" ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}
                  </button>
                </th>
              ))}
              <td className="w-9" />
            </tr>
          </thead>
          <tbody>
            {sorted.map((m) => {
              return (
                <tr
                  key={m.user_id}
                  // Для клавиатуры и новой вкладки остаётся ссылка на имени;
                  // по ней переход делает она сама.
                  onClick={(e) => {
                    if (!(e.target as HTMLElement).closest("a")) router.push(`/team/${m.user_id}`);
                  }}
                  className="border-b border-brand-bg last:border-0 cursor-pointer hover:bg-brand-bg/60"
                >
                  <td className="px-5 py-4">
                    <Link
                      href={`/team/${m.user_id}` as `/team/${string}`}
                      className={`inline-flex items-center gap-3 group ${C.focusRing}`}
                    >
                      <span className="size-8 shrink-0 rounded-full bg-brand-soft text-brand-accent-text flex items-center justify-center type-label">
                        {initials(m.name)}
                      </span>
                      <span className="min-w-0">
                        <span className="type-body font-semibold text-brand-primary group-hover:underline block truncate">
                          {m.name}
                        </span>
                        <span className="type-hint not-italic text-brand-muted block">
                          {roleCaption(m.role)}
                        </span>
                      </span>
                    </Link>
                  </td>
                  {/* Ноль — не тревога: утром в режиме «Сегодня» нули у всех.
                      Красным — только «Застряло» и давний «Был активен». */}
                  <NumCell v={fmtMinutes(m.active_minutes)} />
                  <NumCell v={m.new_leads} />
                  <NumCell v={m.actions} />
                  <NumCell v={m.stage_moves} />
                  <NumCell v={m.kp_sent} />
                  <NumCell v={m.stuck} danger={m.stuck > 0} />
                  <td
                    className={`px-4 py-4 text-right type-body tabular-nums whitespace-nowrap ${lastActiveTone(m.last_active_at)}`}
                  >
                    {lastActiveText(m.last_active_at)}
                  </td>
                  <td className="pr-4">
                    <ChevronRight size={16} className="text-brand-muted" aria-hidden />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function NumCell({ v, danger }: { v: number | string; danger?: boolean }) {
  return (
    <td
      className={`px-4 py-4 text-right type-card-title tabular-nums ${
        danger ? "text-rose" : "text-brand-primary"
      }`}
    >
      {v}
    </td>
  );
}
