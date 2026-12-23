"use client";

import { useState, type ComponentProps, type ReactNode } from "react";
import { ChevronDown, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { InlineConfirm } from "@/components/ui/InlineConfirm";
import { Modal } from "@/components/ui/Modal";
import { apiErrorDetail } from "@/lib/api-error";
import { cn } from "@/lib/cn";
import { C } from "@/lib/design-system";

/** Общие части карточек и окон проекта: поля, сохранение, окно. */

export const FIELD = cn(C.form.field, "min-w-0 coarse:min-h-11");
export const TEXTAREA =
  "w-full resize-none rounded-lg border border-brand-border bg-white px-4 py-2 type-body text-brand-primary focus:outline-none focus:border-brand-accent focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1";
/** Выпадающий список: стрелка своя, у системной нет отступа от края пилюли. */
export function Select({ className, ...props }: ComponentProps<"select">) {
  return (
    <span className={cn("relative block min-w-0", className)}>
      <select {...props} className={cn(FIELD, "h-10 appearance-none truncate py-0 pr-8")} />
      <ChevronDown
        size={14}
        aria-hidden
        className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-brand-muted"
      />
    </span>
  );
}

/** Высота цели нажатия на сенсорном экране. */
export const TOUCH = "coarse:h-11";
export const TOUCH_ICON = "coarse:h-11 coarse:w-11";

export const MIN_DATE = "2020-01-01";
export const MAX_DATE = "2100-12-31";

/** Сохранение одной карточки: ждём, показываем отказ словами сервера.
 *  `run` отвечает, получилось ли, — черновик закрывают только тогда. */
export function useSave() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(send: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setError(null);
    try {
      await send();
      return true;
    } catch (err) {
      setError(apiErrorDetail(err, "Не удалось сохранить. Попробуйте ещё раз."));
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <p role="alert" className="type-caption text-rose [overflow-wrap:anywhere]">
      {children}
    </p>
  );
}

export function Field({
  label,
  optional,
  className,
  children,
}: {
  label: string;
  optional?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <label className={cn("block min-w-0", className)}>
      <span className="type-label mb-1 block text-brand-muted">
        {label}
        {optional && <span className="font-normal"> (необязательно)</span>}
      </span>
      {children}
    </label>
  );
}

/** «Сохранить» и «Отмена» под формой карточки. */
export function FormActions({
  busy,
  onCancel,
  saveLabel = "Сохранить",
  cancelLabel = "Отмена",
  children,
}: {
  busy: boolean;
  onCancel: () => void;
  saveLabel?: string;
  cancelLabel?: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button type="submit" variant="pill" size="sm" className={TOUCH} disabled={busy}>
        {busy && <Loader2 size={14} className="animate-spin" aria-hidden />}
        {saveLabel}
      </Button>
      <Button
        type="button"
        variant="ghost"
        size="sm"
        className={TOUCH}
        onClick={onCancel}
        disabled={busy}
      >
        {cancelLabel}
      </Button>
      {children && <span className="ml-auto">{children}</span>}
    </div>
  );
}

export function DeleteRow({ prompt, onConfirm }: { prompt: string; onConfirm: () => void }) {
  return (
    <InlineConfirm
      prompt={prompt}
      confirmLabel="Да, удалить"
      onConfirm={onConfirm}
      destructive
      className="flex-wrap coarse:[&_button]:min-h-11 coarse:[&_button]:px-4"
    >
      {(ask) => (
        <Button type="button" variant="ghost" size="sm" className={TOUCH} onClick={ask}>
          Удалить
        </Button>
      )}
    </InlineConfirm>
  );
}

function dateProblem(input: HTMLInputElement, max: string): string | null {
  if (input.validity.badInput) return "Введите дату целиком";
  if (!input.value) return null;
  if (input.value < MIN_DATE || input.value > MAX_DATE) {
    return "Проверьте дату: год должен быть от 2020 до 2100";
  }
  return input.value > max ? "Дата не может быть в будущем" : null;
}

/** Дата, которая сохраняется при уходе с поля. Пока её правят, показывает
 *  набранное, а не пришедшее с сервера. */
export function DateField({
  label,
  value,
  max = MAX_DATE,
  onSave,
}: {
  label: string;
  value: string | null;
  max?: string;
  onSave: (value: string | null) => Promise<unknown>;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const { error, setError, run } = useSave();

  async function commit(input: HTMLInputElement) {
    const problem = dateProblem(input, max);
    if (problem) return setError(problem);
    if (draft === null || draft === (value ?? "")) {
      setDraft(null);
      return setError(null);
    }
    if (await run(() => onSave(draft || null))) setDraft(null);
  }

  return (
    <span className="flex min-w-0 flex-col gap-1">
      <input
        type="date"
        aria-label={label}
        min={MIN_DATE}
        max={max}
        value={draft ?? value ?? ""}
        onChange={(e) => {
          setDraft(e.target.value);
          setError(null);
        }}
        onBlur={(e) => void commit(e.target)}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
        }}
        className={cn(FIELD, "h-10 w-40 py-0")}
      />
      <ErrorText>{error}</ErrorText>
    </span>
  );
}

/** Окно с заголовком и крестиком. `onClose` должен быть постоянным: `Modal`
 *  при его смене заново ставит фокус в начало. */
export function ProjectDialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Modal open onClose={onClose} title={title} size="max-w-lg" dismissOnBackdrop={false}>
      <div className="mb-4 flex items-center justify-between gap-2">
        <p aria-hidden className="type-section-title text-brand-primary">
          {title}
        </p>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className={cn("shrink-0", TOUCH_ICON)}
          aria-label="Закрыть"
          onClick={onClose}
        >
          <X size={16} aria-hidden />
        </Button>
      </div>
      {children}
    </Modal>
  );
}
