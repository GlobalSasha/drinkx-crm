import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const query = vi.hoisted(() => ({
  current: { data: undefined, isLoading: false, isError: false } as {
    data?: unknown;
    isLoading: boolean;
    isError: boolean;
  },
}));

vi.mock("@/lib/hooks/use-company", () => ({
  useCompanyDigest: () => query.current,
}));

import { DigestCard, periodLabel, splitClient } from "./DigestCard";

const newLeads = Array.from({ length: 10 }, (_, i) => ({
  id: `n${i}`,
  company_name: `Новый ${i + 1}`,
  city: i === 0 ? "Казань" : null,
  source: i === 0 ? "Сайт" : null,
  manager: i === 0 ? "Дмитрий" : null,
  created_at: "2026-11-27T10:00:00Z",
}));

const digest = {
  created_at: "2026-11-28T00:05:00Z",
  period_from: "2026-11-23T00:00:00Z",
  period_to: "2026-11-28T00:00:00Z",
  comments: 57,
  leads: 34,
  sections: [
    {
      key: "progress",
      title: "Продвинулись",
      items: [
        { client: "Гуру кофе (СПб)", text: "рассрочка на 3 месяца", leads: [{ id: "l1", company_name: "Петр Гуру кофе" }] },
      ],
    },
  ],
};

describe("DigestCard", () => {
  beforeEach(() => {
    query.current = {
      data: { digest, stale: false, new_leads_from: "2026-11-23T00:00:00Z", new_leads: newLeads },
      isLoading: false,
      isError: false,
    };
  });

  it("shows the period, the lines with links to leads, and no warning when fresh", () => {
    render(<DigestCard />);
    expect(screen.getByText(/57 комментариев по 34 лидам/)).toBeInTheDocument();
    expect(screen.getByText("Продвинулись")).toBeInTheDocument();
    const row = screen.getByRole("link", { name: /Гуру кофе \(СПб\).*рассрочка на 3 месяца/ });
    expect(row).toHaveAttribute("href", "/leads/l1");
    expect(screen.queryByText(/не обновлялась/)).not.toBeInTheDocument();
  });

  it("dates each line and marks only the ones commented since the previous digest", () => {
    const leads = [{ id: "l1", company_name: "А" }];
    const items = [
      { client: "Свежий", text: "ждёт счёт", leads, last_comment_at: "2026-11-27T10:00:00Z", is_new: true },
      { client: "Старый", text: "думает", leads, last_comment_at: "2026-11-24T10:00:00Z", is_new: false },
    ];
    query.current.data = {
      digest: { ...digest, sections: [{ key: "progress", title: "Продвинулись", items }] },
      stale: false,
      new_leads_from: "2026-11-23T00:00:00Z",
      new_leads: [],
    };
    render(<DigestCard />);
    expect(screen.getByRole("link", { name: /Свежий.*27\.11 · ждёт счёт.*новое/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Старый.*24\.11 · думает/ })).toBeInTheDocument();
    expect(screen.getAllByText("новое")).toHaveLength(1);
  });

  it("lists new leads, eight first, and expands to all", () => {
    render(<DigestCard />);
    expect(screen.getByText("Новые лиды · 10")).toBeInTheDocument();
    expect(screen.getByText("27.11 · Казань · Сайт · Дмитрий")).toBeInTheDocument();
    expect(screen.queryByText("Новый 9")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Все новые лиды (10)" }));
    expect(screen.getByText("Новый 10")).toBeInTheDocument();
  });

  it("warns when the nightly run did not come through", () => {
    query.current = {
      data: { digest, stale: true, new_leads_from: "2026-11-23T00:00:00Z", new_leads: [] },
      isLoading: false,
      isError: false,
    };
    render(<DigestCard />);
    expect(screen.getByText(/ночной разбор не прошёл/)).toBeInTheDocument();
    expect(screen.getByText("За 5 дней новых лидов не было.")).toBeInTheDocument();
  });

  it("explains an empty start", () => {
    query.current = {
      data: { digest: null, stale: true, new_leads_from: "2026-11-23T00:00:00Z", new_leads: [] },
      isLoading: false,
      isError: false,
    };
    render(<DigestCard />);
    expect(screen.getByText(/Сводки ещё нет/)).toBeInTheDocument();
  });

  it("splits the client off the text in older digests", () => {
    const leads = [{ id: "l1", company_name: "Петр Гуру кофе" }];
    expect(splitClient({ client: null, text: "Гуру кофе (СПб): ждём реквизиты", leads })).toEqual({
      client: "Гуру кофе (СПб)",
      text: "ждём реквизиты",
    });
    expect(splitClient({ client: null, text: "без двоеточия", leads })).toEqual({
      client: "Петр Гуру кофе",
      text: "без двоеточия",
    });
  });

  it("formats the period within one month and across two", () => {
    expect(periodLabel("2026-11-23T12:00:00Z", "2026-11-28T12:00:00Z")).toBe("23–28 ноября");
    expect(periodLabel("2026-11-29T12:00:00Z", "2026-12-03T12:00:00Z")).toBe("29 ноября – 3 декабря");
  });
});
