"use client";
// «Потенциальный бюджет» on the head/admin /today: money in open deals on the
// late stages, from the amounts and months managers put on the lead card.
// Three groups, no probability weighting: «Договор и оплата» is almost a fact,
// «Близко к решению» and «Думают» are what may come. Deals missing an amount or
// a month are listed so the head knows whom to ask. Data: GET /company/budget.
// Rental deals carry a monthly fee, not a one-off sum, so they are never added
// to the totals: they show next to them as «+ N/мес аренда».
import Link from "next/link";
import { AlertTriangle, ChevronRight, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/Card";
import { C } from "@/lib/design-system";
import { plural } from "@/lib/today-summary";
import { useCompanyBudget, useDecideBudgetSuggestion } from "@/lib/hooks/use-company";
import type { BudgetSuggestion, BudgetTierKey, CompanyBudget } from "@/lib/types";

// Contract — solid green, close — light green, thinking — grey.
export const TIER_BAR: Record<BudgetTierKey, string> = {
  contract: "bg-success",
  close: "bg-success/40",
  thinking: "bg-brand-muted/40",
};

const TIERS: BudgetTierKey[] = ["contract", "close", "thinking"];

/** «2,3 млн», «940 тыс», «37 000 ₽» — short enough for a chart label. */
export function formatMoney(v: number): string {
  if (v >= 1_000_000) {
    const m = v / 1_000_000;
    return `${m.toLocaleString("ru-RU", { maximumFractionDigits: m >= 10 ? 0 : 1 })} млн`;
  }
  if (v >= 10_000) return `${Math.round(v / 1000).toLocaleString("ru-RU")} тыс`;
  return `${Math.round(v).toLocaleString("ru-RU")} ₽`;
}

/** «+ 30 тыс/мес аренда» — monthly rental fees, kept apart from sale sums. */
export function rentalLabel(mrr: number): string {
  return `+ ${formatMoney(mrr)}/мес аренда`;
}

/** «дек», or «янв 2027» when the month is not in the current year. */
export function monthLabel(iso: string | null, now = new Date()): string {
  if (!iso) return "не указан";
  const d = new Date(`${iso}T00:00:00`);
  const m = d.toLocaleDateString("ru-RU", { month: "short" }).replace(".", "");
  return d.getFullYear() === now.getFullYear() ? m : `${m} ${d.getFullYear()}`;
}

export function BudgetCard() {
  const { data, isLoading, isError } = useCompanyBudget();
  return (
    <Card className="mb-5">
      <CardHeader>
        <div>
          <CardTitle>Потенциальный бюджет</CardTitle>
          <CardDescription>Открытые сделки на поздних этапах · суммы и месяцы из карточек лидов</CardDescription>
        </div>
      </CardHeader>
      {isError ? (
        <p className="type-body text-rose py-6 text-center">Не удалось загрузить — обновите страницу.</p>
      ) : isLoading || !data ? (
        <div className="h-32 rounded-lg bg-brand-panel animate-pulse" aria-hidden />
      ) : (
        <Body data={data} />
      )}
    </Card>
  );
}

function Body({ data }: { data: CompanyBudget }) {
  const contract = data.tiers.find((t) => t.key === "contract");
  const total = data.total_amount;
  const rental = data.total_rental_mrr ?? 0;
  return (
    <div className="space-y-6">
      <div>
        <p className="flex flex-wrap items-baseline gap-x-2">
          <span className="type-kpi-number text-brand-primary tabular-nums">{formatMoney(total)}</span>
          {contract && contract.amount > 0 && (
            <span className="type-body text-brand-muted">из них по договору {formatMoney(contract.amount)}</span>
          )}
          {rental > 0 && (
            <span className="type-body text-brand-muted-strong tabular-nums">{rentalLabel(rental)}</span>
          )}
        </p>
        {total > 0 && (
          <div className="mt-3 flex h-3 overflow-hidden rounded-full bg-brand-panel" aria-hidden>
            {data.tiers.map((t) =>
              t.amount > 0 ? (
                <div key={t.key} className={TIER_BAR[t.key]} style={{ width: `${(t.amount / total) * 100}%` }} />
              ) : null,
            )}
          </div>
        )}
      </div>

      <div className="grid gap-4 sm:grid-cols-3">
        {data.tiers.map((t) => (
          <div key={t.key}>
            <p className="flex items-center gap-2 type-label text-brand-muted-strong">
              <span className={`size-2 rounded-sm ${TIER_BAR[t.key]}`} aria-hidden />
              {t.label}
            </p>
            <p className="type-card-title text-brand-primary tabular-nums mt-1">{formatMoney(t.amount)}</p>
            {(t.rental_mrr ?? 0) > 0 && (
              <p className="type-caption text-brand-muted-strong tabular-nums">{rentalLabel(t.rental_mrr ?? 0)}</p>
            )}
            <p
              className={`type-caption tabular-nums ${t.with_amount < t.deals ? "text-brand-muted-strong font-semibold" : "text-brand-muted"}`}
            >
              {t.deals === 0
                ? "сделок нет"
                : t.with_amount === t.deals
                  ? `${t.deals} ${plural(t.deals, "сделка", "сделки", "сделок")}, суммы у всех`
                  : `сумма у ${t.with_amount} из ${t.deals}`}
            </p>
          </div>
        ))}
      </div>

      <Months data={data} />
      <Suggestions data={data} />
      <Gaps data={data} />
    </div>
  );
}

/** Месяц уже прошёл: сделка «на октябрь» в декабре — повод уточнить срок. */
export function monthPassed(iso: string, now = new Date()): boolean {
  const d = new Date(`${iso}T00:00:00`);
  return d.getFullYear() * 12 + d.getMonth() < now.getFullYear() * 12 + now.getMonth();
}

/** «Когда могут подписать»: строка на месяц с горизонтальной полосой по
 *  группам. Сумма без месяца — одной строкой текста, а не столбиком: пока
 *  месяцы не заполнены, такой столбик съедал бы всю шкалу и ничего не говорил. */
function Months({ data }: { data: CompanyBudget }) {
  const sum = (m: CompanyBudget["months"][number]) => m.contract + m.close + m.thinking;
  const dated = data.months.filter((m) => m.month);
  const undated = data.months.filter((m) => !m.month).reduce((acc, m) => acc + sum(m), 0);
  if (dated.length === 0 && undated === 0) return null;
  const max = Math.max(1, ...dated.map(sum));
  return (
    <section aria-label="Когда могут подписать">
      <h4 className="type-button text-brand-primary mb-3">Когда могут подписать</h4>
      {dated.length === 0 ? (
        <p className="type-body text-brand-muted">
          Месяц пока не указан ни у одной сделки. Заполните «Ожидаемый месяц» в карточке лида — здесь
          появится разбивка по месяцам.
        </p>
      ) : (
        <ul className="space-y-2">
          {dated.map((m) => {
            const past = monthPassed(m.month as string);
            return (
              <li
                key={m.month}
                className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)_auto] items-center gap-3"
              >
                <span className={`type-label truncate ${past ? "text-rose" : "text-brand-muted-strong"}`}>
                  {monthLabel(m.month)}
                  {past && " · прошёл"}
                </span>
                <div className="flex h-2 overflow-hidden rounded-full bg-brand-panel" aria-hidden>
                  {TIERS.map((k) =>
                    m[k] > 0 ? (
                      <div key={k} className={TIER_BAR[k]} style={{ width: `${(m[k] / max) * 100}%` }} />
                    ) : null,
                  )}
                </div>
                <span className="type-label tabular-nums text-brand-primary">{formatMoney(sum(m))}</span>
              </li>
            );
          })}
        </ul>
      )}
      {dated.length > 0 && undated > 0 && (
        <p className="type-caption text-brand-muted mt-2">Без месяца — {formatMoney(undated)}</p>
      )}
    </section>
  );
}

