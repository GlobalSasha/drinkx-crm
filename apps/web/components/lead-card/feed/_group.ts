import type { FeedItemOut } from "@/lib/types";
import { dayKey } from "./_time";

// Служебные события, которые можно свернуть: их много, и менеджеру они
// нужны редко. Смена стадии, заявка с формы, передача лида (от кого, кому,
// почему) и события проекта в это число не входят — они всегда на виду и
// разрывают серию.
function isQuiet(item: FeedItemOut): boolean {
  if (item.type === "system" && item.payload_json?.source === "project") return false;
  if (item.type === "system" || item.type === "enrichment_done" || item.type === "score_update") {
    return true;
  }
  return item.type === "lead_assigned" && item.payload_json?.source !== "transfer";
}

/** Сворачиваем серию, только если в ней от трёх событий: два подряд не мешают. */
export const MIN_RUN = 3;

export type FeedEntry =
  | { kind: "item"; item: FeedItemOut }
  | { kind: "run"; key: string; items: FeedItemOut[] };

/**
 * Склеивает подряд идущие служебные события одного дня в одну запись.
 * Ключ серии — id её первой (самой новой) записи: при «Показать ещё» серия на
 * стыке страниц дорастает вниз, а ключ и раскрытость не меняются.
 */
export function groupFeed(items: FeedItemOut[]): FeedEntry[] {
  const out: FeedEntry[] = [];
  let run: FeedItemOut[] = [];
  const flush = () => {
    if (run.length >= MIN_RUN) out.push({ kind: "run", key: run[0].id, items: run });
    else for (const item of run) out.push({ kind: "item", item });
    run = [];
  };
  for (const item of items) {
    const sameDay = run.length > 0 && dayKey(run[0].created_at) === dayKey(item.created_at);
    if (isQuiet(item) && (run.length === 0 || sameDay)) {
      run.push(item);
      continue;
    }
    flush();
    if (isQuiet(item)) run.push(item);
    else out.push({ kind: "item", item });
  }
  flush();
  return out;
}

export function entryDate(entry: FeedEntry): string {
  return entry.kind === "item" ? entry.item.created_at : entry.items[0].created_at;
}
