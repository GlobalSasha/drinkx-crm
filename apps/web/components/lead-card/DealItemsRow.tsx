"use client";

import { useState } from "react";
import { Package, Pencil } from "lucide-react";
import type { DealBrand, DealItem, LeadOut } from "@/lib/types";
import { C } from "@/lib/design-system";
import { cleanDealItems, DealItemsEditor } from "./DealItemsEditor";

/** Позиции лида; у старых данных без списка — одна позиция из пары полей. */
export function dealItemsOf(lead: Pick<LeadOut, "deal_items" | "deal_equipment" | "deal_quantity">): DealItem[] {
  if (lead.deal_items && lead.deal_items.length > 0) return lead.deal_items;
  if (lead.deal_equipment || lead.deal_quantity) {
    return [{ equipment: lead.deal_equipment ?? null, quantity: lead.deal_quantity ?? null }];
  }
  return [];
}

const rub = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

/** «S400 × 2 · 1 000 000 ₽»; без названия — «Не указано × 2», без количества
 *  — просто название, без суммы — без хвоста с рублями. */
export function dealItemLabel(it: DealItem): string {
  const name = it.equipment || "Не указано";
  const base = it.quantity ? `${name} × ${it.quantity}` : name;
  return it.amount ? `${base} · ${rub.format(it.amount)} ₽` : base;
}

/** Есть ли у позиций суммы — тогда сумма сделки считается из них. */
export function itemsHaveAmounts(items: DealItem[]): boolean {
  return items.some((it) => !!it.amount);
}

/** Бренд по оборудованию: в названии есть AeroMilk — AeroMilk, иначе
 *  DrinkX; разные позиции — «оба». Без названий — null. */
export function brandOfItems(items: DealItem[]): DealBrand | "both" | null {
  const brands = new Set(
    items
      .filter((it) => it.equipment)
      .map((it) => (/aeromilk/i.test(it.equipment!) ? "AeroMilk" : "DrinkX") as DealBrand),
  );
  if (brands.size === 0) return null;
  return brands.size > 1 ? "both" : [...brands][0]!;
}

interface Props {
  lead: LeadOut;
  readOnly?: boolean;
  /** Подсказки для поля «оборудование» — станции из каталога КП. */
  suggestions?: string[];
  onSave: (items: DealItem[]) => Promise<unknown>;
}

/**
 * «Оборудование» с количеством у каждой позиции: в одну поставку можно
 * включить несколько продуктов, например S400 × 2 и S100 × 1.
 * Сохраняется весь список разом кнопкой «Сохранить».
 */
export function DealItemsRow({ lead, readOnly, suggestions = [], onSave }: Props) {
  const items = dealItemsOf(lead);
  const initial = items.length > 0 ? items : [{ equipment: null, quantity: 1 }];
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<DealItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const editable = !readOnly;

  function startEdit() {
    if (!editable || editing) return;
    setDraft(cleanDealItems(initial));
    setError(null);
    setEditing(true);
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await onSave(draft);
      setEditing(false);
    } catch {
      setError("Не удалось сохранить позиции");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      onClick={editing ? undefined : startEdit}
      className={`grid grid-cols-1 sm:grid-cols-[9rem_minmax(0,1fr)] gap-1 sm:gap-3 items-start px-1 py-2 group ${
        editable && !editing ? "cursor-text hover:bg-brand-bg transition-colors" : ""
      }`}
    >
      <div className="flex items-center gap-2 min-w-0 pt-px">
        <span className="shrink-0">
          <Package size={15} className={C.color.muted} />
        </span>
        <span className={`type-caption ${C.color.muted}`}>Оборудование</span>
      </div>

      {editing ? (
        // Правка — на всю ширину блока: в колонке значения (~126px даже на
        // широком экране) поле аппарата сжималось в ноль рядом с суммой.
        <div
          className="flex flex-col gap-2 min-w-0 sm:col-span-2"
          onKeyDown={(e) => {
            if (!(e.target instanceof HTMLInputElement)) return;
            if (e.key === "Escape") setEditing(false);
            if (e.key === "Enter") void save();
          }}
        >
          <DealItemsEditor
            items={initial}
            suggestions={suggestions}
            onChange={setDraft}
            disabled={busy}
            actions={
              <>
                <button
                  type="button"
                  onClick={() => setEditing(false)}
                  disabled={busy}
                  className={`type-caption ${C.color.muted} px-2 py-1 rounded-lg hover:bg-brand-bg`}
                >
                  Отмена
                </button>
                <button
                  type="button"
                  onClick={() => void save()}
                  disabled={busy}
                  className="type-caption text-white bg-brand-accent px-3 py-1 rounded-lg disabled:opacity-50"
                >
                  {busy ? "Сохраняю…" : "Сохранить"}
                </button>
              </>
            }
          />
          {error && <span className="type-hint text-rose">{error}</span>}
        </div>
      ) : (
        <div className="flex items-start gap-2 min-w-0">
          <div className="min-w-0 flex-1">
            {items.length === 0 ? (
              <span className={`block type-body ${C.color.muted}`}>Не указано</span>
            ) : (
              items.map((it, i) => (
                <span
                  key={i}
                  className={`block type-body tabular-nums break-words [overflow-wrap:anywhere] ${C.color.text}`}
                >
                  {dealItemLabel(it)}
                </span>
              ))
            )}
            {items.length > 1 && (
              <span className={`block type-hint ${C.color.muted} mt-0.5`}>
                всего {items.reduce((n, it) => n + (it.quantity ?? 0), 0)} шт
                {itemsHaveAmounts(items) &&
                  ` · ${rub.format(items.reduce((n, it) => n + (it.amount ?? 0), 0))} ₽`}
              </span>
            )}
          </div>
          {editable && (
            <Pencil
              size={12}
              className="text-brand-muted opacity-0 coarse:opacity-100 group-hover:opacity-100 transition-opacity shrink-0"
            />
          )}
        </div>
      )}
    </div>
  );
}
