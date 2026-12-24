import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LeadOut } from "@/lib/types";
import { LeadInfoBlock } from "./LeadInfoBlock";

const mutateAsync = vi.fn().mockResolvedValue({});

vi.mock("@/lib/hooks/use-lead-v2", () => ({
  useUpdateDealFields: () => ({ mutateAsync, isPending: false }),
}));
vi.mock("@/lib/hooks/use-lead", () => ({
  useUpdateLead: () => ({ mutateAsync, isPending: false }),
}));
vi.mock("@/lib/hooks/use-products", () => ({ useProducts: () => ({ data: [] }) }));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => ({ data: undefined }) }));
vi.mock("@/lib/hooks/use-pipelines", () => ({ usePipelines: () => ({ data: [] }) }));
vi.mock("@/lib/hooks/use-users", () => ({ useUsers: () => ({ data: undefined }) }));
vi.mock("@/lib/hooks/use-lead-participants", () => ({
  useLeadParticipants: () => ({ data: [] }),
  useAddParticipant: () => ({ mutate: vi.fn(), isPending: false }),
  useRemoveParticipant: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("./EnrichmentControl", () => ({ EnrichmentControl: () => null }));
vi.mock("@/components/lead-card/PipelineMoveModal", () => ({ PipelineMoveModal: () => null }));

function lead(overrides: Partial<LeadOut>): LeadOut {
  return { id: "lead-1", ...overrides } as LeadOut;
}

const section = (name: string) => within(screen.getByRole("region", { name }));

describe("LeadInfoBlock — пустые поля", () => {
  beforeEach(() => mutateAsync.mockClear());

  it("главные поля видны пустыми, остальные — под «Ещё»", () => {
    render(<LeadInfoBlock lead={lead({ city: "Казань", country: "Россия", phone: "+7 900" })} />);
    const deal = section("Сделка");
    for (const label of ["Воронка", "Оборудование", "Ожидаемый месяц"]) {
      expect(deal.getByText(label)).toBeInTheDocument();
    }
    expect(deal.queryByText("Модель")).toBeNull();
    expect(deal.getByText("Ещё 3 поля")).toBeInTheDocument();

    const company = section("Компания");
    expect(company.getByText("Казань, Россия")).toBeInTheDocument();
    expect(company.queryByText("ИНН")).toBeNull();
    fireEvent.click(company.getByText("Ещё 6 полей"));
    expect(company.getByText("ИНН")).toBeInTheDocument();
    fireEvent.click(company.getByText("Свернуть пустые"));
    expect(company.queryByText("ИНН")).toBeNull();
    expect(company.getByText("+7 900")).toBeInTheDocument();
  });

  it("одно пустое поле показано сразу, без кнопки", () => {
    render(<LeadInfoBlock lead={lead({ commercial_model: "sale", deal_type: "enterprise" as LeadOut["deal_type"] })} />);
    const deal = section("Сделка");
    expect(deal.getByText("Бренд")).toBeInTheDocument();
    expect(deal.queryByText(/^Ещё/)).toBeNull();
  });

  it("участник не видит предложений вписать", () => {
    render(<LeadInfoBlock lead={lead({})} readOnly />);
    expect(screen.queryByText(/Указать/)).toBeNull();
    expect(screen.queryByRole("button", { name: /приоритет/i })).toBeNull();
  });
});

describe("LeadInfoBlock — приоритет, город, описание", () => {
  beforeEach(() => mutateAsync.mockClear());

  it("приоритет меняется щелчком по бейджу", async () => {
    render(<LeadInfoBlock lead={lead({ priority: "A" })} />);
    fireEvent.click(screen.getByText("Приоритет A"));
    const select = screen.getByLabelText("Приоритет");
    fireEvent.change(select, { target: { value: "B" } });
    fireEvent.blur(select);
    await vi.waitFor(() => expect(mutateAsync).toHaveBeenCalledWith({ priority: "B" }));
  });

  it("город и страна сохраняются вместе, переход между ними не сохраняет", async () => {
    render(<LeadInfoBlock lead={lead({ city: "Казань" })} />);
    fireEvent.click(screen.getByText("Казань"));
    const city = screen.getByLabelText("Город");
    const country = screen.getByLabelText("Страна");
    fireEvent.change(city, { target: { value: "Минск" } });
    fireEvent.blur(city, { relatedTarget: country });
    expect(mutateAsync).not.toHaveBeenCalled();
    fireEvent.change(country, { target: { value: "Беларусь" } });
    fireEvent.blur(country);
    await vi.waitFor(() =>
      expect(mutateAsync).toHaveBeenCalledWith({ city: "Минск", country: "Беларусь" }),
    );
  });

  it("длинное описание раскрывается кнопкой, короткое — без неё", () => {
    const view = render(<LeadInfoBlock lead={lead({ ai_data: { company_profile: "Сеть кофеен. ".repeat(20) } })} />);
    fireEvent.click(screen.getByText("Показать полностью"));
    expect(screen.getByText("Свернуть описание")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).toBeNull();
    view.rerender(<LeadInfoBlock lead={lead({ ai_data: { company_profile: "Сеть кофеен" } })} />);
    expect(screen.queryByText("Показать полностью")).toBeNull();
  });
});
