/**
 * План 030, BUG-13: кастомные поля «число» и «дата» не открывались.
 *
 * Эффект автофокуса звал `setSelectionRange` на любом поле ввода, а у
 * number и date этот вызов бросает InvalidStateError. Тот же эффект зависел
 * от текста поля и после каждой буквы уводил курсор в конец строки.
 */
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LeadAttributeOut } from "@/lib/types";
import { CustomFieldsPanel } from "./CustomFieldsPanel";

const mutate = vi.fn();
let attrs: LeadAttributeOut[] = [];

vi.mock("@/lib/hooks/use-lead-attributes", () => ({
  useLeadAttributes: () => ({ data: attrs, isLoading: false }),
  useUpsertLeadAttribute: () => ({ mutate, isPending: false }),
}));

function attr(kind: LeadAttributeOut["kind"], label: string, value: string | number | null) {
  return {
    definition_id: `def-${kind}`,
    key: kind,
    label,
    kind,
    options_json: null,
    is_required: false,
    position: 0,
    value,
  } as LeadAttributeOut;
}

function open(displayed: string) {
  fireEvent.click(screen.getByText(displayed));
}

beforeEach(() => {
  mutate.mockClear();
  attrs = [];
});

describe("CustomFieldsPanel — открытие поля на правку", () => {
  it("число открывается без ошибки и получает фокус", () => {
    attrs = [attr("number", "Точек", 12)];
    render(<CustomFieldsPanel leadId="lead-1" />);
    expect(() => open("12")).not.toThrow();
    const input = screen.getByRole("spinbutton") as HTMLInputElement;
    expect(input.value).toBe("12");
    expect(document.activeElement).toBe(input);
  });

  it("дата открывается без ошибки", () => {
    attrs = [attr("date", "Дата встречи", "2027-03-01")];
    const { container } = render(<CustomFieldsPanel leadId="lead-1" />);
    expect(() => fireEvent.click(screen.getByRole("button"))).not.toThrow();
    const input = container.querySelector('input[type="date"]') as HTMLInputElement;
    expect(input).not.toBeNull();
    expect(input.value).toBe("2027-03-01");
  });

  it("текст: курсор при открытии встаёт в конец", () => {
    attrs = [attr("text", "Комментарий", "привет")];
    render(<CustomFieldsPanel leadId="lead-1" />);
    open("привет");
    const input = screen.getByRole("textbox") as HTMLInputElement;
    expect(input.selectionStart).toBe(6);
  });

  it("текст: правка в середине строки не уводит курсор в конец", () => {
    attrs = [attr("text", "Комментарий", "привет")];
    render(<CustomFieldsPanel leadId="lead-1" />);
    open("привет");
    const input = screen.getByRole("textbox") as HTMLInputElement;
    const moved = vi.spyOn(input, "setSelectionRange");

    fireEvent.change(input, { target: { value: "прXивет" } });
    fireEvent.change(input, { target: { value: "прXYивет" } });

    expect(input.value).toBe("прXYивет");
    expect(moved).not.toHaveBeenCalled();
  });

  it("число сохраняется по Enter", () => {
    attrs = [attr("number", "Точек", 12)];
    render(<CustomFieldsPanel leadId="lead-1" />);
    open("12");
    const input = screen.getByRole("spinbutton");
    fireEvent.change(input, { target: { value: "15" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(mutate).toHaveBeenCalledTimes(1);
    expect(mutate.mock.calls[0][0]).toMatchObject({ definition_id: "def-number" });
  });
});

describe("CustomFieldsPanel — участник лида (BUG-46)", () => {
  it("видит значения, но открыть поле на правку не может", () => {
    attrs = [attr("text", "Комментарий", "привет")];
    render(<CustomFieldsPanel leadId="lead-1" readOnly />);
    expect(screen.getByText("привет")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    fireEvent.click(screen.getByText("привет"));
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(mutate).not.toHaveBeenCalled();
  });
});
