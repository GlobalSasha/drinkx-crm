"use client";

import { useEffect, useRef, useState } from "react";
import {
  AtSign,
  Calendar,
  ListTodo,
  Loader2,
  MessageSquare,
  Paperclip,
  Phone,
  Send,
  X,
} from "lucide-react";
import { useCreateActivity } from "@/lib/hooks/use-feed";
import { useLead } from "@/lib/hooks/use-lead";
import { useAddParticipant, useLeadParticipants } from "@/lib/hooks/use-lead-participants";
import { useMe } from "@/lib/hooks/use-me";
import { useUsers } from "@/lib/hooks/use-users";
import { activeUsers } from "@/lib/active-users";
import { canManageLead } from "@/lib/lead-roles";
import {
  activeMentionQuery,
  insertAtCaret,
  insertMention,
  mentionedNames,
} from "@/lib/mentions";
import { useUploadLeadFile } from "@/lib/hooks/use-task-files";

// Unsent comment survives a failed send, a reload and leaving the card —
// on a phone the tab is often killed in the background. Per-viewer
// convenience only, so storage errors are ignored.
const draftKey = (leadId: string) => `drinkx:comment-draft:${leadId}`;

export function loadDraft(leadId: string): string {
  try {
    return window.localStorage.getItem(draftKey(leadId)) ?? "";
  } catch {
    return "";
  }
}

export function saveDraft(leadId: string, text: string): void {
  try {
    if (text.trim()) window.localStorage.setItem(draftKey(leadId), text);
    else window.localStorage.removeItem(draftKey(leadId));
  } catch {
    /* storage unavailable — draft simply isn't kept */
  }
}

/** On a touch screen Enter adds a new line; sending is the button. */
function isTouchScreen(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
}

interface Props {
  leadId: string;
  /** Seed value pushed in by callers — prefills the comment box. */
  seed?: string;
  onSeedConsumed?: () => void;
  /** Lead Card v3 — switch the composer into a specific mode and
   *  focus the input. Used by «Поставить задачу» in `NextStepLine` to drop the user
   *  straight into task creation. Cleared via `onModeRequestConsumed`
   *  after applying. */
  modeRequest?: Mode | null;
  /** Text to start with when `modeRequest` arrives (call outcome). */
  prefillText?: string | null;
  onModeRequestConsumed?: () => void;
}

type Mode = "comment" | "task" | "call" | "file";

/**
 * Activity composer with 4 modes (Комментарий / Задача / Звонок / Файл).
 * Default mode is `comment`; the mode switcher buttons live to the right
 * of the input.
 */
