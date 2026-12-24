/**
 * План 030, BUG-12: щелчок по сумме сделки и уход с поля стирали сумму.
 *
 * В поле ввода попадала отформатированная строка «2 400 000 ₽»; number-поле
 * показывало её пустой, а при уходе `Number("2 400 000 ₽")` давал NaN,
 * который JSON превращал в null — и в базу уходило `deal_amount: null`.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LeadOut } from "@/lib/types";
import { LeadInfoBlock, dealAmountRaw } from "./LeadInfoBlock";

const mutateAsync = vi.fn().mockResolvedValue({});

vi.mock("@/lib/hooks/use-lead-v2", () => ({
  useUpdateDealFields: () => ({ mutateAsync, isPending: false }),
}));
vi.mock("@/lib/hooks/use-lead", () => ({
  useUpdateLead: () => ({ mutateAsync: vi.fn(), isPending: false }),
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
  return { id: "lead-1", deal_amount: 2400000, commercial_model: null, ...overrides } as LeadOut;
}

function openAmount() {
  fireEvent.click(screen.getByText(/₽|Указать сумму/));
  return screen.getByRole("textbox") as HTMLInputElement;
}

describe("LeadInfoBlock — сумма сделки", () => {
  beforeEach(() => mutateAsync.mockClear());

  it("поле открывается с числом, а не с отформатированной строкой", () => {
    render(<LeadInfoBlock lead={lead({})} />);
    expect(openAmount().value).toBe("2400000");
  });

  it("сумма, пришедшая строкой с копейками, тоже открывается числом", () => {
    render(<LeadInfoBlock lead={lead({ deal_amount: "2400000.00" })} />);
    expect(openAmount().value).toBe("2400000");
  });

  it("щёлкнул и ушёл, ничего не меняя — запроса нет", async () => {
    render(<LeadInfoBlock lead={lead({})} />);
    fireEvent.blur(openAmount());
    await Promise.resolve();
    expect(mutateAsync).not.toHaveBeenCalled();
    // поле закрылось, сумма на месте
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.getByText(/2\s400\s000/)).toBeTruthy();
  });

  it("Enter без правки — запроса тоже нет", async () => {
    render(<LeadInfoBlock lead={lead({})} />);
    fireEvent.keyDown(openAmount(), { key: "Enter" });
    await Promise.resolve();
    expect(mutateAsync).not.toHaveBeenCalled();
  });

  it("новая сумма уходит числом", async () => {
    render(<LeadInfoBlock lead={lead({})} />);
    const input = openAmount();
    fireEvent.change(input, { target: { value: "3100000" } });
    fireEvent.blur(input);
    await vi.waitFor(() =>
      expect(mutateAsync).toHaveBeenCalledWith({ deal_amount: 3100000 }),
    );
  });

  it("сумма с пробелами уходит числом, а не стирается", async () => {
    render(<LeadInfoBlock lead={lead({})} />);
    const input = openAmount();
    fireEvent.change(input, { target: { value: "3 100 000" } });
    fireEvent.blur(input);
    await vi.waitFor(() => expect(mutateAsync).toHaveBeenCalledWith({ deal_amount: 3100000 }));
  });

  it.each(["-5", "три млн"])("«%s» — не сохраняем и говорим почему", async (value) => {
    render(<LeadInfoBlock lead={lead({})} />);
    const input = openAmount();
    fireEvent.change(input, { target: { value } });
    fireEvent.blur(input);
    expect(await screen.findByRole("alert")).toHaveTextContent("Введите сумму числом");
    expect(mutateAsync).not.toHaveBeenCalled();
    expect(input.value).toBe(value);
  });

  it("очищенное поле отправляет null — это осознанное удаление суммы", async () => {
    render(<LeadInfoBlock lead={lead({})} />);
    const input = openAmount();
    fireEvent.change(input, { target: { value: "" } });
    fireEvent.blur(input);
    await vi.waitFor(() =>
      expect(mutateAsync).toHaveBeenCalledWith({ deal_amount: null }),
    );
  });

  it("пустая сумма: щёлкнул и ушёл — запроса нет", async () => {
    render(<LeadInfoBlock lead={lead({ deal_amount: null })} />);
    fireEvent.blur(openAmount());
    await Promise.resolve();
    expect(mutateAsync).not.toHaveBeenCalled();
  });
});

describe("LeadInfoBlock — подпись суммы", () => {
  const text = (el: HTMLElement) => (el.textContent ?? "").replace(/\s/g, " ");

  it("аренда: «Аренда в месяц» и сумма с «/мес»", () => {
    render(<LeadInfoBlock lead={lead({ commercial_model: "rental", deal_amount: 30000 })} />);
    expect(screen.getByText("Аренда в месяц")).toBeInTheDocument();
    expect(screen.queryByText("Сумма сделки")).not.toBeInTheDocument();
    expect(text(screen.getByText(/\/мес$/))).toBe("30 000 ₽/мес");
  });

  it("аренда без суммы: «Указать сумму», без «/мес»", () => {
    render(<LeadInfoBlock lead={lead({ commercial_model: "rental", deal_amount: null })} />);
    expect(screen.getByText("Указать сумму")).toBeInTheDocument();
    expect(screen.queryByText(/\/мес/)).not.toBeInTheDocument();
  });

  it.each(["sale", null] as const)("продажа и сделка без модели (%s): «Сумма сделки»", (model) => {
    render(<LeadInfoBlock lead={lead({ commercial_model: model, deal_amount: 30000 })} />);
    expect(screen.getByText("Сумма сделки")).toBeInTheDocument();
    expect(text(screen.getByText(/₽/))).toBe("30 000 ₽");
  });

  it("сумма из позиций оборудования руками не правится", () => {
    render(<LeadInfoBlock lead={lead({ deal_items: [{ equipment: null, quantity: 1, amount: 2400000 }] })} />);
    expect(screen.getByText("Складывается из позиций оборудования")).toBeInTheDocument();
    expect(screen.queryByTitle("Изменить сумму")).toBeNull();
  });
});

describe("dealAmountRaw", () => {
  it.each([
    [2400000, "2400000"],
    ["2400000.00", "2400000"],
    ["1629000.50", "1629000.5"],
    [0, "0"],
    [null, ""],
    [undefined, ""],
    ["", ""],
    ["мусор", ""],
  ])("%s → %s", (input, expected) => {
    expect(dealAmountRaw(input as never)).toBe(expected);
  });
});
