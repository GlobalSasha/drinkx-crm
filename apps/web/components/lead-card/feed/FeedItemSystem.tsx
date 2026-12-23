"use client";

import Link from "next/link";
import {
  ArrowRightLeft,
  ChartGantt,
  ClipboardList,
  Sparkles,
  User,
  Settings,
} from "lucide-react";
import type { FeedItemOut } from "@/lib/types";
import { C } from "@/lib/design-system";
import { formatTimeShort } from "./_time";

/** События проекта в ленте лида — `log_event` в app/projects/services.py. */
const PROJECT_EVENTS = new Map([
  ["created", "Проект создан"],
  ["launched", "Пилот запущен"],
  ["won", "Проект завершён успешно"],
  ["lost", "Проект завершён отказом"],
  ["resumed", "Проект возвращён в работу"],
]);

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
    <div className="flex items-start gap-3 type-caption text-brand-muted">
      {/* Same 28px icon column + 12px gap as every other feed row, so all
          feed text starts on one vertical line. */}
      <span className="shrink-0 inline-flex items-center justify-center w-7 h-7 rounded-full bg-brand-panel/60">
        {icon}
      </span>
      <span className="flex-1 min-w-0 pt-1 break-words">{text}</span>
      <span className="shrink-0 pt-1 text-brand-muted">
        {formatTimeShort(item.created_at)}
      </span>
    </div>
  );
}

function render(item: FeedItemOut): { icon: React.ReactNode; text: React.ReactNode } {
  const p = item.payload_json;
  const projectEvent =
    p?.source === "project" ? PROJECT_EVENTS.get(String(p.event)) : undefined;
  if (projectEvent) {
    // Сервер пишет «Создан проект: название».
    const name = item.body?.split(": ").slice(1).join(": ");
    return {
      icon: <ChartGantt size={13} />,
      text: (
        <>
          {projectEvent}
          {name && `: ${name}`} ·{" "}
          <Link
            href={`/projects/${p?.project_id}`}
            className={`rounded-md text-brand-primary underline underline-offset-4 ${C.focusRing}`}
          >
            Открыть проект
          </Link>
        </>
      ),
    };
  }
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
