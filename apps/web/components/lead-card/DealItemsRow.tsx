"use client";

import { useState } from "react";
import { Package, Pencil, Plus, X } from "lucide-react";
import type { DealBrand, DealItem, LeadOut } from "@/lib/types";
import { C } from "@/lib/design-system";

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

interface DraftRow {
  equipment: string;
  quantity: string;
  amount: string;
}

interface Props {
  lead: LeadOut;
  readOnly?: boolean;
  /** Подсказки для поля «оборудование» — станции из каталога КП. */
  suggestions?: string[];
  onSave: (items: DealItem[]) => Promise<unknown>;
}

const inputCls =
  "min-w-0 type-body bg-brand-bg border border-brand-accent/40 rounded-lg px-2 py-1 focus:outline-none focus:border-brand-accent";

/**
 * «Оборудование» с количеством у каждой позиции: в одну поставку можно
 * включить несколько продуктов, например S400 × 2 и S100 × 1.
 * Сохраняется весь список разом кнопкой «Сохранить».
 */
export function DealItemsRow({ lead, readOnly, suggestions = [], onSave }: Props) {
  const items = dealItemsOf(lead);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<DraftRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const editable = !readOnly;

  function startEdit() {
    if (!editable || editing) return;
    setDraft(
      items.length > 0
        ? items.map((it) => ({
            equipment: it.equipment ?? "",
            quantity: it.quantity?.toString() ?? "",
            amount: it.amount ? String(it.amount) : "",
          }))
        : [{ equipment: "", quantity: "1", amount: "" }],
    );
    setError(null);
    setEditing(true);
  }

  function update(i: number, patch: Partial<DraftRow>) {
    setDraft((rows) => rows.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  }

  async function save() {
    const out: DealItem[] = draft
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
    setBusy(true);
    setError(null);
    try {
      await onSave(out);
      setEditing(false);
    } catch {
      setError("Не удалось сохранить позиции");
    } finally {
      setBusy(false);
    }
  }

  const listId = `deal-equipment-${lead.id}`;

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
        <div className="flex flex-col gap-2 min-w-0 sm:col-span-2">
          <datalist id={listId}>
            {suggestions.map((s) => (
              <option key={s} value={s} />
            ))}
          </datalist>
          {draft.map((row, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2 min-w-0">
              <input
                aria-label={`Оборудование, позиция ${i + 1}`}
                autoFocus={i === draft.length - 1}
                list={listId}
                maxLength={50}
                placeholder="S400"
                value={row.equipment}
                onChange={(e) => update(i, { equipment: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key === "Escape") setEditing(false);
                  if (e.key === "Enter") void save();
                }}
                disabled={busy}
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
                onKeyDown={(e) => {
                  if (e.key === "Escape") setEditing(false);
                  if (e.key === "Enter") void save();
                }}
                disabled={busy}
                className={`${inputCls} w-16 shrink-0 tabular-nums`}
              />
              <input
                aria-label={`Сумма, позиция ${i + 1}`}
                inputMode="decimal"
                placeholder="Сумма, ₽"
                value={row.amount}
                onChange={(e) => update(i, { amount: e.target.value })}
                onKeyDown={(e) => {
                  if (e.key === "Escape") setEditing(false);
                  if (e.key === "Enter") void save();
                }}
                disabled={busy}
                className={`${inputCls} order-last basis-full tabular-nums`}
              />
              <button
                type="button"
                aria-label={`Удалить позицию ${i + 1}`}
                onClick={() => setDraft((rows) => rows.filter((_, j) => j !== i))}
                disabled={busy}
                className="shrink-0 inline-flex items-center justify-center w-8 h-8 rounded-lg text-brand-muted hover:text-brand-primary hover:bg-brand-bg transition-colors"
              >
                <X size={14} />
              </button>
            </div>
          ))}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setDraft((rows) => [...rows, { equipment: "", quantity: "1", amount: "" }])}
              disabled={busy || draft.length >= 20}
              className="inline-flex items-center gap-1 type-caption text-brand-accent hover:underline disabled:opacity-50"
            >
              <Plus size={14} /> Добавить позицию
            </button>
            <span className="flex-1" />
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
          </div>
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
