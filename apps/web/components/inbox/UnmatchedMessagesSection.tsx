"use client";

import { useState } from "react";
import {
  Mail,
  MessageCircle,
  Phone,
  PhoneIncoming,
  PhoneOutgoing,
  PhoneMissed,
  Play,
  Loader2,
  X,
  Inbox,
} from "lucide-react";
import { LoadingState } from "@/components/ui/LoadingState";
import { Empty, EmptyHeader, EmptyMedia, EmptyTitle, EmptyDescription } from "@/components/ui/Empty";

import {
  useAssignInboxMessage,
  useInboxUnmatchedMessages,
} from "@/lib/hooks/use-inbox";
import { useLeads } from "@/lib/hooks/use-leads";
import type { InboxMessageOut, LeadListItem } from "@/lib/types";

function getMeta(channel: string): {
  icon: typeof Mail;
  label: string;
  badgeClass: string;
} {
  switch (channel) {
    case "telegram":
      return { icon: MessageCircle, label: "Telegram", badgeClass: "bg-info/10 text-info border-info/20" };
    case "max":
      return { icon: MessageCircle, label: "MAX", badgeClass: "bg-brand-panel text-brand-muted-strong border-brand-border" };
    case "phone":
      return { icon: Phone, label: "Телефон", badgeClass: "bg-warning/10 text-warning border-warning/20" };
    default:
      return { icon: Mail, label: channel, badgeClass: "bg-black/5 text-brand-muted border-brand-border" };
  }
}

function getCallIcon(msg: InboxMessageOut) {
  if (msg.call_status === "missed") return PhoneMissed;
  return msg.direction === "outbound" ? PhoneOutgoing : PhoneIncoming;
}

