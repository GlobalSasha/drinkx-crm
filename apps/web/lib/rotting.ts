import type { LeadListItem } from "@/lib/types";

/** Значения `?filter=` на доске воронки. */
export type RottingFilter = "rotting" | "rotting_stage";

export function parseRottingFilter(value: string | null): RottingFilter | null {
  return value === "rotting" || value === "rotting_stage" ? value : null;
}

/** `rotting_stage` — как виджет «Устаревает» на /today: только срок этапа.
 *  `rotting` — как таблица /team: срок этапа или просроченный следующий шаг. */
export function matchesRotting(
  lead: Pick<LeadListItem, "is_rotting_stage" | "is_rotting_next_step">,
  filter: RottingFilter,
): boolean {
  return lead.is_rotting_stage || (filter === "rotting" && lead.is_rotting_next_step);
}
