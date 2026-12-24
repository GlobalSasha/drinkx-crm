import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LeadOut } from "@/lib/types";
import { ContactsTab } from "./ContactsTab";
import { QuoteTab } from "./QuoteTab";

// Участник лида (решение 30.11.2026, вариант 1): контакты и КП только смотрит,
// кнопок «Добавить», «⋯», «Новый КП» у него нет.

vi.mock("@/lib/hooks/use-contacts", () => ({
  useContacts: () => ({
    data: [{ id: "c1", name: "Вероника", verified_status: "verified", phone: "+79990000000" }],
    isLoading: false,
  }),
  useVerifyContact: () => ({ mutate: vi.fn() }),
}));
vi.mock("@/lib/hooks/use-lead", () => ({
  useSetPrimaryContact: () => ({ mutate: vi.fn() }),
}));
vi.mock("./ContactEditModal", () => ({ ContactEditModal: () => null }));
vi.mock("@/lib/hooks/use-quotes", () => ({
  useLeadQuotes: () => ({ data: [], isLoading: false }),
  useCreateQuote: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock("./QuoteBuilder", () => ({ QuoteBuilder: () => null }));

const lead = { id: "l1", primary_contact_id: null } as unknown as LeadOut;

describe("Вкладки «Контакты» и «КП» у участника лида", () => {
  afterEach(cleanup);

  it("ответственный видит кнопки", () => {
    render(<ContactsTab lead={lead} />);
    expect(screen.getByText("Добавить")).toBeTruthy();
    expect(screen.getByLabelText("Действия: Вероника")).toBeTruthy();
    cleanup();
    render(<QuoteTab lead={lead} />);
    expect(screen.getByText("Новый КП")).toBeTruthy();
  });

  it("участник видит контакты, но без кнопок", () => {
    render(<ContactsTab lead={lead} readOnly />);
    expect(screen.getByText("Вероника")).toBeTruthy();
    expect(screen.queryByText("Добавить")).toBeNull();
    expect(screen.queryByLabelText("Действия: Вероника")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    render(<QuoteTab lead={lead} readOnly />);
    expect(screen.queryByText("Новый КП")).toBeNull();
  });
});
