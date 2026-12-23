"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/cn";
import { C } from "@/lib/design-system";
import {
  datePercent,
  timelineMonths,
  type Bar,
  type BarState,
  type TimelineRange,
  type TimelineRow,
} from "@/lib/project-timeline";

interface Props {
  rows: TimelineRow[];
  range: TimelineRange;
  /** Сегодня по Москве, YYYY-MM-DD. */
  today: string;
  onRowClick?: (id: string) => void;
  /** Общая шкала: что показать под названием строки вместо `note`. Подписи
   *  становятся выше и шире, полосы стоят вверху строки. Только `span`. */
  details?: (row: TimelineRow) => ReactNode;
}

/** Уже этого месяц не сжимается: дальше шкала прокручивается внутри себя. */
const MONTH_MIN_REM = 4;

// Состояние видно и без цвета: заливка, контур, пунктир, высота.
const STEP_STYLE: Record<BarState, string> = {
  done: "bg-success",
  active: "border-2 border-info bg-white",
  future: "border border-dashed border-brand-muted bg-white",
  overdue: "z-10 bg-rose",
  unfinished: "border border-dashed border-brand-muted bg-white",
};

const STEP_LEGEND: Record<BarState, string> = {
  done: "Этап готов",
  active: "Этап идёт",
  future: "Этап не начат",
  overdue: "Этап просрочен",
  unfinished: "Этап не завершён",
};

function barStyle({ kind, state }: Pick<Bar, "kind" | "state">): string {
  if (kind === "prep") return "border border-brand-muted bg-brand-panel";
  if (kind === "pilot") return "bg-brand-accent";
  return STEP_STYLE[state];
}

/** В общей шкале этапы — тонкие полосы под полосой проекта. */
function barPlace({ kind, state }: Bar, mixed: boolean): string {
  if (!mixed) return cn("top-1/2 -translate-y-1/2", state === "overdue" ? "h-5" : "h-3");
  if (kind !== "step") return "top-2 h-3";
  return cn("top-8 -translate-y-1/2", state === "overdue" ? "h-3" : "h-2");
}

const PLANNED_STYLE = "h-3 w-3 rotate-45 border-2 border-white bg-brand-primary";