export function FeedComposer({
  leadId,
  seed,
  onSeedConsumed,
  modeRequest,
  prefillText,
  onModeRequestConsumed,
}: Props) {
  const [mode, setMode] = useState<Mode>("comment");
  const [text, setText] = useState("");
  const [taskDue, setTaskDue] = useState<string>(""); // datetime-local: yyyy-mm-ddTHH:mm
  const [callMinutes, setCallMinutes] = useState<string>("");
  const [picked, setPicked] = useState<File | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const [caret, setCaret] = useState(0);
  const [highlighted, setHighlighted] = useState(0);
  // Позиция «@», для которой список закрыли через Esc.
  const [dismissedAt, setDismissedAt] = useState<number | null>(null);

  const { data: me } = useMe();
  const { data: users } = useUsers();
  const { data: lead } = useLead(leadId);
  const { data: participants } = useLeadParticipants(leadId);
  const addParticipant = useAddParticipant(leadId);
  // Отметили того, кто не видит карточку, — ответственный (руководитель,
  // админ) может тут же сделать его участником: тогда тот откроет лид по
  // ссылке из уведомления, прочитает историю и ответит здесь же.
  const [grantAccess, setGrantAccess] = useState(true);
  const [grantError, setGrantError] = useState(false);

  const participantIds = new Set((participants ?? []).map((p) => p.user_id));
  const seesCard = (u: { id: string; role: string }) =>
    !lead || u.role !== "manager" || lead.assigned_to === u.id || participantIds.has(u.id);
  const canManage = canManageLead(me, lead);
  const mentionedHidden =
    mode === "comment"
      ? (() => {
          const names = mentionedNames(text, (users?.items ?? []).map((u) => u.name));
          return (users?.items ?? []).filter(
            (u) => u.id !== me?.id && names.includes(u.name) && !seesCard(u),
          );
        })()
      : [];
  const hiddenNames = mentionedHidden.map((u) => u.name).join(", ");

  const mention = mode === "comment" ? activeMentionQuery(text, caret) : null;
  const candidates =
    mention && mention.start !== dismissedAt
      ? activeUsers(users?.items).filter(
          (u) =>
            u.id !== me?.id &&
            u.name.toLowerCase().includes(mention.query.toLowerCase()),
        )
      : [];
  const activeIndex = Math.min(highlighted, Math.max(candidates.length - 1, 0));
  const pickerOpen = candidates.length > 0;

  const create = useCreateActivity(leadId);
  const uploadFile = useUploadLeadFile(leadId);
  const isPending = create.isPending || uploadFile.isPending || addParticipant.isPending;

  // Restore an unsent comment for this lead (client-only: no SSR mismatch).
  useEffect(() => {
    const draft = loadDraft(leadId);
    if (draft) setText((cur) => cur || draft);
  }, [leadId]);

  useEffect(() => {
    if (mode === "comment") saveDraft(leadId, text);
  }, [leadId, mode, text]);

  // External seed — prefill the comment box and focus it.
  useEffect(() => {
    if (seed === undefined) return;
    setText(seed);
    setMode("comment");
    setTimeout(() => inputRef.current?.focus(), 30);
    onSeedConsumed?.();
  }, [seed, onSeedConsumed]);

  // External mode-switch (e.g. «Поставить задачу» in the header).
  useEffect(() => {
    if (!modeRequest) return;
    setMode(modeRequest);
    // «Как прошёл звонок?» hands over a starting text with the mode.
    if (prefillText) setText(prefillText);
    setTimeout(() => {
      inputRef.current?.focus();
      // The phone action bar calls this from far below the composer.
      inputRef.current?.scrollIntoView?.({ block: "center" });
    }, 30);
    onModeRequestConsumed?.();
  }, [modeRequest, prefillText, onModeRequestConsumed]);

  function reset() {
    setText("");
    setTaskDue("");
    setCallMinutes("");
    setPicked(null);
    setGrantAccess(true);
    setGrantError(false);
  }

  async function handleSubmit(e?: React.FormEvent) {
    if (e) e.preventDefault();
    const value = text.trim();
    // File mode: a file must be picked; caption is optional (no text guard)
    if (mode !== "file" && !value) return;

    if (mode === "comment") {
      // Сначала доступ, потом комментарий: уведомление об упоминании
      // приходит со ссылкой, только если человек уже участник.
      if (canManage && grantAccess && mentionedHidden.length > 0) {
        setGrantError(false);
        try {
          for (const u of mentionedHidden) {
            await addParticipant.mutateAsync({ user_id: u.id });
          }
        } catch {
          setGrantError(true);
          return;
        }
      }
      try {
        await create.mutateAsync({ type: "comment", body: value });
        // Drop the draft right away — not one render later via the save
        // effect — so a quick reload after sending can't bring it back.
        saveDraft(leadId, "");
        reset();
      } catch {
        /* keep text */
      }
      return;
    }

    if (mode === "task") {
      if (!taskDue) return;
      const due = new Date(taskDue); // datetime-local — exact time the manager set
      if (Number.isNaN(due.getTime())) return;
      try {
        await create.mutateAsync({
          type: "task",
          body: value,
          task_due_at: due.toISOString(),
          payload_json: { title: value, source: "feed_composer" },
        });
        reset();
      } catch {
        /* keep text */
      }
      return;
    }

    if (mode === "call") {
      const minutes = Number(callMinutes);
      try {
        await create.mutateAsync({
          type: "phone",
          body: value,
          payload_json: {
            duration_minutes: Number.isFinite(minutes) && minutes > 0 ? minutes : null,
            source: "feed_composer",
          },
        });
        reset();
      } catch {
        /* keep text */
      }
      return;
    }

    if (mode === "file") {
      if (!picked) return;
      try {
        await uploadFile.mutateAsync({
          file: picked,
          caption: value || undefined,
        });
        reset();
      } catch {
        /* error surfaced via mutation state; keep state in place */
      }
      return;
    }
  }

  function applyEdit(next: { text: string; caret: number }) {
    setText(next.text);
    setCaret(next.caret);
    setHighlighted(0);
    setTimeout(() => {
      inputRef.current?.focus();
      inputRef.current?.setSelectionRange(next.caret, next.caret);
    }, 0);
  }

  function pickMention(name: string) {
    if (!mention) return;
    applyEdit(insertMention(text, mention.start, caret, name));
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (pickerOpen) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const step = e.key === "ArrowDown" ? 1 : -1;
        setHighlighted((activeIndex + step + candidates.length) % candidates.length);
        return;
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault();
        pickMention(candidates[activeIndex].name);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setDismissedAt(mention?.start ?? null);
        return;
      }
    }
    if (e.key === "Enter" && !e.shiftKey && mode === "comment" && !isTouchScreen()) {
      e.preventDefault();
      handleSubmit();
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-card border border-brand-border bg-white p-2.5"
    >
      <div className="flex items-end gap-2">
        <textarea
          ref={inputRef}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            setCaret(e.target.selectionStart);
            setHighlighted(0);
          }}
          onSelect={(e) => setCaret(e.currentTarget.selectionStart)}
          onKeyDown={handleKeyDown}
          role="combobox"
          aria-label="Текст записи"
          aria-expanded={pickerOpen}
          aria-controls="mention-picker"
          aria-autocomplete="list"
          aria-activedescendant={
            pickerOpen ? `mention-option-${candidates[activeIndex].id}` : undefined
          }
          placeholder={
            mode === "comment"
              ? "Написать комментарий…"
              : mode === "task"
                ? "Название задачи..."
                : mode === "call"
                  ? "Заметка по звонку..."
                  : "Подпись к файлу (необязательно)"
          }
          rows={mode === "comment" ? 1 : 2}
          className="flex-1 min-w-0 resize-none bg-transparent outline-none type-body text-brand-primary placeholder:text-brand-muted px-2 py-1.5"
        />
        <div className="flex items-center gap-1 shrink-0">
          <ModeButton
            active={mode === "comment"}
            onClick={() => setMode("comment")}
            label="Комментарий"
            icon={<MessageSquare size={14} />}
          />
          <ModeButton
            active={mode === "task"}
            onClick={() => setMode("task")}
            label="Задача"
            icon={<ListTodo size={14} />}
          />
          <ModeButton
            active={mode === "call"}
            onClick={() => setMode("call")}
            label="Звонок"
            icon={<Phone size={14} />}
          />
          <ModeButton
            active={mode === "file"}
            onClick={() => setMode("file")}
            label="Файл"
            icon={<Paperclip size={14} />}
          />
        </div>
      </div>

      {pickerOpen && (
        <ul
          id="mention-picker"
          role="listbox"
          aria-label="Кого спросить"
          className="mt-2 max-h-48 overflow-y-auto rounded-xl border border-brand-border bg-white p-1"
        >
          {candidates.map((u, i) => {
            const hidden = !seesCard(u);
            return (
              <li
                key={u.id}
                id={`mention-option-${u.id}`}
                role="option"
                aria-selected={i === activeIndex}
              >
                <button
                  type="button"
                  tabIndex={-1}
                  // Иначе поле теряет фокус раньше, чем сработает клик.
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => pickMention(u.name)}
                  onMouseEnter={() => setHighlighted(i)}
                  className={`w-full flex items-baseline justify-between gap-3 rounded-xl px-3 py-2 coarse:py-3 text-left transition-colors ${
                    i === activeIndex ? "bg-brand-panel" : ""
                  }`}
                >
                  <span className="type-body text-brand-primary truncate">{u.name}</span>
                  {hidden && (
                    <span className="type-caption text-brand-muted shrink-0">
                      не видит эту карточку
                    </span>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {/* Per-mode extra controls */}
      {mode === "task" && (
        <div className="flex items-center gap-2 mt-2 px-2">
          <label className="inline-flex items-center gap-1.5 type-caption text-brand-muted">
            <Calendar size={12} />
            <input
              type="datetime-local"
              value={taskDue}
              onChange={(e) => setTaskDue(e.target.value)}
              aria-label="Срок и время задачи"
              className="bg-transparent outline-none type-caption text-brand-primary"
            />
          </label>
          <button
            type="submit"
            disabled={isPending || !text.trim() || !taskDue}
            className="ml-auto inline-flex items-center gap-1 px-3 py-1.5 type-button bg-brand-accent text-white rounded-full hover:bg-brand-accent/90 disabled:opacity-40 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1"
          >
            {isPending && <Loader2 size={12} className="animate-spin" />}
            Создать задачу
          </button>
        </div>
      )}

      {mode === "call" && (
        <div className="flex items-center gap-2 mt-2 px-2">
          <label className="inline-flex items-center gap-1.5 type-caption text-brand-muted">
            Длительность
            <input
              type="number"
              min={0}
              value={callMinutes}
              onChange={(e) => setCallMinutes(e.target.value)}
              placeholder="мин"
              className="w-16 bg-transparent outline-none type-caption text-brand-primary"
            />
          </label>
          <button
            type="submit"
            disabled={isPending || !text.trim()}
            className="ml-auto inline-flex items-center gap-1 px-3 py-1.5 type-button bg-brand-accent text-white rounded-full hover:bg-brand-accent/90 disabled:opacity-40 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1"
          >
            {isPending && <Loader2 size={12} className="animate-spin" />}
            Записать звонок
          </button>
        </div>
      )}

      {mode === "file" && (
        <div className="flex items-center gap-2 mt-2 px-2">
          {!picked ? (
            <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full type-button cursor-pointer bg-brand-bg border border-brand-border hover:border-brand-accent transition-colors w-fit">
              <Paperclip size={13} /> Выбрать файл
              <input
                type="file"
                className="hidden"
                accept=".pdf,.doc,.docx,.xls,.xlsx,.csv,.txt,.md,.rtf,.png,.jpg,.jpeg,.gif,.webp,.heic,.mp3,.wav,.m4a,.ogg"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) setPicked(f);
                  e.target.value = "";
                }}
              />
            </label>
          ) : (
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full type-caption bg-brand-bg w-fit">
              <Paperclip size={12} className="text-brand-muted" />
              <span className="text-brand-primary">{picked.name}</span>
              <button
                type="button"
                onClick={() => setPicked(null)}
                aria-label="Отменить выбор"
                className="text-brand-muted hover:text-rose"
              >
                <X size={12} />
              </button>
            </div>
          )}
          <button
            type="submit"
            disabled={isPending || !picked}
            className="ml-auto inline-flex items-center gap-1 px-3 py-1.5 type-button bg-brand-accent text-white rounded-full hover:bg-brand-accent/90 disabled:opacity-40 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1"
          >
            {isPending && <Loader2 size={12} className="animate-spin" />}
            Загрузить
          </button>
        </div>
      )}

      {mentionedHidden.length > 0 && (
        <div className="mt-2 px-2">
          {canManage ? (
            <label className="inline-flex items-start gap-2 type-caption text-brand-primary cursor-pointer">
              <input
                type="checkbox"
                checked={grantAccess}
                onChange={(e) => setGrantAccess(e.target.checked)}
                className="mt-0.5 accent-brand-accent"
              />
              <span>
                Добавить в участники: {hiddenNames}. Увидит карточку и сможет ответить
                здесь же; ответственный не меняется
              </span>
            </label>
          ) : (
            <p className="type-caption text-brand-muted">
              {hiddenNames} не видит эту карточку: уведомление придёт без ссылки.
              Попросите ответственного добавить в участники
            </p>
          )}
          {grantError && (
            <p role="alert" className="type-caption text-rose mt-1">
              Не получилось добавить в участники, комментарий не отправлен
            </p>
          )}
        </div>
      )}

      {mode === "comment" && (
        <div className="flex items-center justify-between gap-2 mt-1 px-2">
          <button
            type="button"
            onClick={() => {
              setDismissedAt(null);
              applyEdit(insertAtCaret(text, inputRef.current?.selectionStart ?? text.length));
            }}
            className="inline-flex items-center gap-1 py-1 coarse:py-2 type-caption text-brand-muted hover:text-brand-primary transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1 rounded-full"
          >
            <AtSign size={12} />
            Спросить коллегу
          </button>
          <button
            type="submit"
            disabled={isPending || !text.trim()}
            aria-label="Отправить"
            className="inline-flex items-center gap-1 px-3 py-1 type-button bg-brand-accent text-white rounded-full hover:bg-brand-accent/90 disabled:opacity-40 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1"
          >
            {isPending ? (
              <Loader2 size={12} className="animate-spin" />
            ) : (
              <Send size={12} />
            )}
            Отправить
          </button>
        </div>
      )}
    </form>
  );
}

function ModeButton({
  active,
  onClick,
  label,
  icon,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  icon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      title={label}
      aria-label={label}
      aria-pressed={active}
      className={`inline-flex items-center justify-center w-8 h-8 coarse:w-10 coarse:h-10 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1 ${
        active
          ? "bg-brand-accent text-white"
          : "text-brand-muted hover:text-brand-primary hover:bg-brand-bg"
      }`}
    >
      {icon}
    </button>
  );
}