const ROW_GRID =
  "grid grid-cols-1 sm:grid-cols-[200px_minmax(0,1fr)_auto_16px] gap-x-4 gap-y-1 py-2 px-2 -mx-2 rounded-md";

function Gaps({ data }: { data: CompanyBudget }) {
  if (data.gaps_total === 0) return null;
  return (
    <section aria-label="Нет суммы или месяца">
      <h4 className="inline-flex items-center gap-2 type-button text-warning mb-2">
        <AlertTriangle size={18} aria-hidden />
        Нет суммы или месяца · {data.gaps_total}
      </h4>
      <ul>
        {data.gaps.map((g) => (
          <li key={g.lead_id} className="border-t border-brand-border first:border-t-0">
            <Link
              // eslint-disable-next-line @typescript-eslint/no-explicit-any
              href={`/leads/${g.lead_id}` as any}
              title={`Открыть карточку: ${g.company_name}`}
              className={`group ${ROW_GRID} items-baseline hover:bg-brand-bg transition-colors ${C.focusRing}`}
            >
              <span className="type-body font-medium text-brand-primary group-hover:text-brand-accent-text truncate">
                {g.company_name}
              </span>
              <span className="type-body text-brand-muted truncate">
                {g.stage_name}
                {g.manager_name ? ` · ${g.manager_name}` : ""}
              </span>
              <span className="type-caption text-warning">
                {[!g.has_amount && "нет суммы", !g.has_month && "нет месяца"].filter(Boolean).join(", ")}
              </span>
              <ChevronRight
                size={16}
                className="hidden sm:block self-center text-brand-muted group-hover:text-brand-accent-text"
                aria-hidden
              />
            </Link>
          </li>
        ))}
      </ul>
      {data.gaps_total > data.gaps.length && (
        <p className="type-hint not-italic text-brand-muted mt-2">
          Показаны {data.gaps.length} из {data.gaps_total}. Остальные — в воронке на тех же этапах.
        </p>
      )}
    </section>
  );
}

