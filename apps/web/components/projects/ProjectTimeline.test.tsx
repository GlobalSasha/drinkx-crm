import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { TimelineRow } from "@/lib/project-timeline";
import { ProjectTimeline } from "./ProjectTimeline";

const range = { from: "2026-12-01", to: "2027-02-28" };
const rows: TimelineRow[] = [
  {
    id: "p1",
    label: "Ромашка",
    description: "Подготовка: 2 декабря 2026 — 23 декабря 2026, идёт.",
    note: "Дата запуска не указана",
    bars: [{ id: "p1-prep", left: 1, width: 24, kind: "prep", state: "active" }],
  },
  {
    id: "s1",
    label: "Локации",
    description: "Локации: 20 декабря 2026, просрочен.",
    note: "Просрочен",
    plannedAt: 40,
    bars: [{ id: "s1", left: 21, width: 1, kind: "step", state: "overdue" }],
  },
];

describe("ProjectTimeline", () => {
  it("shows months, the today label and every row with its note", () => {
    render(<ProjectTimeline rows={rows} range={range} today="2026-12-23" />);
    for (const text of ["дек 2026", "янв 2027", "фев", "Сегодня", "Ромашка", "Локации"]) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
    expect(screen.getByText("Дата запуска не указана")).toBeInTheDocument();
  });

  it("gives screen readers a description per row", () => {
    render(<ProjectTimeline rows={rows} range={range} today="2026-12-23" />);
    const [first, second] = screen.getAllByRole("listitem");
    expect(within(first).getByText(rows[0].description)).toHaveClass("sr-only");
    expect(within(second).getByText(rows[1].description)).toHaveClass("sr-only");
  });

  it("explains the shapes it uses, and only those", () => {
    render(<ProjectTimeline rows={rows} range={range} today="2026-12-23" />);
    const legend = screen.getByTestId("timeline-legend");
    expect(legend).toHaveTextContent("Подготовка");
    expect(legend).toHaveTextContent("Этап просрочен");
    expect(legend).toHaveTextContent("Плановый запуск");
    expect(legend).not.toHaveTextContent("Пилот");
  });

  it("does not call an unfinished step of a finished project «not started»", () => {
    const bars = [{ id: "s", left: 1, width: 5, kind: "step", state: "unfinished" }] as const;
    render(<ProjectTimeline rows={[{ ...rows[0], bars: [...bars] }]} range={range} today="2026-12-23" />);
    const legend = screen.getByTestId("timeline-legend");
    expect(legend).toHaveTextContent("Этап не завершён");
    expect(legend).not.toHaveTextContent("Этап не начат");
  });

  it("scrolls inside its own focusable container", () => {
    render(<ProjectTimeline rows={rows} range={range} today="2026-12-23" />);
    const scroller = screen.getByRole("region", { name: "Шкала сроков" });
    expect(scroller).toHaveClass("overflow-x-auto");
    expect(scroller).toHaveAttribute("tabindex", "0");
  });

  it("has no buttons without onRowClick", () => {
    render(<ProjectTimeline rows={rows} range={range} today="2026-12-23" />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("opens a row by mouse and keyboard", async () => {
    const user = userEvent.setup();
    const onRowClick = vi.fn();
    render(<ProjectTimeline rows={rows} range={range} today="2026-12-23" onRowClick={onRowClick} />);
    await user.click(screen.getByRole("button", { name: /Ромашка/ }));
    expect(onRowClick).toHaveBeenLastCalledWith("p1");
    screen.getByRole("button", { name: /Локации/ }).focus();
    await user.keyboard("{Enter}");
    expect(onRowClick).toHaveBeenLastCalledWith("s1");
  });
});
