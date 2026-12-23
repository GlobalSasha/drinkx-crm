"use client";

import { useId, useState, type ReactNode } from "react";
import { Plus, X } from "lucide-react";
import type { DealItem, ProductOut } from "@/lib/types";
import { C } from "@/lib/design-system";

interface DraftRow {
  equipment: string;
  quantity: string;
  amount: string;
}

const NEW_ROW: DraftRow = { equipment: "", quantity: "1", amount: "" };

const toRows = (items: DealItem[]): DraftRow[] =>
  items.map((it) => ({
    equipment: it.equipment ?? "",
    quantity: it.quantity?.toString() ?? "",
    amount: it.amount ? String(it.amount) : "",
  }));

function toItems(rows: DraftRow[]): DealItem[] {
  return rows
    .map((r) => {
      // «1 000 000» и «1000,50» — тоже числа; мусор и ноль — без суммы.
      const amount = Number(r.amount.replace(/\s+/g, "").replace(",", "."));
      return {
        equipment: r.equipment.trim() || null,
        quantity: r.quantity.trim() === "" ? null : Math.max(0, Math.floor(Number(r.quantity))) || null,
        amount: Number.isFinite(amount) && amount > 0 ? amount : null,
      };
    })
    .filter((r) => r.equipment || r.quantity || r.amount);
}

/** Что отдал бы редактор, если ничего не менять. */
export const cleanDealItems = (items: DealItem[]) => toItems(toRows(items));

/** Подсказки названий: станции из каталога КП и AeroMilk, без повторов. */
export function equipmentNames(products: ProductOut[] | undefined): string[] {
  return Array.from(
    new Set([
      ...(products ?? [])
        .filter((p) => p.category === "station" || /aeromilk/i.test(p.name))
        .map((p) => p.name),
      "AeroMilk",
    ]),
  );
}

const inputCls =
  "min-w-0 type-body bg-brand-bg border border-brand-accent/40 rounded-lg px-2 py-1 focus:outline-none focus:border-brand-accent";

interface Props {
  /** Начальные позиции. Дальше черновик живёт внутри: недописанное
   *  «1 000,» — ещё не число. */
  items: DealItem[];
  suggestions: string[];
  /** Позиции без пустых строк — после каждой правки. */
  onChange: (items: DealItem[]) => void;
  disabled?: boolean;
  /** Кнопки справа от «Добавить позицию». */
  actions?: ReactNode;
}

/** Редактор позиций сделки: оборудование × количество и сумма. */
export function DealItemsEditor({ items, suggestions, onChange, disabled, actions }: Props) {
  const listId = useId();
  const [rows, setRows] = useState<DraftRow[]>(() => toRows(items));

  function change(next: DraftRow[]) {
    setRows(next);
    onChange(toItems(next));
  }
  const update = (i: number, patch: Partial<DraftRow>) =>
    change(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  return (
    <>
      <datalist id={listId}>
        {suggestions.map((s) => (
          <option key={s} value={s} />
        ))}
      </datalist>
      {rows.map((row, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 min-w-0">
          <input
            aria-label={`Оборудование, позиция ${i + 1}`}
            autoFocus={i === rows.length - 1}
            list={listId}
            maxLength={50}
            placeholder="S400"
            value={row.equipment}
            onChange={(e) => update(i, { equipment: e.target.value })}
            disabled={disabled}
            className={`${inputCls} flex-1 w-0`}
          />
          <span className={`type-caption ${C.color.muted} shrink-0`}>×</span>
          <input
            aria-label={`Количество, позиция ${i + 1}`}
            type="number"
            inputMode="numeric"
            min={1}
            step={1}
            placeholder="1"
            value={row.quantity}
            onChange={(e) => update(i, { quantity: e.target.value })}
            disabled={disabled}
            className={`${inputCls} w-16 shrink-0 tabular-nums`}
          />
          <input
            aria-label={`Сумма, позиция ${i + 1}`}
            inputMode="decimal"
            placeholder="Сумма, ₽"
            value={row.amount}
            onChange={(e) => update(i, { amount: e.target.value })}
            disabled={disabled}
            className={`${inputCls} order-last basis-full tabular-nums`}
          />
          <button
            type="button"
            aria-label={`Удалить позицию ${i + 1}`}
            onClick={() => change(rows.filter((_, j) => j !== i))}
            disabled={disabled}
            className="shrink-0 inline-flex items-center justify-center w-8 h-8 rounded-lg text-brand-muted hover:text-brand-primary hover:bg-brand-bg transition-colors"
          >
            <X size={14} />
          </button>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => change([...rows, NEW_ROW])}
          disabled={disabled || rows.length >= 20}
          className="inline-flex items-center gap-1 type-caption text-brand-accent hover:underline disabled:opacity-50"
        >
          <Plus size={14} /> Добавить позицию
        </button>
        <span className="flex-1" />
        {actions}
      </div>
    </>
  );
}
