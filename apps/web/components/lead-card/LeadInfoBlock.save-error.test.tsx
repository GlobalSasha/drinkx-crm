/**
 * BUG-50: ошибка сохранения поля в «Информации» улетала необработанной —
 * поле закрывалось как будто всё сохранилось, а значение пропадало молча.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-client";
import type { LeadOut } from "@/lib/types";
import { LeadInfoBlock } from "./LeadInfoBlock";

const h = vi.hoisted(() => ({ updateLead: vi.fn() }));

vi.mock("@/lib/hooks/use-lead-v2", () => ({
  useUpdateDealFields: () => ({ mutateAsync: vi.fn(), isPending: false }),
}));
vi.mock("@/lib/hooks/use-lead", () => ({
  useUpdateLead: () => ({ mutateAsync: h.updateLead, isPending: false }),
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

const lead = { id: "lead-1", city: "Казань", ai_data: null } as unknown as LeadOut;

describe("LeadInfoBlock — поле не сохранилось", () => {
  beforeEach(() => {
    h.updateLead.mockReset();
  });
  afterEach(cleanup);

  it("строка: ошибка видна, введённое остаётся в поле", async () => {
    h.updateLead.mockRejectedValue(new ApiError(422, { detail: "Слишком длинное название" }));
    render(<LeadInfoBlock lead={lead} />);
    fireEvent.click(screen.getByText("Казань"));
    const input = screen.getByLabelText("Город");
    fireEvent.change(input, { target: { value: "Москва" } });
    await act(async () => {
      fireEvent.blur(input);
    });
    expect(h.updateLead).toHaveBeenCalledWith({ city: "Москва" });
    expect(screen.getByRole("alert").textContent).toBe("Слишком длинное название");
    expect(screen.getByDisplayValue("Москва")).toBeTruthy();
  });

  it("пустое поле под «Ещё»: свернули во время ошибки — поле и текст остались", async () => {
    h.updateLead.mockRejectedValue(new Error("сеть"));
    render(<LeadInfoBlock lead={lead} />);
    fireEvent.click(screen.getAllByRole("button", { name: /^Ещё \d+ пол/ })[1]!);
    fireEvent.click(screen.getByText("ИНН"));
    const input = screen.getByLabelText("ИНН");
    fireEvent.change(input, { target: { value: "123" } });
    await act(async () => {
      fireEvent.blur(input);
      fireEvent.click(screen.getByRole("button", { name: "Свернуть пустые" }));
    });
    expect(screen.queryByText("Адрес")).toBeNull();
    expect(screen.getByDisplayValue("123")).toBeTruthy();
    expect(screen.getByRole("alert")).toBeTruthy();
  });

  it("описание: ошибка видна, текст не теряется", async () => {
    h.updateLead.mockRejectedValue(new Error("сеть"));
    render(<LeadInfoBlock lead={lead} />);
    fireEvent.click(screen.getAllByRole("button", { name: /^Ещё \d+ пол/ })[1]!);
    fireEvent.click(screen.getByText("Описание"));
    const area = screen.getByPlaceholderText(/Кто этот клиент/);
    fireEvent.change(area, { target: { value: "Сеть кофеен" } });
    await act(async () => {
      fireEvent.blur(area);
    });
    expect(screen.getByRole("alert").textContent).toContain("Не удалось сохранить");
    expect(screen.getByDisplayValue("Сеть кофеен")).toBeTruthy();
  });
});
