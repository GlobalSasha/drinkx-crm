import { mskDate, overdueText } from "@/lib/projects";
import type { ProjectBrief, ProjectStep } from "@/lib/types";

/**
 * Расчёт шкалы проектов. Даты — строки YYYY-MM-DD без часовых поясов,
 * «сегодня» (по Москве) приходит аргументом. Последний день полосы входит в неё.
 */
export type BarKind = "prep" | "pilot" | "step";
/** `unfinished` — этап без отметки «Готово» у завершённого проекта. */
export type BarState = "done" | "active" | "future" | "overdue" | "unfinished";

export interface TimelineRange {
  from: string;
  to: string;
}

/** `left` и `width` — проценты от ширины шкалы. */
export interface Bar {
  id: string;
  left: number;
  width: number;
  kind: BarKind;
  state: BarState;
}

export interface TimelineRow {
  id: string;
  label: string;
  bars: Bar[];
  note?: string;
  /** Где стоит плановый запуск, проценты. Только у проекта в подготовке. */
  plannedAt?: number;
  /** Вся строка словами — для скринридера. */
  description: string;
}

interface Segment {
  id: string;
  kind: BarKind;
  state: BarState;
  from: string;
  to: string;
}

const DAY_MS = 86_400_000;
const MIN_MONTHS = 3;

const toDay = (date: string) => Date.parse(`${date}T00:00:00Z`) / DAY_MS;
const fromDay = (day: number) => new Date(day * DAY_MS).toISOString().slice(0, 10);
const dateText = (date: string) =>
  new Date(`${date}T00:00:00Z`)
    .toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" })
    .replace(/\s*г\.$/, "");

const isFinished = (p: ProjectBrief) => p.status === "won" || p.status === "lost";

/** Место даты на шкале: начало дня или его конец. */
export function datePercent(
  range: TimelineRange,
  date: string,
  edge: "start" | "end" = "start",
): number {
  const from = toDay(range.from);
  const day = toDay(date) + (edge === "end" ? 1 : 0);
  return ((day - from) / (toDay(range.to) + 1 - from)) * 100;
}

function mainSegments(p: ProjectBrief, today: string): Segment[] {
  const finished = p.finished_at ? mskDate(p.finished_at) : null;
  const created = mskDate(p.created_at);
  const segments: Segment[] = [];

  if (!p.started_on) {
    const planned = p.planned_start && p.planned_start > today ? p.planned_start : today;
    segments.push({
      id: `${p.id}-prep`,
      kind: "prep",
      state: finished ? "done" : "active",
      from: created,
      to: finished ?? planned,
    });
    return segments;
  }

  if (created < p.started_on) {
    segments.push({
      id: `${p.id}-prep`,
      kind: "prep",
      state: "done",
      from: created,
      to: fromDay(toDay(p.started_on) - 1),
    });
  }
  segments.push({
    id: `${p.id}-pilot`,
    kind: "pilot",
    state: finished ? "done" : "active",
    from: p.started_on,
    to: finished ?? today,
  });
  return segments;
}

function stepState(p: ProjectBrief, step: ProjectStep, from: string, today: string): BarState {
  if (step.done) return "done";
  // У завершённого проекта сроки уже не важны: ни просрочки, ни «идёт».
  if (isFinished(p)) return "unfinished";
  if (step.ends_on && step.ends_on < today) return "overdue";
  return from > today ? "future" : "active";
}

function stepSegment(p: ProjectBrief, step: ProjectStep, today: string): Segment | null {
  const from = step.starts_on ?? step.ends_on;
  const to = step.ends_on ?? step.starts_on;
  if (!from || !to) return null;
  return { id: step.id, kind: "step", state: stepState(p, step, from, today), from, to };
}

const stepSegments = (p: ProjectBrief, today: string) =>
  p.steps.map((s) => stepSegment(p, s, today)).filter((s) => s !== null);

function toBar({ id, kind, state, from, to }: Segment, range: TimelineRange): Bar {
  const left = datePercent(range, from);
  return { id, kind, state, left, width: datePercent(range, to, "end") - left };
}

const STEP_WORD: Record<BarState, string> = {
  done: "готово",
  active: "идёт",
  future: "не начат",
  overdue: "просрочен",
  unfinished: "не завершён",
};

