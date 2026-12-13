"use client";

import type { ManagerRow } from "@/lib/types";

/**
 * Инфографика в шапке /today руководителя: по каждому менеджеру со своими
 * сделками — что он сделал за неделю и что у него горит. Полосы одной метрики
 * считаются от максимума по всем менеджерам, так что карточки можно сравнивать
 * глазами. Без анимаций: экран открывают каждый день.
 */

interface Metric {
  key: "comments" | "stage_moves" | "tasks_overdue" | "no_next_step";
  label: string;
  bar: string;
  text: string;
}

const DONE: Metric[] = [
  { key: "comments", label: "Комментарии", bar: "bg-success", text: "text-brand-primary" },
  { key: "stage_moves", label: "Продвинул вперёд по этапам", bar: "bg-success", text: "text-brand-primary" },
];

const ATTENTION: Metric[] = [
  { key: "tasks_overdue", label: "Просрочено задач", bar: "bg-rose", text: "text-rose" },
  // Цифра — тёмным: мелкий оранжевый текст на белом читается плохо (контраст
  // ниже 4,5). Цвет «внимания» несёт полоска.
  { key: "no_next_step", label: "Сделки без следующего шага", bar: "bg-warning", text: "text-brand-primary" },
];

const ALL = [...DONE, ...ATTENTION];

type Max = Record<Metric["key"], number>;

export function TeamPulse({ managers }: { managers: ManagerRow[] }) {
  const rows = managers.filter((m) => m.in_work > 0).sort((a, b) => b.in_work - a.in_work);
  if (rows.length === 0) return null;

  const max = Object.fromEntries(
    ALL.map((m) => [m.key, Math.max(1, ...rows.map((r) => r[m.key]))]),
  ) as Max;

  return (
    <section className="mt-4" aria-labelledby="team-pulse-title">
      <h2 id="team-pulse-title" className="sr-only">Работа менеджеров за неделю</h2>
      <div className="grid gap-3 lg:grid-cols-2">
        {rows.map((r) => (
          <article key={r.user_id} className="rounded-card border border-brand-border bg-brand-panel/40 p-4">
            <header className="flex items-baseline justify-between gap-3">
              <h3 className="type-card-title text-brand-primary truncate">{r.name}</h3>
              <span className="type-caption text-brand-muted tabular-nums shrink-0">
                {r.in_work} в работе
              </span>
            </header>

            <Group title="За неделю" metrics={DONE} row={r} max={max} />
            <Group title="Требует внимания" metrics={ATTENTION} row={r} max={max} />
          </article>
        ))}
      </div>
    </section>
  );
}

function Group({
  title,
  metrics,
  row,
  max,
}: {
  title: string;
  metrics: Metric[];
  row: ManagerRow;
  max: Max;
}) {
  return (
    <section className="mt-3">
      <h4 className="type-hint not-italic text-brand-muted">{title}</h4>
      <div className="mt-1 space-y-2">
        {metrics.map((m) => {
          const value = row[m.key];
          const pct = value > 0 ? Math.max(4, Math.round((value / max[m.key]) * 100)) : 0;
          return (
            <div key={m.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
              <span className="type-label text-brand-muted-strong truncate">{m.label}</span>
              <span className={`type-button tabular-nums text-right ${value > 0 ? m.text : "text-brand-muted"}`}>
                {value}
              </span>
              <div className="col-span-2 h-2 rounded-full bg-brand-border/60" aria-hidden>
                {pct > 0 && <div className={`h-2 rounded-full ${m.bar}`} style={{ width: `${pct}%` }} />}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
