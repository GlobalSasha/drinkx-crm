"use client";

import {
  ArrowRightLeft,
  ClipboardList,
  Sparkles,
  User,
  Settings,
} from "lucide-react";
import type { FeedItemOut } from "@/lib/types";
import { formatTimeShort } from "./_time";

interface Props {
  item: FeedItemOut;
}

/**
 * Compact, muted row for auto-generated events. No author avatar —
 * the icon carries the meaning and the row blends into the feed.
 */
export function FeedItemSystem({ item }: Props) {
  const { icon, text } = render(item);
  return (
    <div className="flex items-center gap-3 type-caption text-brand-muted">
      {/* Same 28px icon column + 12px gap as every other feed row, so all
          feed text starts on one vertical line. */}
      <span className="shrink-0 inline-flex items-center justify-center w-7 h-7 rounded-full bg-brand-panel/60">
        {icon}
      </span>
      <span className="flex-1 min-w-0 truncate">{text}</span>
      <span className="shrink-0 font-mono text-xs text-brand-muted">
        {formatTimeShort(item.created_at)}
      </span>
    </div>
  );
}

function render(item: FeedItemOut): { icon: React.ReactNode; text: string } {
  switch (item.type) {
    case "stage_change": {
      const from = (item.payload_json?.from_stage_name as string | null | undefined) || "—";
      const to = (item.payload_json?.to_stage_name as string | null | undefined) || "—";
      return {
        icon: <ArrowRightLeft size={13} />,
        text: `Стадия изменена: ${from} → ${to}`,
      };
    }
    case "lead_assigned": {
      if (item.payload_json?.source === "transfer") {
        const from = (item.payload_json?.from_name as string | null | undefined) || "база";
        const to = (item.payload_json?.to_name as string | null | undefined) || "—";
        return {
          icon: <User size={13} />,
          text: `Лид передан: ${from} → ${to}${item.body ? ` · ${item.body}` : ""}`,
        };
      }
      return {
        icon: <User size={13} />,
        text: "Лид взят в работу",
      };
    }
    case "enrichment_done":
      return {
        icon: <Sparkles size={13} />,
        text: "Обогащение AI завершено",
      };
    case "form_submission": {
      const form = item.payload_json?.form_name as string | undefined;
      return {
        icon: <ClipboardList size={13} />,
        text: form ? `Заявка с формы: ${form}` : "Заявка с формы",
      };
    }
    default:
      return {
        icon: <Settings size={13} />,
        text: item.body || item.type,
      };
  }
}
