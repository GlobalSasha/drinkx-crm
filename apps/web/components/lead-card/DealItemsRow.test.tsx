import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { LeadOut } from "@/lib/types";
import { brandOfItems, DealItemsRow, dealItemsOf } from "./DealItemsRow";

function lead(overrides: Partial<LeadOut>): LeadOut {
  return {
    id: "lead-1",
    deal_items: [],
    deal_equipment: null,
    deal_quantity: null,
    ...overrides,
  } as LeadOut;
}

describe("DealItemsRow — позиции поставки", () => {
  it("показывает каждую позицию со своим количеством и итог", () => {
    render(
      <DealItemsRow
        lead={lead({
          deal_items: [
            { equipment: "S400", quantity: 2 },
            { equipment: "S100", quantity: 1 },
          ],
        })}
        onSave={vi.fn()}
      />,
    );
    expect(screen.getByText("S400 × 2")).toBeTruthy();
    expect(screen.getByText("S100 × 1")).toBeTruthy();
    expect(screen.getByText("всего 3 шт")).toBeTruthy();
  });

  it("старые данные без списка читаются одной позицией", () => {
    expect(dealItemsOf(lead({ deal_items: undefined, deal_equipment: "S400", deal_quantity: 2 }))).toEqual([
      { equipment: "S400", quantity: 2 },
    ]);
  });

  it("добавляет вторую позицию и сохраняет обе", async () => {
    const onSave = vi.fn().mockResolvedValue({});
    render(<DealItemsRow lead={lead({ deal_items: [{ equipment: "S400", quantity: 2 }] })} onSave={onSave} />);
    fireEvent.click(screen.getByText("Оборудование"));
    fireEvent.click(screen.getByText("Добавить позицию"));
    fireEvent.change(screen.getByLabelText("Оборудование, позиция 2"), { target: { value: "S100" } });
    fireEvent.change(screen.getByLabelText("Количество, позиция 2"), { target: { value: "1" } });
    fireEvent.click(screen.getByText("Сохранить"));
    await vi.waitFor(() =>
      expect(onSave).toHaveBeenCalledWith([
        { equipment: "S400", quantity: 2, amount: null },
        { equipment: "S100", quantity: 1, amount: null },
      ]),
    );
  });

  it("удалённая позиция не уходит на сервер", async () => {
    const onSave = vi.fn().mockResolvedValue({});
    render(
      <DealItemsRow
        lead={lead({ deal_items: [{ equipment: "S400", quantity: 2 }, { equipment: "S100", quantity: 1 }] })}
        onSave={onSave}
      />,
    );
    fireEvent.click(screen.getByText("Оборудование"));
    fireEvent.click(screen.getByLabelText("Удалить позицию 1"));
    fireEvent.click(screen.getByText("Сохранить"));
    await vi.waitFor(() => expect(onSave).toHaveBeenCalledWith([{ equipment: "S100", quantity: 1, amount: null }]));
  });

  it("у каждой позиции своя сумма; итог складывает и штуки, и рубли", async () => {
    const onSave = vi.fn().mockResolvedValue({});
    render(
      <DealItemsRow
        lead={lead({
          deal_items: [
            { equipment: "S400", quantity: 2, amount: 1000000 },
            { equipment: "AeroMilk", quantity: 3, amount: 450000 },
          ],
        })}
        onSave={onSave}
      />,
    );
    expect(screen.getByText(/^S400 × 2 · 1\s000\s000 ₽$/)).toBeTruthy();
    expect(screen.getByText(/^всего 5 шт · 1\s450\s000 ₽$/)).toBeTruthy();

    fireEvent.click(screen.getByText("Оборудование"));
    fireEvent.change(screen.getByLabelText("Сумма, позиция 2"), { target: { value: "500 000" } });
    fireEvent.click(screen.getByText("Сохранить"));
    await vi.waitFor(() =>
      expect(onSave).toHaveBeenCalledWith([
        { equipment: "S400", quantity: 2, amount: 1000000 },
        { equipment: "AeroMilk", quantity: 3, amount: 500000 },
      ]),
    );
  });

  it("бренд по оборудованию: AeroMilk, DrinkX или оба", () => {
    expect(brandOfItems([{ equipment: "AeroMilk", quantity: 1 }])).toBe("AeroMilk");
    expect(brandOfItems([{ equipment: "S400", quantity: 1 }])).toBe("DrinkX");
    expect(
      brandOfItems([
        { equipment: "S400", quantity: 1 },
        { equipment: "aeromilk pro", quantity: 2 },
      ]),
    ).toBe("both");
    expect(brandOfItems([{ equipment: null, quantity: 2 }])).toBeNull();
  });

  it("участник лида только видит позиции", () => {
    render(<DealItemsRow lead={lead({ deal_items: [{ equipment: "S400", quantity: 2 }] })} readOnly onSave={vi.fn()} />);
    fireEvent.click(screen.getByText("Оборудование"));
    expect(screen.queryByText("Добавить позицию")).toBeNull();
  });
});