/** «4 шт · март 2027 · 1,9 млн» */
export function suggestionFacts(sg: BudgetSuggestion, now = new Date()): string {
  const parts: string[] = [];
  if (sg.quantity) parts.push(`${sg.quantity} шт`);
  if (sg.close_month) {
    const d = new Date(`${sg.close_month}T00:00:00`);
    const m = d.toLocaleDateString("ru-RU", { month: "long" });
    parts.push(d.getFullYear() === now.getFullYear() ? m : `${m} ${d.getFullYear()}`);
  }
  if (sg.amount) parts.push(formatMoney(sg.amount));
  return parts.join(" · ");
}

/** Комментарий старше этого — повод проверить, не поменялось ли всё с тех пор. */
const STALE_QUOTE_DAYS = 60;

/** «из комментария 8 июля 2026» + давно ли. Без даты (старые подсказки) — null. */
export function quoteAge(iso: string | null | undefined, now = new Date()): { text: string; stale: boolean } | null {
  if (!iso) return null;
  const d = new Date(iso);
  const date = d.toLocaleDateString("ru-RU", {
    day: "numeric",
    month: "long",
    ...(d.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }),
  });
  const days = Math.floor((now.getTime() - d.getTime()) / 86_400_000);
  return { text: `из комментария ${date}`, stale: days > STALE_QUOTE_DAYS };
}

function Suggestions({ data }: { data: CompanyBudget }) {
  const items = data.suggestions ?? [];
  const decide = useDecideBudgetSuggestion();
  if (items.length === 0) return null;
  const total = data.suggestions_total ?? items.length;
  return (
    <section aria-label="Нашлось в комментариях">
      <h4 className="inline-flex items-center gap-2 type-button text-info mb-1">
        <Sparkles size={18} aria-hidden />
        Нашлось в комментариях · {total}
      </h4>
      <p className="type-hint not-italic text-brand-muted mb-2">
        ИИ прочитал комментарии по сделкам без суммы или месяца. «Принять» запишет в карточку только
        пустые поля.
      </p>
      <ul>
        {items.map((sg) => {
          const busy = decide.isPending && decide.variables?.id === sg.id;
          return (
            <li
              key={sg.id}
              className="grid grid-cols-1 sm:grid-cols-[200px_minmax(0,1fr)_auto] gap-x-4 gap-y-2 border-t border-brand-border first:border-t-0 py-3"
            >
              <Link
                // eslint-disable-next-line @typescript-eslint/no-explicit-any
                href={`/leads/${sg.lead_id}` as any}
                className={`type-body font-medium text-brand-primary hover:text-brand-accent-text truncate rounded-md ${C.focusRing}`}
              >
                {sg.company_name}
              </Link>
              <div className="min-w-0">
                <p className="type-body text-brand-primary tabular-nums">{suggestionFacts(sg)}</p>
                <p className="type-caption text-brand-muted mt-1">«{sg.quote}»</p>
                {(() => {
                  const age = quoteAge(sg.quote_at);
                  if (!age) return null;
                  return (
                    <p className={`type-caption mt-1 ${age.stale ? "text-brand-muted-strong font-semibold" : "text-brand-muted"}`}>
                      {age.text}
                      {age.stale && " — давно, проверьте, актуально ли"}
                    </p>
                  );
                })()}
              </div>
              <div className="flex items-start gap-2">
                <Button
                  size="sm"
                  variant="pill"
                  disabled={busy}
                  onClick={() => decide.mutate({ id: sg.id, decision: "accept" })}
                >
                  Принять
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={busy}
                  onClick={() => decide.mutate({ id: sg.id, decision: "dismiss" })}
                >
                  Скрыть
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      {decide.isError && (
        <p className="type-caption text-rose mt-2">Не получилось сохранить — попробуйте ещё раз.</p>
      )}
    </section>
  );
}
