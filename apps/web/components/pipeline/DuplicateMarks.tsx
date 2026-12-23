"use client";
import { createContext, useContext } from "react";
import { Copy } from "lucide-react";
import { MARK_LABEL, type DuplicateMark } from "@/lib/duplicate-marks";

/**
 * Метки дублей для карточек воронки. Доска и список берут метку своего
 * лида отсюда, а не через пропсы: карточки обёрнуты в memo, и прокидывать
 * карту через колонку значило бы перерисовывать каждую колонку.
 */
const DuplicateMarksContext = createContext<ReadonlyMap<string, DuplicateMark>>(new Map());

export const DuplicateMarksProvider = DuplicateMarksContext.Provider;

export function useDuplicateMark(leadId: string): DuplicateMark | undefined {
  return useContext(DuplicateMarksContext).get(leadId);
}

/** Маленькая метка «дубль» / «копия в базе» / «похож» на карточке. */
export function DuplicateChip({
  mark,
  fit = "full",
}: {
  mark: DuplicateMark;
  /** Рядом метка проекта: подпись сжимается первой или остаётся один значок. */
  fit?: "full" | "shrink" | "icon";
}) {
  const strong = mark.kind !== "name";
  const title =
    (mark.kind === "pool" ? "В общей базе есть копия: " : "Похоже на тот же клиент: ") +
    mark.partners.join(", ");
  return (
    <span
      title={title}
      style={{ flexShrink: fit === "shrink" ? 99999 : 0 }}
      className={`relative h-4 min-w-0 inline-flex items-center gap-1 rounded px-1.5 text-xs font-semibold leading-4 ${
        strong
          ? "bg-brand-soft text-brand-accent-text"
          : "border border-brand-accent/30 text-brand-accent-text"
      }`}
    >
      <Copy size={10} className="shrink-0" aria-hidden />
      <span className={fit === "icon" ? "sr-only" : "truncate"}>
        {MARK_LABEL[mark.kind]}
        {mark.partners.length > 1 && mark.kind !== "pool" ? ` ×${mark.partners.length + 1}` : ""}
      </span>
    </span>
  );
}
