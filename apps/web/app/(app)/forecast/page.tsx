"use client";

import Link from "next/link";
import { TrendingUp, Wallet, AlertTriangle, Trophy, ArrowUpRight, Radio, Timer } from "lucide-react";
import { pageContainerVariants } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import { useForecast } from "@/lib/hooks/use-forecast";
import { useUtmStats } from "@/lib/hooks/use-utm-stats";
import { useStageDwell } from "@/lib/hooks/use-stage-dwell";
import { useMe } from "@/lib/hooks/use-me";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";
import { Empty, EmptyHeader, EmptyMedia, EmptyTitle, EmptyDescription } from "@/components/ui/Empty";
import { ChartContainer, ChartTooltip, BRAND_CHART_COLORS, CHART_GRID_COLOR, CHART_AXIS_COLOR, CHART_AXIS_LINE_COLOR } from "@/components/ui/Chart";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid } from "recharts";
import { C } from "@/lib/design-system";

function fmtMoney(n: number): string {
  if (!Number.isFinite(n) || n === 0) return "0 ₽";
  if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toFixed(1)} млн ₽`;
  if (Math.abs(n) >= 1_000) return `${(n / 1_000).toFixed(0)} тыс ₽`;
  return `${Math.round(n)} ₽`;
}

export default function ForecastPage() {
  // Суммы, столбцы воронки и список «под угрозой» приходят одним серверным
  // агрегатом: страница ничего не пересчитывает из списка лидов и потому не
  // зависит от того, сколько строк поместилось в одну страницу.
  const { data: forecast, isLoading, isError } = useForecast();
  // Каналы и «где застревают» — только руководителю и админу. Менеджеру
  // запрос не шлём: сервер всё равно ответит 403 (BUG-50). Таблицы у него
  // остаются пустыми, как и описано в /guide.
  const me = useMe().data;
  const isPrivileged = me?.role === "admin" || me?.role === "head";
  const { data: utmStats, isLoading: utmLoading } = useUtmStats({ enabled: isPrivileged });
  const { data: dwell, isLoading: dwellLoading } = useStageDwell({ enabled: isPrivileged });

  const pipelineTotal = forecast?.pipeline_total ?? 0;
  const weightedTotal = forecast?.weighted_total ?? 0;
  const atRiskTotal = forecast?.at_risk_total ?? 0;
  const wonRecent = forecast?.won_recent ?? 0;
  const stageBars = forecast?.stage_bars ?? [];
  const atRiskDeals = forecast?.at_risk_deals ?? [];

  // Ошибка запроса — это ошибка, а не ноль: молчаливые нули читаются как
  // «сделок нет», и именно так выглядел баг с недоступным списком лидов.
  const failed = (
    <p className="type-body text-rose py-6 text-center" role="alert">
      Не удалось загрузить прогноз
    </p>
  );

  return (
    <div className={pageContainerVariants({ surface: "data" })}>
      <PageHeader
        icon={<TrendingUp size={20} />}
        title="Прогноз"
        subtitle="Активная воронка, взвешенный прогноз по вероятностям этапов, риски и закрытые сделки."
      />

      {isError ? (
        failed
      ) : (
      <>
      {/* KPI row */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 mb-6">
        <Kpi
          icon={<Wallet size={16} />}
          label="Воронка"
          value={fmtMoney(pipelineTotal)}
          note="Сумма активных сделок"
          loading={isLoading}
        />
        <Kpi
          icon={<TrendingUp size={16} />}
          label="Взвешенный прогноз"
          value={fmtMoney(weightedTotal)}
          note="С учётом вероятности этапа"
          accent
          loading={isLoading}
        />
        <Kpi
          icon={<AlertTriangle size={16} className="text-rose" />}
          label="Под угрозой"
          value={fmtMoney(atRiskTotal)}
          note="Дольше срока на этапе"
          danger
          loading={isLoading}
        />
        <Kpi
          icon={<Trophy size={16} className="text-success" />}
          label="Закрыто за 90 дней"
          value={fmtMoney(wonRecent)}
          note="Выигранные сделки"
          loading={isLoading}
        />
      </div>

      {/* Stage funnel by money */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>Воронка по сумме</CardTitle>
        </CardHeader>
        {stageBars.length === 0 ? (
          <Empty className="border-0 p-0">
            <EmptyHeader>
              <EmptyMedia variant="icon"><Wallet /></EmptyMedia>
              <EmptyTitle>Нет активных сделок</EmptyTitle>
              <EmptyDescription>
                Укажите сумму сделки в активных лидах — и здесь появится воронка по сумме.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <ChartContainer height={280} aria-label="Воронка по сумме сделок на каждом этапе">
            <BarChart data={stageBars} margin={{ top: 8, right: 12, bottom: 8, left: 12 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={CHART_GRID_COLOR} vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fill: CHART_AXIS_COLOR, fontSize: 11 }}
                axisLine={{ stroke: CHART_AXIS_LINE_COLOR }}
                tickLine={false}
              />
              <YAxis
                tickFormatter={(v) => fmtMoney(Number(v))}
                tick={{ fill: CHART_AXIS_COLOR, fontSize: 11 }}
                axisLine={{ stroke: CHART_AXIS_LINE_COLOR }}
                tickLine={false}
                width={90}
              />
              <ChartTooltip
                formatter={(value: unknown) => [fmtMoney(Number(value)), "Сумма"]}
              />
              <Bar dataKey="total" fill={BRAND_CHART_COLORS[0]} radius={[6, 6, 0, 0]} />
            </BarChart>
          </ChartContainer>
        )}
      </Card>
      </>
      )}

      {/* Acquisition channels — leads grouped by UTM source */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>Каналы привлечения</CardTitle>
        </CardHeader>
        {!utmLoading && (utmStats?.length ?? 0) === 0 ? (
          <Empty className="border-0 p-0">
            <EmptyHeader>
              <EmptyMedia variant="icon"><Radio /></EmptyMedia>
              <EmptyTitle>Пока нет данных по каналам</EmptyTitle>
              <EmptyDescription>
                Лиды с UTM-метками (из веб-форм с <code>?utm_source=…</code>)
                появятся здесь, сгруппированные по источнику.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr className="type-table-header text-brand-muted">
                  <th className="py-2 pr-3">Источник</th>
                  <th className="py-2 px-3 text-right tabular-nums">Лиды</th>
                  <th className="py-2 px-3 text-right tabular-nums">Сделки</th>
                  <th className="py-2 px-3 text-right tabular-nums">Конверсия</th>
                  <th className="py-2 pl-3 text-right tabular-nums">Выручка</th>
                </tr>
              </thead>
              <tbody>
                {utmLoading ? (
                  <tr>
                    <td colSpan={5} className="py-4 type-caption text-brand-muted">…</td>
                  </tr>
                ) : (
                  (utmStats ?? []).map((row) => {
                    const conv = row.leads > 0 ? Math.round((row.won / row.leads) * 100) : 0;
                    return (
                      <tr
                        key={row.source ?? "__none__"}
                        className="border-t border-brand-border"
                      >
                        <td className="py-2.5 pr-3 type-body text-brand-primary">
                          {row.source ?? (
                            <span className="text-brand-muted">Прямые / без UTM</span>
                          )}
                        </td>
                        <td className="py-2.5 px-3 text-right tabular-nums type-body text-brand-primary">
                          {row.leads}
                        </td>
                        <td className="py-2.5 px-3 text-right tabular-nums type-body text-brand-primary">
                          {row.won}
                        </td>
                        <td className="py-2.5 px-3 text-right tabular-nums type-caption text-brand-muted">
                          {conv}%
                        </td>
                        <td className="py-2.5 pl-3 text-right tabular-nums type-body text-brand-primary font-semibold whitespace-nowrap">
                          {fmtMoney(Number(row.won_sum))}
                          {row.won_rental_mrr ? (
                            <span className="block type-caption text-brand-muted font-normal">
                              + аренда {fmtMoney(Number(row.won_rental_mrr))}/мес
                            </span>
                          ) : null}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Stage dwell — where deals get stuck */}
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>Где застревают сделки</CardTitle>
        </CardHeader>
        {!dwellLoading &&
        (dwell ?? []).every((s) => s.completed_count === 0 && s.stuck_count === 0) ? (
          <Empty className="border-0 p-0">
            <EmptyHeader>
              <EmptyMedia variant="icon"><Timer /></EmptyMedia>
              <EmptyTitle>Пока нет данных о переходах</EmptyTitle>
              <EmptyDescription>
                Как только сделки начнут двигаться по этапам, здесь появится
                средняя скорость и список «застрявших».
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left">
              <thead>
                <tr className="type-table-header text-brand-muted">
                  <th className="py-2 pr-3">Этап</th>
                  <th className="py-2 px-3 text-right tabular-nums">Прошло</th>
                  <th className="py-2 px-3 text-right tabular-nums">Медиана</th>
                  <th className="py-2 px-3 text-right tabular-nums">p90</th>
                  <th className="py-2 pl-3 text-right tabular-nums">Застряли</th>
                </tr>
              </thead>
              <tbody>
                {dwellLoading ? (
                  <tr>
                    <td colSpan={5} className="py-4 type-caption text-brand-muted">…</td>
                  </tr>
                ) : (
                  (dwell ?? []).map((s) => (
                    <tr key={s.stage_id} className="border-t border-brand-border">
                      <td className="py-2.5 pr-3 type-body text-brand-primary">{s.stage_name}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums type-caption text-brand-muted">
                        {s.completed_count}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums type-body text-brand-primary">
                        {s.median_days != null ? `${s.median_days} дн` : "—"}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums type-caption text-brand-muted">
                        {s.p90_days != null ? `${s.p90_days} дн` : "—"}
                      </td>
                      <td className="py-2.5 pl-3 text-right tabular-nums">
                        {s.stuck_count > 0 ? (
                          <Badge variant="rose">{s.stuck_count}</Badge>
                        ) : (
                          <span className="type-caption text-brand-muted">0</span>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* At-risk deals list */}
      <Card>
        <CardHeader>
          <CardTitle>Под угрозой — топ-10</CardTitle>
        </CardHeader>
        {isError ? (
          failed
        ) : atRiskDeals.length === 0 ? (
          <Empty className="border-0 p-0">
            <EmptyHeader>
              <EmptyMedia variant="icon"><AlertTriangle /></EmptyMedia>
              <EmptyTitle>Рисков нет</EmptyTitle>
              <EmptyDescription>
                Никакие сделки не стоят на этапе дольше нормы. Так держать.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          <ul className="flex flex-col gap-1.5">
            {atRiskDeals.map((d) => (
              <li key={d.id}>
                <Link
                  href={`/leads/${d.id}`}
                  className="flex items-center gap-3 px-3 py-2.5 rounded-card bg-brand-bg hover:bg-brand-bg/70 transition-colors group"
                >
                  <div className="flex-1 min-w-0">
                    <p className="type-body text-brand-primary truncate">{d.company_name}</p>
                    <span className="inline-flex items-center gap-2 type-caption text-brand-muted mt-0.5">
                      <span>{d.stage_name}</span>
                      <Badge variant="rose">
                        +{d.overdue_days} {d.overdue_days === 1 ? "день" : d.overdue_days < 5 ? "дня" : "дней"}
                      </Badge>
                    </span>
                  </div>
                  <span className="type-body text-brand-primary tabular-nums font-semibold whitespace-nowrap">
                    {fmtMoney(d.amount)}
                  </span>
                  <ArrowUpRight size={14} className="text-brand-muted opacity-0 coarse:opacity-100 group-hover:opacity-100 transition-opacity" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function Kpi({
  icon, label, value, note, accent, danger, loading,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
  note: string;
  accent?: boolean;
  danger?: boolean;
  loading?: boolean;
}) {
  const wrapBg = accent
    ? "bg-brand-soft border border-brand-accent/20"
    : danger
    ? "bg-rose/5 border border-rose/15"
    : "bg-white border border-brand-border";
  const valueColor = accent ? "text-brand-accent-text" : danger ? "text-rose" : C.color.text;
  return (
    <div className={`${wrapBg} rounded-card p-4 flex flex-col gap-1`}>
      <div className="flex items-center gap-2">
        <span className="text-brand-muted">{icon}</span>
        <span className="type-caption text-brand-muted">
          {label}
        </span>
      </div>
      {loading ? (
        <span className="block h-7 w-24 rounded-md bg-brand-panel animate-pulse" />
      ) : (
        <p className={`type-kpi-number tabular-nums ${valueColor}`}>{value}</p>
      )}
      <p className="type-caption text-brand-muted">{note}</p>
    </div>
  );
}
