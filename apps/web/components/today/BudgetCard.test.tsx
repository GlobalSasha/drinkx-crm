import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CompanyBudget } from "@/lib/types";

const { budgetMock } = vi.hoisted(() => ({ budgetMock: vi.fn() }));
const { decideMock } = vi.hoisted(() => ({ decideMock: vi.fn() }));
vi.mock("@/lib/hooks/use-company", () => ({
  useCompanyBudget: () => budgetMock(),
  useDecideBudgetSuggestion: () => ({ mutate: decideMock, isPending: false, isError: false, variables: undefined }),
}));

import { BudgetCard, formatMoney, monthLabel, monthPassed, quoteAge } from "./BudgetCard";

const data: CompanyBudget = {
  total_amount: 9_120_000,
  tiers: [
    { key: "contract", label: "Договор и оплата", deals: 2, with_amount: 2, amount: 2_320_000 },
    { key: "close", label: "Близко к решению", deals: 33, with_amount: 4, amount: 5_200_000 },
    { key: "thinking", label: "Думают", deals: 12, with_amount: 1, amount: 1_600_000 },
  ],
  months: [
    { month: "2026-12-01", contract: 2_320_000, close: 0, thinking: 0 },
    { month: null, contract: 0, close: 5_200_000, thinking: 1_600_000 },
  ],
  gaps: [
    {
      lead_id: "l1",
      company_name: "Кофейня у дома",
      stage_name: "Думают",
      tier: "thinking",
      manager_name: "Дмитрий",
      has_amount: false,
      has_month: false,
    },
  ],
  gaps_total: 40,
};

describe("formatMoney / monthLabel", () => {
  it("коротко пишет суммы", () => {
    expect(formatMoney(2_320_000)).toBe("2,3 млн");
    expect(formatMoney(51_600_000)).toBe("52 млн");
    expect(formatMoney(940_000)).toBe("940 тыс");
    expect(formatMoney(0).replace(/\s/g, " ")).toBe("0 ₽");
  });
  it("месяц: год только если не текущий", () => {
    const now = new Date(2026, 11, 13);
    expect(monthLabel("2026-12-01", now)).toBe("дек");
    expect(monthLabel("2027-03-01", now)).toBe("март 2027");
    expect(monthLabel(null, now)).toBe("не указан");
  });
});

describe("BudgetCard", () => {
  beforeEach(() => budgetMock.mockReset());

  it("показывает итог, группы, пробелы со ссылкой на лид", () => {
    budgetMock.mockReturnValue({ data, isLoading: false, isError: false });
    render(<BudgetCard />);
    expect(screen.getByText("9,1 млн")).toBeInTheDocument();
    expect(screen.getByText("из них по договору 2,3 млн")).toBeInTheDocument();
    expect(screen.getByText("2 сделки, суммы у всех")).toBeInTheDocument();
    expect(screen.getByText("сумма у 4 из 33")).toBeInTheDocument();
    expect(screen.getByText("Нет суммы или месяца · 40")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Кофейня у дома/ })).toHaveAttribute("href", "/leads/l1");
    expect(screen.getByText("нет суммы, нет месяца")).toBeInTheDocument();
    expect(screen.getByText("Показаны 1 из 40. Остальные — в воронке на тех же этапах.")).toBeInTheDocument();
  });

  it("аренда — отдельной строкой, с продажами не складывается", () => {
    budgetMock.mockReturnValue({
      data: {
        ...data,
        total_rental_mrr: 75_000,
        tiers: data.tiers.map((t) => (t.key === "contract" ? { ...t, rental_mrr: 30_000 } : t)),
      },
      isLoading: false,
      isError: false,
    });
    render(<BudgetCard />);
    expect(screen.getByText("9,1 млн")).toBeInTheDocument(); // итог — только продажи
    expect(screen.getByText("+ 75 тыс/мес аренда")).toBeInTheDocument();
    expect(screen.getByText("+ 30 тыс/мес аренда")).toBeInTheDocument();
    expect(screen.getAllByText(/аренда/)).toHaveLength(2); // у групп без аренды строки нет
  });

  it("без аренды строки про аренду нет", () => {
    budgetMock.mockReturnValue({ data, isLoading: false, isError: false });
    render(<BudgetCard />);
    expect(screen.queryByText(/аренда/)).not.toBeInTheDocument();
  });

  it("подсказки ИИ: факты, цитата, принять/скрыть", () => {
    budgetMock.mockReturnValue({
      data: {
        ...data,
        suggestions: [
          {
            id: "s1",
            lead_id: "l2",
            company_name: "Сеть «Кофе тут»",
            stage_name: "Коммерческое предложение",
            amount: null,
            quantity: 4,
            close_month: "2027-03-01",
            quote: "Будут покупать в начале марта 4шт аеромилка",
          },
        ],
        suggestions_total: 1,
      },
      isLoading: false,
      isError: false,
    });
    render(<BudgetCard />);
    expect(screen.getByText("Нашлось в комментариях · 1")).toBeInTheDocument();
    expect(screen.getByText("4 шт · март 2027")).toBeInTheDocument();
    expect(screen.getByText("«Будут покупать в начале марта 4шт аеромилка»")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Принять" }));
    expect(decideMock).toHaveBeenCalledWith({ id: "s1", decision: "accept" });
    fireEvent.click(screen.getByRole("button", { name: "Скрыть" }));
    expect(decideMock).toHaveBeenCalledWith({ id: "s1", decision: "dismiss" });
  });

  it("ошибка загрузки", () => {
    budgetMock.mockReturnValue({ data: undefined, isLoading: false, isError: true });
    render(<BudgetCard />);
    expect(screen.getByText(/Не удалось загрузить/)).toBeInTheDocument();
  });
});

describe("«Когда могут подписать»", () => {
  it("месяцы — строками, сумма без месяца — одной строкой", () => {
    budgetMock.mockReturnValue({ data, isLoading: false, isError: false });
    render(<BudgetCard />);
    const section = screen.getByRole("region", { name: "Когда могут подписать" });
    expect(within(section).getByText(/Без месяца — 6,8 млн/)).toBeInTheDocument();
    expect(within(section).queryByText("не указан")).not.toBeInTheDocument();
  });

  it("ни одного месяца — подсказка вместо графика", () => {
    budgetMock.mockReturnValue({
      data: { ...data, months: [{ month: null, contract: 1, close: 0, thinking: 0 }] },
      isLoading: false,
      isError: false,
    });
    render(<BudgetCard />);
    expect(screen.getByText(/Месяц пока не указан ни у одной сделки/)).toBeInTheDocument();
  });

  it("прошедший месяц помечен", () => {
    const now = new Date("2026-12-13T12:00:00");
    expect(monthPassed("2026-10-01", now)).toBe(true);
    expect(monthPassed("2026-12-01", now)).toBe(false);
  });
});

describe("quoteAge", () => {
  const now = new Date("2026-12-14T12:00:00");
  it("свежий комментарий — просто дата", () => {
    expect(quoteAge("2026-11-24T10:00:00Z", now)).toEqual({ text: "из комментария 24 ноября", stale: false });
  });
  it("старше 60 дней — помечен", () => {
    expect(quoteAge("2026-07-08T10:00:00Z", now)).toEqual({ text: "из комментария 8 июля", stale: true });
  });
  it("прошлый год — с годом; без даты — ничего", () => {
    expect(quoteAge("2025-12-01T10:00:00Z", now)?.text).toBe("из комментария 1 декабря 2025 г.");
    expect(quoteAge(null, now)).toBeNull();
  });
});
