import type { DuplicatePair } from "@/lib/types";

/**
 * Метка дубля на карточке воронки:
 *   pool   — у лида есть копия в общей базе;
 *   strong — совпал сайт, телефон, ИНН или почта;
 *   name   — похоже только название.
 */
export type DuplicateMarkKind = "pool" | "strong" | "name";

export interface DuplicateMark {
  kind: DuplicateMarkKind;
  /** Названия похожих лидов — для подсказки. */
  partners: string[];
}

const RANK: Record<DuplicateMarkKind, number> = { pool: 3, strong: 2, name: 1 };

export const MARK_LABEL: Record<DuplicateMarkKind, string> = {
  pool: "копия в базе",
  strong: "дубль",
  name: "похож",
};

/** Пары, у которых хотя бы один лид виден на доске. */
export function pairsInView(
  pairs: DuplicatePair[],
  visibleIds: ReadonlySet<string>,
): DuplicatePair[] {
  return pairs.filter((p) => visibleIds.has(p.a.id) || visibleIds.has(p.b.id));
}

/** Метки для лидов на доске: самая сильная из пар лида. */
export function duplicateMarks(
  pairs: DuplicatePair[],
  visibleIds: ReadonlySet<string>,
): Map<string, DuplicateMark> {
  const marks = new Map<string, DuplicateMark>();
  for (const pair of pairs) {
    for (const [self, other] of [
      [pair.a, pair.b],
      [pair.b, pair.a],
    ] as const) {
      if (!visibleIds.has(self.id)) continue;
      const kind: DuplicateMarkKind =
        other.assigned_to === null && self.assigned_to !== null
          ? "pool"
          : pair.strong
            ? "strong"
            : "name";
      const prev = marks.get(self.id);
      if (!prev) {
        marks.set(self.id, { kind, partners: [other.company_name] });
      } else {
        prev.partners.push(other.company_name);
        if (RANK[kind] > RANK[prev.kind]) prev.kind = kind;
      }
    }
  }
  return marks;
}

/** Сколько разных клиентов задвоено: связные группы лидов среди пар. */
export function clientGroupCount(pairs: DuplicatePair[]): number {
  const parent = new Map<string, string>();
  const find = (x: string): string => {
    let root = x;
    while (parent.get(root) !== root) root = parent.get(root)!;
    parent.set(x, root);
    return root;
  };
  for (const { a, b } of pairs) {
    if (!parent.has(a.id)) parent.set(a.id, a.id);
    if (!parent.has(b.id)) parent.set(b.id, b.id);
    parent.set(find(a.id), find(b.id));
  }
  return new Set([...parent.keys()].map(find)).size;
}