function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString("ru-RU", {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function formatCallDuration(seconds: number | null | undefined): string {
  const s = seconds ?? 0;
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function LeadSearchPicker({
  onPick,
  onClose,
}: {
  onPick: (lead: LeadListItem) => void;
  onClose: () => void;
}) {
  const [q, setQ] = useState("");
  const { data } = useLeads({ q: q || undefined, workspace_search: true, page_size: 12 });
  const items = data?.items ?? [];

  return (
    <div className="absolute right-0 top-full mt-1 w-80 max-w-[calc(100vw-2rem)] bg-white rounded-xl border border-brand-border shadow-overlay z-30 p-2">
      <div className="flex items-center justify-between gap-2 mb-2">
        <input
          autoFocus
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Найти лид по компании…"
          className="flex-1 text-sm px-2 py-1.5 rounded-lg bg-brand-bg border border-brand-border outline-none focus:border-brand-accent"
        />
        <button
          onClick={onClose}
          className="p-2 rounded-lg text-brand-muted hover:bg-black/5"
          aria-label="Закрыть"
        >
          <X size={16} />
        </button>
      </div>

      <div className="max-h-64 overflow-y-auto flex flex-col gap-0.5">
        {items.length === 0 && (
          <div className="text-xs text-brand-muted px-2 py-3">Ничего не найдено</div>
        )}
        {items.map((l) => (
          <button
            key={l.id}
            onClick={() => onPick(l)}
            className="text-left px-2 py-1.5 rounded-lg hover:bg-brand-bg transition-colors"
          >
            <div className="text-sm font-semibold text-brand-primary truncate">{l.company_name}</div>
            <div className="text-xs font-mono text-brand-muted truncate">
              {l.city || "—"} · {l.segment || "—"}
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}

function UnmatchedRow({ msg }: { msg: InboxMessageOut }) {
  const assign = useAssignInboxMessage();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [hidden, setHidden] = useState(false);

  if (hidden) return null;

  const { icon: ChannelIcon, label: channelLabel, badgeClass } = getMeta(msg.channel);
  const isPhone = msg.channel === "phone";
  const PhoneStateIcon = isPhone ? getCallIcon(msg) : null;
  const preview = isPhone
    ? msg.summary?.trim() ||
      msg.body ||
      `${msg.direction === "outbound" ? "Исходящий" : "Входящий"} звонок, ${formatCallDuration(msg.call_duration)}`
    : msg.body || "(пустое сообщение)";

  function handlePick(lead: LeadListItem) {
    setPickerOpen(false);
    assign.mutate(
      { id: msg.id, lead_id: lead.id },
      {
        onSuccess: () => setHidden(true),
      },
    );
  }

  return (
    <div className="rounded-xl border border-brand-border bg-white p-4 flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 mb-1 flex-wrap">
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-xs font-semibold ${badgeClass}`}
          >
            {PhoneStateIcon ? <PhoneStateIcon size={12} /> : <ChannelIcon size={12} />}
            {channelLabel}
          </span>
          <span className="text-xs font-mono text-brand-muted truncate">
            от {msg.sender_id || "—"}
          </span>
          <span className="text-xs font-mono text-brand-muted">·</span>
          <span className="text-xs font-mono text-brand-muted">
            {formatDateTime(msg.created_at)}
          </span>
        </div>

        <div className="text-sm text-brand-primary whitespace-pre-wrap break-words">{preview}</div>

        {isPhone && msg.media_url && (
          <a
            href={msg.media_url}
            target="_blank"
            rel="noreferrer"
            className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-brand-accent hover:underline"
          >
            <Play size={12} />
            Запись
          </a>
        )}
      </div>

      <div className="flex flex-wrap gap-2 md:flex-nowrap shrink-0">
        <div className="relative">
          <button
            onClick={() => setPickerOpen((v) => !v)}
            disabled={assign.isPending}
            className="text-sm font-semibold px-3 py-1.5 rounded-lg bg-black/5 text-brand-primary hover:bg-black/10 disabled:opacity-50"
          >
            {assign.isPending ? (
              <span className="inline-flex items-center gap-1">
                <Loader2 size={12} className="animate-spin" /> Привязка…
              </span>
            ) : (
              "Привязать к лиду"
            )}
          </button>
          {pickerOpen && (
            <LeadSearchPicker onPick={handlePick} onClose={() => setPickerOpen(false)} />
          )}
        </div>
      </div>
    </div>
  );
}

export function UnmatchedMessagesSection() {
  const { data, isLoading, isError } = useInboxUnmatchedMessages(1);
  const items = data?.items ?? [];

  if (isLoading) {
    return (
      <section className="mt-10">
        <header className="mb-3">
          <h2 className="text-base font-semibold text-brand-primary">Мессенджеры и звонки</h2>
        </header>
        <LoadingState label="Загрузка…" />
      </section>
    );
  }

  if (isError) {
    return (
      <section className="mt-10">
        <header className="mb-3">
          <h2 className="text-base font-semibold text-brand-primary">Мессенджеры и звонки</h2>
        </header>
        <div className="text-sm text-rose py-6 text-center">
          Не удалось загрузить нематченные сообщения.
        </div>
      </section>
    );
  }

  if (items.length === 0) {
    return (
      <section className="mt-10">
        <header className="mb-3">
          <h2 className="text-base font-semibold text-brand-primary">Мессенджеры и звонки</h2>
        </header>
        <Empty>
          <EmptyHeader>
            <EmptyMedia variant="icon"><Inbox /></EmptyMedia>
            <EmptyTitle>Нераспознанных писем нет</EmptyTitle>
            <EmptyDescription>
              Сюда попадают входящие, которые AI не смог автоматически
              привязать к существующему лиду. Подключите Gmail в Настройках → Каналы,
              и непривязанные сообщения будут появляться здесь.
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      </section>
    );
  }

  return (
    <section className="mt-10">
      <header className="mb-3 flex items-baseline justify-between">
        <h2 className="text-base font-semibold text-brand-primary">Мессенджеры и звонки</h2>
        <span className="text-xs font-mono text-brand-muted">
          {items.length} {items.length === 1 ? "сообщение" : "сообщений"}
        </span>
      </header>
      <div className="flex flex-col gap-2.5">
        {items.map((m) => (
          <UnmatchedRow key={m.id} msg={m} />
        ))}
      </div>
    </section>
  );
}