function describe(name: string, { from, to }: Segment, state: string): string {
  const dates = from === to ? dateText(from) : `${dateText(from)} — ${dateText(to)}`;
  return `${name}: ${dates}, ${state}.`;
}

function describeStep(p: ProjectBrief, step: ProjectStep, segment: Segment | null): string {
  if (!segment) return `${step.name}: ${step.done ? "без срока, готово" : "без срока"}.`;
  return describe(step.name, segment, STEP_WORD[segment.state]);
}

function mainRow(p: ProjectBrief, range: TimelineRange, today: string): Omit<TimelineRow, "label"> {
  const segments = mainSegments(p, today);
  const planned = p.status === "preparation" ? p.planned_start : null;
  const words = segments.map((s) =>
    s.kind === "prep"
      ? describe("Подготовка", s, s.state === "done" ? "завершена" : "идёт")
      : describe("Пилот", s, s.state === "done" ? "завершён" : "идёт"),
  );
  if (planned) words.push(`Плановый запуск: ${dateText(planned)}.`);
  return {
    id: p.id,
    bars: segments.map((s) => toBar(s, range)),
    note: p.status === "preparation" && !planned ? "Дата запуска не указана" : undefined,
    plannedAt: planned ? datePercent(range, planned) : undefined,
    description: words.join(" "),
  };
}

/** Целые месяцы, в которые помещается всё нарисованное и сегодня; минимум три. */
export function timelineRange(projects: ProjectBrief[], today: string): TimelineRange {
  const dates = [today];
  for (const p of projects) {
    for (const s of [...mainSegments(p, today), ...stepSegments(p, today)]) {
      dates.push(s.from, s.to);
    }
    if (p.status === "preparation" && p.planned_start) dates.push(p.planned_start);
  }
  dates.sort();
  const monthIndex = (date: string) =>
    (Number(date.slice(0, 4)) - 1970) * 12 + Number(date.slice(5, 7)) - 1;
  const first = monthIndex(dates[0]);
  const last = Math.max(monthIndex(dates[dates.length - 1]), first + MIN_MONTHS - 1);
  return {
    from: fromDay(Date.UTC(1970, first) / DAY_MS),
    // Нулевой день следующего месяца — последний день этого.
    to: fromDay(Date.UTC(1970, last + 1, 0) / DAY_MS),
  };
}

/** Проект одной строкой — для общей шкалы. */
export function overviewRow(p: ProjectBrief, range: TimelineRange, today: string): TimelineRow {
  const row = mainRow(p, range, today);
  const steps = stepSegments(p, today);
  const overdue = overdueText(steps.filter((s) => s.state === "overdue").length);
  return {
    ...row,
    label: p.company_name,
    note: [overdue, row.note].filter(Boolean).join(" · ") || undefined,
    bars: [...row.bars, ...steps.map((s) => toBar(s, range))],
    description: [
      row.description,
      ...p.steps.map((s) => describeStep(p, s, stepSegment(p, s, today))),
    ].join(" "),
  };
}

/** Строки одного проекта: подготовка и пилот, затем этапы в порядке сервера. */
export function projectRows(p: ProjectBrief, range: TimelineRange, today: string): TimelineRow[] {
  return [
    { ...mainRow(p, range, today), label: "Подготовка и пилот" },
    ...p.steps.map((step) => {
      const segment = stepSegment(p, step, today);
      return {
        id: step.id,
        label: step.name,
        bars: segment ? [toBar(segment, range)] : [],
        note: !segment ? "Укажите срок" : segment.state === "overdue" ? "Просрочен" : undefined,
        description: describeStep(p, step, segment),
      };
    }),
  ];
}

const MONTHS = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"];

interface TimelineMonth {
  key: string;
  label: string;
  left: number;
  width: number;
}

/** Месяцы шкалы; год подписан у первого и у каждого января. */
export function timelineMonths(range: TimelineRange): TimelineMonth[] {
  const months: TimelineMonth[] = [];
  for (let from = range.from; from <= range.to; ) {
    const [year, month] = from.split("-").map(Number);
    const next = fromDay(Date.UTC(year, month) / DAY_MS);
    const left = datePercent(range, from);
    const withYear = month === 1 || months.length === 0;
    months.push({
      key: from,
      label: withYear ? `${MONTHS[month - 1]} ${year}` : MONTHS[month - 1],
      left,
      width: datePercent(range, next) - left,
    });
    from = next;
  }
  return months;
}
