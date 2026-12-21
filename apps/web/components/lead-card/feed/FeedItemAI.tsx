"use client";

import { Sparkles } from "lucide-react";
import type { FeedItemOut } from "@/lib/types";
import { formatTimeShort } from "./_time";

interface Props {
  item: FeedItemOut;
  /** Pre-fills the composer with «@Блейк ...» for follow-up questions. */
  onAskFollowUp?: (seed: string) => void;
}

/**
 * AI suggestion / Блейк's chat answer rendered as a native feed message.
 *
 * - Background: subtle brand-soft tint so AI messages stand out from
 *   manager comments without being loud.
 * - Кнопки действия («Позвонить», «Отправить КП») здесь нет: её получали
 *   только автоматические подсказки (source "runner"), а они в ленту больше
 *   не попадают. Ответ на вопрос (source "blake_chat") действий не несёт.
 * - "Спросить подробнее" fires the parent callback with an empty seed
 *   so the composer focuses with the "@Блейк " prefix.
 */
export function FeedItemAI({ item, onAskFollowUp }: Props) {
  return (
    <div className="flex gap-3 group">
      <div className="shrink-0 w-7 h-7 rounded-full bg-brand-accent flex items-center justify-center">
        <Sparkles size={13} className="text-white" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="type-caption text-brand-muted">
          <span className="font-semibold text-brand-accent-text">Блейк</span>
          <span className="mx-1.5">·</span>
          <span>{formatTimeShort(item.created_at)}</span>
        </p>
        <div className="mt-1">
          {item.body && (
            <p className="type-body text-brand-primary whitespace-pre-wrap break-words">
              {item.body}
            </p>
          )}
          {onAskFollowUp && (
            <div className="flex flex-wrap items-center gap-2 mt-3">
              <button
                type="button"
                onClick={() => onAskFollowUp("")}
                className="inline-flex items-center px-3 py-1 type-button text-brand-accent-text hover:bg-brand-soft/60 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1"
              >
                Спросить подробнее
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
