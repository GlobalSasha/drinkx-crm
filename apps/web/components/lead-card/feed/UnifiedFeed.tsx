"use client";

import { Fragment, useMemo, useState } from "react";
import { ChevronDown, Layers, Loader2 } from "lucide-react";
import { useFeed } from "@/lib/hooks/use-feed";
import type { FeedItemOut } from "@/lib/types";
import { dayKey, formatDayHeader, formatTimeShort } from "./_time";
import { entryDate, groupFeed } from "./_group";
import { FeedItemAI } from "./FeedItemAI";
import { FeedItemCall } from "./FeedItemCall";
import { FeedItemComment } from "./FeedItemComment";
import { FeedItemEmail } from "./FeedItemEmail";
import { FeedItemFile } from "./FeedItemFile";
import { FeedItemMessenger } from "./FeedItemMessenger";
import { FeedItemSystem } from "./FeedItemSystem";
import { FeedItemTask } from "./FeedItemTask";
import { FeedComposer } from "./FeedComposer";
import { EmailModal } from "./EmailModal";

interface Props {
  leadId: string;
  /** Lead Card v3 — the left column's «Следующий шаг» drives the
   *  composer into task mode from outside the feed. */
  composerModeRequest?: "comment" | "task" | "call" | "file" | null;
  /** Starting text that comes with `composerModeRequest`. */
  composerPrefill?: string | null;
  onComposerModeRequestConsumed?: () => void;
}

const SYSTEM_TYPES = new Set([
  "system",
  "stage_change",
  "score_update",
  "form_submission",
  "lead_assigned",
  "enrichment_done",
]);

/** «3 служебных события», «5 служебных событий», «21 служебное событие». */
function eventsPhrase(n: number): string {
  const m10 = n % 10;
  const m100 = n % 100;
  if (m10 === 1 && m100 !== 11) return `${n} служебное событие`;
  if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return `${n} служебных события`;
  return `${n} служебных событий`;
}

/**
 * Main container for the unified activity feed. Renders date
 * separators between days, dispatches each item to its per-type
 * component, owns the email-modal + composer-seed state.
 */
