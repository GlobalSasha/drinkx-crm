"use client";

import { Calendar, CheckSquare, ListTodo, Paperclip, Square } from "lucide-react";
import type { FeedItemOut } from "@/lib/types";
import { useCompleteTask } from "@/lib/hooks/use-feed";
import { useReopenLeadTask } from "@/lib/hooks/use-lead-tasks";
import { describeDue } from "../NextStepLine";
import { formatDateShort, formatTimeShort } from "./_time";

interface Props {
  item: FeedItemOut;
  leadId: string;
}

/** Срок словами и временем: «завтра, 14:00», «до 28.12», «просрочено на 2 дня». */
export function dueText(iso: string, now: Date = new Date()): { label: string; overdue: boolean } {
  const due = describeDue(iso, now);
  const time = formatTimeShort(iso);
  // Полночь — срок без времени: форма задачи ставит её, когда время не выбрали.
  if (due.overdue || time === "00:00") return due;
  return { label: `${due.label}, ${time}`, overdue: false };
}

export function FeedItemTask({ item, leadId }: Props) {
  const complete = useCompleteTask(leadId);
  const reopen = useReopenLeadTask(leadId);
  // Задачу «Освежить контакт» ставит система при передаче лида.
  const author =
    item.author_name ||
    (item.payload_json?.source === "lead_transfer" ? "Автоматически" : "Менеджер");
  const title = (item.payload_json?.title as string | undefined) ?? item.body ?? "Задача";

  // Выполненная задача — уже история: одна строка без карточки. «Вернуть» —
  // на случай случайного нажатия на галочку.
  if (item.task_done) {
    return (
      <div className="flex gap-3 items-start">
        <div className="shrink-0 w-7 h-7 rounded-full bg-brand-panel/60 flex items-center justify-center">
          <CheckSquare size={13} className="text-success" />
        </div>
        <div className="flex-1 min-w-0 pt-1 type-caption text-brand-muted">
          <span className="line-through">{title}</span>
          <span className="mx-1.5">·</span>
          <span>
            выполнено
            {item.task_completed_at ? ` ${formatDateShort(item.task_completed_at)}` : ""}
          </span>
          <span className="mx-1.5">·</span>
          <button
            type="button"
            onClick={() => reopen.mutate(item.id)}
            disabled={reopen.isPending}
            className="text-brand-accent-text hover:underline disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1 rounded"
          >
            вернуть
          </button>
          {reopen.isError && (
            <p role="alert" className="mt-1 text-rose">
              Не удалось вернуть задачу в работу. Попробуйте ещё раз.
            </p>
          )}
        </div>
      </div>
    );
  }

  const due = item.task_due_at ? dueText(item.task_due_at) : null;

  return (
    <div className="flex gap-3 group">
      <div className="shrink-0 w-7 h-7 rounded-full bg-brand-panel flex items-center justify-center">
        <ListTodo size={13} className="text-brand-muted-strong" />
      </div>
      <div className="flex-1 min-w-0">
        <p className="type-caption text-brand-muted">
          <span className="font-semibold text-brand-primary">{author}</span>
          <span className="mx-1.5">·</span>
          <span>Задача</span>
          <span className="mx-1.5">·</span>
          <span>{formatTimeShort(item.created_at)}</span>
        </p>

        <div className="mt-1 rounded-md border border-brand-border bg-white p-3">
          <div className="flex items-start gap-2">
            {/* Зона нажатия 40px при значке 16px: на телефоне по галочке не промахнуться. */}
            <button
              type="button"
              onClick={() => complete.mutate(item.id)}
              disabled={complete.isPending}
              aria-label="Отметить выполненной"
              className="shrink-0 -m-3 p-3 text-brand-muted hover:text-brand-accent transition-colors disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent rounded-md"
            >
              <Square size={16} />
            </button>
            <div className="flex-1 min-w-0">
              <p className="type-body text-brand-primary break-words">{title}</p>
              {due && (
                <p
                  className={`mt-1 inline-flex items-center gap-1 type-caption ${
                    due.overdue ? "text-rose" : "text-brand-muted"
                  }`}
                >
                  <Calendar size={11} className="shrink-0" aria-hidden />
                  {due.label}
                </p>
              )}
              {complete.isError && (
                <p role="alert" className="mt-1 type-caption text-rose">
                  Не удалось закрыть задачу. Попробуйте ещё раз.
                </p>
              )}
              {item.file_url && (
                <a
                  href={item.file_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex w-fit items-center gap-1 mt-1 type-caption text-brand-accent-text hover:underline"
                >
                  <Paperclip size={11} />
                  {item.file_kind || "Файл"}
                </a>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
