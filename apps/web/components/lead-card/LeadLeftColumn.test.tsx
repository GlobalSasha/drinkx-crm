import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

// Шапка колонки — единственное, что здесь проверяется; остальные блоки ходят
// в API, поэтому заглушены.
vi.mock("./LeadInfoBlock", () => ({ LeadInfoBlock: () => null }));
vi.mock("./PrimaryContactCard", () => ({ PrimaryContactCard: () => null }));
vi.mock("@/components/drive/DocumentsCard", () => ({ DocumentsCard: () => null }));
vi.mock("./SourceSection", () => ({ SourceSection: () => null }));
vi.mock("./CustomFieldsPanel", () => ({ CustomFieldsPanel: () => null }));

import { LeadLeftColumn } from "./LeadLeftColumn";
import type { LeadOut } from "@/lib/types";

const lead = (over: Partial<LeadOut>) =>
  ({ id: "lead-1", priority: null, deal_amount: 30000, commercial_model: null, ...over }) as LeadOut;

const text = (el: HTMLElement) => (el.textContent ?? "").replace(/\s/g, " ");

describe("LeadLeftColumn — сумма в шапке", () => {
  it("аренда: «Аренда в месяц» и сумма с «/мес»", () => {
    render(<LeadLeftColumn lead={lead({ commercial_model: "rental" })} />);
    expect(screen.getByText("Аренда в месяц")).toBeInTheDocument();
    expect(screen.queryByText("Сумма сделки")).not.toBeInTheDocument();
    expect(text(screen.getByText(/\/мес$/))).toBe("30 000 ₽/мес");
  });

  it("аренда без суммы: «Не указана», без «/мес»", () => {
    render(<LeadLeftColumn lead={lead({ commercial_model: "rental", deal_amount: null })} />);
    expect(screen.getByText("Аренда в месяц")).toBeInTheDocument();
    expect(screen.getByText("Не указана")).toBeInTheDocument();
  });

  it.each(["sale", null] as const)("продажа и сделка без модели (%s): «Сумма сделки»", (model) => {
    render(<LeadLeftColumn lead={lead({ commercial_model: model })} />);
    const label = screen.getByText("Сумма сделки");
    expect(text(label.nextElementSibling as HTMLElement)).toBe("30 000 ₽");
    expect(screen.queryByText("Аренда в месяц")).not.toBeInTheDocument();
  });
});