export function UnifiedFeed({
  leadId,
  composerModeRequest,
  composerPrefill,
  onComposerModeRequestConsumed,
}: Props) {
  const feed = useFeed(leadId);
  const [openEmail, setOpenEmail] = useState<FeedItemOut | null>(null);
  const [composerSeed, setComposerSeed] = useState<string | undefined>(undefined);
  // Раскрытые серии служебных событий, по ключу серии.
  const [openRuns, setOpenRuns] = useState<Set<string>>(() => new Set());

  // Flatten the paged feed into one chronological list. Automatic Блейк
  // suggestions are retired — keep only the manual «Спросить Блейка»
  // answers (payload_json.source === "blake_chat"); hide the auto cards
  // (source "runner") and any legacy source-less ai_suggestion rows.
  const items = useMemo(() => {
    if (!feed.data) return [] as FeedItemOut[];
    return feed.data.pages
      .flatMap((p) => p.items)
      .filter(
        (it) =>
          it.type !== "ai_suggestion" ||
          it.payload_json?.source === "blake_chat",
      );
  }, [feed.data]);
  const entries = useMemo(() => groupFeed(items), [items]);
  const toggleRun = (key: string) =>
    setOpenRuns((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  if (feed.isLoading) {
    return (
      <div className="flex items-center gap-2 py-8 type-caption text-brand-muted">
        <Loader2 size={14} className="animate-spin" />
        Загрузка ленты…
      </div>
    );
  }
  if (feed.isError) {
    return (
      <div className="py-6 type-caption text-rose">
        Не удалось загрузить ленту. Обнови страницу.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <FeedComposer
        leadId={leadId}
        seed={composerSeed}
        onSeedConsumed={() => setComposerSeed(undefined)}
        modeRequest={composerModeRequest}
        prefillText={composerPrefill}
        onModeRequestConsumed={onComposerModeRequestConsumed}
      />

      <div className="space-y-3">
        {entries.length === 0 && (
          <p className="type-hint text-brand-muted py-4 text-center">
            Лента пуста. Оставьте первый комментарий или задачу ниже.
          </p>
        )}

        {entries.map((entry, idx) => {
          const prev = idx > 0 ? entries[idx - 1] : null;
          const at = entryDate(entry);
          const showHeader = !prev || dayKey(entryDate(prev)) !== dayKey(at);
          const renderItem = (item: FeedItemOut) => (
            <div key={item.id} id={`activity-${item.id}`} className="scroll-mt-32">
              <FeedItemSwitch
                item={item}
                leadId={leadId}
                onOpenEmail={setOpenEmail}
                onAskFollowUp={(seed) => setComposerSeed(seed)}
              />
            </div>
          );
          const key = entry.kind === "item" ? entry.item.id : `run-${entry.key}`;
          return (
            <Fragment key={key}>
              {showHeader && (
                <div className="flex items-center gap-2 pt-2 pb-1">
                  <span className="type-label text-brand-muted">
                    {formatDayHeader(at)}
                  </span>
                  <div className="flex-1 h-px bg-brand-border" />
                </div>
              )}
              {entry.kind === "item" ? (
                renderItem(entry.item)
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => toggleRun(entry.key)}
                    aria-expanded={openRuns.has(entry.key)}
                    className="w-full flex items-center gap-3 type-caption text-brand-muted hover:text-brand-primary text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent rounded-md"
                  >
                    <span className="shrink-0 inline-flex items-center justify-center w-7 h-7 rounded-full bg-brand-panel/60">
                      <Layers size={13} aria-hidden />
                    </span>
                    <span className="flex-1 min-w-0">
                      {eventsPhrase(entry.items.length)}
                    </span>
                    <span className="shrink-0">
                      {formatTimeShort(entry.items.at(-1)!.created_at)}–{formatTimeShort(entry.items[0].created_at)}
                    </span>
                    <ChevronDown
                      size={12}
                      aria-hidden
                      className={`shrink-0 transition-transform duration-150 ${openRuns.has(entry.key) ? "rotate-180" : ""}`}
                    />
                  </button>
                  {openRuns.has(entry.key) && (
                    <div className="space-y-3">{entry.items.map(renderItem)}</div>
                  )}
                </>
              )}
            </Fragment>
          );
        })}

        {feed.hasNextPage && (
          <div className="pt-2 text-center">
            <button
              type="button"
              onClick={() => feed.fetchNextPage()}
              disabled={feed.isFetchingNextPage}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 type-button text-brand-muted hover:text-brand-primary bg-brand-bg hover:bg-brand-panel rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1 disabled:opacity-50"
            >
              {feed.isFetchingNextPage && <Loader2 size={11} className="animate-spin" />}
              Показать ещё
            </button>
          </div>
        )}
      </div>

      {openEmail && (
        <EmailModal item={openEmail} onClose={() => setOpenEmail(null)} />
      )}
    </div>
  );
}

function FeedItemSwitch({
  item,
  leadId,
  onOpenEmail,
  onAskFollowUp,
}: {
  item: FeedItemOut;
  leadId: string;
  onOpenEmail: (item: FeedItemOut) => void;
  onAskFollowUp: (seed: string) => void;
}) {
  if (SYSTEM_TYPES.has(item.type)) return <FeedItemSystem item={item} />;
  switch (item.type) {
    case "comment":
      return <FeedItemComment item={item} />;
    case "task":
      return <FeedItemTask item={item} leadId={leadId} />;
    case "phone":
      return <FeedItemCall item={item} />;
    case "file":
      return <FeedItemFile item={item} leadId={leadId} />;
    case "email":
      return <FeedItemEmail item={item} onOpen={() => onOpenEmail(item)} />;
    case "telegram":
    case "max":
      return <FeedItemMessenger item={item} />;
    case "ai_suggestion":
      return <FeedItemAI item={item} onAskFollowUp={onAskFollowUp} />;
    default:
      // Unknown types fall back to muted system row so a future
      // schema addition doesn't render as blank space.
      return <FeedItemSystem item={item} />;
  }
}