/** Шкала проектов. Ставить на белую карточку: колонка подписей залита белым. */
export function ProjectTimeline({ rows, range, today, onRowClick, details }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const todayLine = useRef<HTMLDivElement>(null);
  const months = timelineMonths(range);
  const todayAt = datePercent(range, today, "end");
  const labelWidth = cn("w-32 sm:w-48", details && "lg:w-64");

  // Длинная шкала открывается на сегодняшнем дне, а не на старых месяцах.
  useEffect(() => {
    const box = scroller.current;
    const line = todayLine.current;
    if (!box || !line) return;
    const offset = line.getBoundingClientRect().left - box.getBoundingClientRect().left;
    box.scrollLeft += offset - box.clientWidth * 0.75;
  }, [range.from, range.to, today]);

  return (
    <div>
      <div
        ref={scroller}
        role="region"
        aria-label="Шкала сроков"
        tabIndex={0}
        className={cn("overflow-x-auto rounded-md", C.focusRing)}
      >
        <div className="relative w-max min-w-full">
          <div aria-hidden className={cn("absolute inset-y-0 left-32 right-0 sm:left-48", details && "lg:left-64")}>
            {months.map((m) => (
              <div
                key={m.key}
                className="type-caption absolute inset-y-0 overflow-hidden whitespace-nowrap border-l border-brand-border pl-1 text-brand-muted"
                style={{ left: `${m.left}%`, width: `${m.width}%` }}
              >
                {m.label}
              </div>
            ))}
            <div
              ref={todayLine}
              className="absolute bottom-0 top-6 z-10 border-l-2 border-brand-primary"
              style={{ left: `${todayAt}%` }}
            >
              <span
                className={cn(
                  "type-label absolute top-0 px-1 text-brand-primary",
                  todayAt > 50 ? "right-full" : "left-0",
                )}
              >
                Сегодня
              </span>
            </div>
          </div>

          {/* Место под месяцы и подпись «Сегодня»; ширину шкалы задают строки. */}
          <div className="flex h-12">
            <div className={cn("sticky left-0 z-20 shrink-0 bg-white", labelWidth)} />
            <div className="flex-1" style={{ minWidth: `${months.length * MONTH_MIN_REM}rem` }} />
          </div>

          <ul>
            {rows.map((row) => (
              <li key={row.id} className={cn(details && "border-t border-brand-border")}>
                {onRowClick ? (
                  <button
                    type="button"
                    onClick={() => onRowClick(row.id)}
                    className="group flex w-full text-left focus-visible:outline-none"
                  >
                    <Row row={row} labelWidth={labelWidth} details={details} />
                  </button>
                ) : (
                  <div className="flex">
                    <Row row={row} labelWidth={labelWidth} details={details} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      </div>
      <Legend rows={rows} />
    </div>
  );
}

function Row({
  row,
  labelWidth,
  details,
}: Pick<Props, "details"> & { row: TimelineRow; labelWidth: string }) {
  const mixed =
    !!details ||
    (row.bars.some((b) => b.kind === "step") && row.bars.some((b) => b.kind !== "step"));
  return (
    <>
      <span
        className={cn(
          "sticky left-0 z-20 flex min-h-11 shrink-0 flex-col bg-white transition-colors group-hover:bg-brand-bg group-focus-visible:ring-2 group-focus-visible:ring-inset group-focus-visible:ring-brand-accent",
          details ? "gap-1 p-2" : "justify-center rounded-md py-1 pr-2",
          labelWidth,
        )}
      >
        <span className="type-label truncate text-brand-primary" title={row.label}>
          {row.label}
        </span>
        {details
          ? details(row)
          : row.note && <span className="type-caption text-brand-muted">{row.note}</span>}
      </span>
      <span className="sr-only">{row.description}</span>
      <span aria-hidden className="relative min-h-11 flex-1 overflow-hidden">
        {row.bars.map((bar) => (
          <span
            key={bar.id}
            className={cn("absolute min-w-2 rounded-full", barPlace(bar, mixed), barStyle(bar))}
            style={{ left: `${bar.left}%`, width: `${bar.width}%` }}
          />
        ))}
        {row.plannedAt !== undefined && (
          <span
            className={cn(
              "absolute -translate-x-1/2",
              mixed ? "top-2" : "top-1/2 -translate-y-1/2",
              PLANNED_STYLE,
            )}
            style={{ left: `${row.plannedAt}%` }}
          />
        )}
      </span>
    </>
  );
}

/** Только то, что есть на шкале. Скринридеру не нужна: у строк есть описание. */
function Legend({ rows }: { rows: TimelineRow[] }) {
  const items = new Map<string, string>();
  for (const bar of rows.flatMap((r) => r.bars)) {
    const label =
      bar.kind === "prep" ? "Подготовка" : bar.kind === "pilot" ? "Пилот" : STEP_LEGEND[bar.state];
    const height = bar.kind === "step" && bar.state === "overdue" ? "h-4" : "h-2";
    items.set(label, cn("w-6 rounded-full", height, barStyle(bar)));
  }
  if (rows.some((r) => r.plannedAt !== undefined)) items.set("Плановый запуск", PLANNED_STYLE);
  return (
    <div
      aria-hidden
      data-testid="timeline-legend"
      className="type-caption mt-3 flex flex-wrap gap-x-4 gap-y-1 text-brand-muted"
    >
      {[...items].map(([label, style]) => (
        <span key={label} className="inline-flex items-center gap-2">
          <span className={style} />
          {label}
        </span>
      ))}
    </div>
  );
}
