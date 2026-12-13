import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { CompanyInflow } from "@/lib/types";

const data: CompanyInflow = {
  timezone: "Europe/Moscow",
  today: "2026-10-29",
  days: [
    { bucket: "2026-10-29", source: "Сайт", count: 2 },
    { bucket: "2026-10-29", source: "Вручную и загрузка базы", count: 80 },
    { bucket: "2026-10-28", source: "Сайт", count: 1 },
  ],
  months: [
    { bucket: "2026-10-01", source: "Сайт", count: 3 },
    { bucket: "2026-10-01", source: "Вручную и загрузка базы", count: 80 },
  ],
  sources: [
    { name: "Сайт", is_paid: false, is_manual: false, total: 3 },
    { name: "Вручную и загрузка базы", is_paid: false, is_manual: true, total: 80 },
  ],
  reaction: {
    current: { total: 0, touched: 0, median_hours: null, within_hour: 0 },
    previous: { total: 0, touched: 0, median_hours: null, within_hour: 0 },
    waiting_count: 0,
    waiting: [],
  },
};

vi.mock("@/lib/hooks/use-company", () => ({
  useCompanyInflow: () => ({ data, isLoading: false, isError: false }),
}));

import { InflowCard, MonthTick } from "./InflowCard";

function todayStat() {
  const label = screen.getByText("Сегодня");
  return within(label.parentElement as HTMLElement);
}

describe("InflowCard", () => {
  it("leaves the base-load bucket out of the numbers until it is switched on", async () => {
    render(<InflowCard />);

    const manual = screen.getByRole("button", { name: /Вручную и загрузка базы/ });
    expect(manual).toHaveAttribute("aria-pressed", "false");
    expect(todayStat().getByText("2")).toBeInTheDocument();
    expect(todayStat().getByText("вчера 1")).toBeInTheDocument();

    await userEvent.click(manual);
    expect(manual).toHaveAttribute("aria-pressed", "true");
    expect(todayStat().getByText("82")).toBeInTheDocument();
  });

  it("switches the table to months", async () => {
    render(<InflowCard />);
    await userEvent.click(screen.getByRole("button", { name: "По месяцам" }));
    expect(screen.getByRole("columnheader", { name: "Этот месяц" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Прошлый" })).toBeInTheDocument();
  });

  it("adds a «Всего» row over the switched-on sources", async () => {
    render(<InflowCard />);
    const totalRow = () => screen.getByRole("rowheader", { name: "Всего" }).closest("tr") as HTMLElement;
    // 30 дней: только «Сайт» (3), загрузка базы выключена.
    expect(within(totalRow()).getAllByText("3").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: /Вручную и загрузка базы/ }));
    expect(within(totalRow()).getAllByText("83").length).toBeGreaterThan(0);
  });
});


describe("MonthTick", () => {
  it("пишет итог под каждым месяцем, даже если верхний источник нулевой", () => {
    const { container } = render(
      <svg>
        <MonthTick x={10} y={10} payload={{ value: "нояб", index: 1 }} totals={[0, 135]} />
        <MonthTick x={30} y={10} payload={{ value: "окт", index: 0 }} totals={[0, 135]} />
      </svg>,
    );
    const texts = [...container.querySelectorAll("text")].map((t) => t.textContent);
    expect(texts).toEqual(["нояб", "135", "окт", "—"]);
  });
});
