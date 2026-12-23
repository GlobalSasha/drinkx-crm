"use client";

import {
  Component,
  createRef,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ComponentProps,
  type ReactNode,
} from "react";
import { ChevronDown, Loader2, Pencil, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { InlineConfirm } from "@/components/ui/InlineConfirm";
import { Modal } from "@/components/ui/Modal";
import { apiErrorDetail } from "@/lib/api-error";
import { gateViolationText } from "@/lib/gate";
import type { GateViolationOut } from "@/lib/types";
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
export function useSave(initialError: string | null = null) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(initialError);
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

/** Поля, которые отличаются от открытых: чужую правку остальных не трогаем. */
export function changedFields<T extends object>(next: T, opened: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(next).filter(([name, value]) => value !== opened[name as keyof T]),
  ) as Partial<T>;
}

/** Поля и кнопки формы: пока она сохраняется, править нечего.
 *
 *  Chromium уводит фокус из поля в тот же миг, как его выключили, — эффекты
 *  его уже не застают. Поэтому класс: `getSnapshotBeforeUpdate` смотрит до
 *  правки страницы. После ответа возвращаем фокус, если человек сам никуда не
 *  перешёл. */
export class FormFields extends Component<{ busy: boolean; children: ReactNode }> {
  private fields = createRef<HTMLFieldSetElement>();
  private focused: Element | null = null;

  getSnapshotBeforeUpdate(prev: { busy: boolean }) {
    if (this.props.busy && !prev.busy) {
      const active = document.activeElement;
      this.focused = this.fields.current?.contains(active) ? active : null;
    }
    return null;
  }

  componentDidUpdate(prev: { busy: boolean }) {
    if (this.props.busy || !prev.busy) return;
    const { focused } = this;
    this.focused = null;
    if (
      focused instanceof HTMLElement &&
      focused.isConnected &&
      document.activeElement === document.body
    ) {
      focused.focus();
    }
  }

  render() {
    return (
      <fieldset ref={this.fields} disabled={this.props.busy} className="contents">
        {this.props.children}
      </fieldset>
    );
  }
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

/** Почему этап не пустил и поле для причины, если пройти всё же можно. */
export function GateRefusal({
  violations,
  reason,
  onReason,
}: {
  violations: GateViolationOut[];
  reason: string;
  onReason: (value: string) => void;
}) {
  if (violations.length === 0) return null;
  return (
    <div className="flex flex-col gap-3 rounded-lg border border-rose/20 bg-rose/5 p-4">
      <div role="alert">
        <p className="type-label text-rose">Лид не проходит проверку этапа:</p>
        <ul>
          {violations.map((v) => (
            <li key={v.code} className="type-body text-rose [overflow-wrap:anywhere]">
              {gateViolationText(v)}
            </li>
          ))}
        </ul>
      </div>
      {!violations.some((v) => v.hard) && (
        <Field label="Почему продолжаем без этого">
          <textarea
            rows={2}
            maxLength={500}
            value={reason}
            onChange={(e) => onReason(e.target.value)}
            className={TEXTAREA}
          />
        </Field>
      )}
    </div>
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

/** Карандаш строки. Нажали, пока строка сохраняется, — форма откроется, когда
 *  придёт ответ: раньше в ней были бы старые значения. */
export function EditRowButton({
  label,
  saving,
  onEdit,
}: {
  label: string;
  saving: boolean;
  onEdit: () => void;
}) {
  const [wanted, setWanted] = useState(false);
  useEffect(() => {
    if (wanted && !saving) onEdit();
  }, [wanted, saving, onEdit]);
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-sm"
      className={cn("border-transparent aria-disabled:opacity-40", TOUCH_ICON)}
      aria-label={label}
      aria-disabled={saving}
      onClick={() => setWanted(true)}
    >
      <Pencil size={14} aria-hidden />
    </Button>
  );
}

export function DeleteRow({
  prompt,
  busy,
  onConfirm,
}: {
  prompt: string;
  busy: boolean;
  onConfirm: () => Promise<void>;
}) {
  return (
    <InlineConfirm
      prompt={prompt}
      confirmLabel="Да, удалить"
      onConfirm={onConfirm}
      destructive
      busy={busy}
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

const INCOMPLETE = "Введите дату целиком";

function dateProblem(input: HTMLInputElement, max: string): string | null {
  if (input.validity.badInput) return INCOMPLETE;
  if (!input.value) return null;
  if (input.value < MIN_DATE || input.value > MAX_DATE) {
    return "Проверьте дату: год должен быть от 2020 до 2100";
  }
  return input.value > max ? "Дата не может быть в будущем" : null;
}

interface DateDraftOptions {
  value: string | null;
  max?: string;
  onSave: (value: string | null) => Promise<unknown>;
}

/** Дата, которая сохраняется при уходе с поля. Пока её правят или сервер
 *  отказал, показывает набранное, а не пришедшее с сервера. */
export function useDateDraft({ value, max = MAX_DATE, onSave }: DateDraftOptions) {
  const [draft, setDraft] = useState<string | null>(null);
  const { busy, error, setError, run } = useSave();

  async function commit(input: HTMLInputElement) {
    const problem = dateProblem(input, max);
    if (problem) return setError(problem);
    if (draft === null || draft === (value ?? "")) {
      setDraft(null);
      return setError(null);
    }
    if (await run(() => onSave(draft || null))) setDraft(null);
  }

  function reset() {
    setDraft(null);
    setError(null);
  }
  const input = {
    min: MIN_DATE,
    max,
    value: draft ?? value ?? "",
    disabled: busy,
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => {
      setDraft(e.target.value);
      setError(null);
    },
    onBlur: (e: React.FocusEvent<HTMLInputElement>) => void commit(e.target),
  };
  // Набранное целиком, в том числе «» — дату стёрли; null — нечего продолжать.
  const typed = error === INCOMPLETE ? null : draft;
  return { typed, busy, error, reset, input };
}

export function DateInput({
  label,
  date,
}: {
  label: string;
  date: ReturnType<typeof useDateDraft>;
}) {
  return (
    <span className="flex min-w-0 flex-col gap-1">
      <input
        type="date"
        aria-label={label}
        {...date.input}
        onKeyDown={(e) => {
          if (e.key === "Enter") e.currentTarget.blur();
        }}
        className={cn(FIELD, "h-10 w-40 py-0")}
      />
      <ErrorText>{date.error}</ErrorText>
    </span>
  );
}

export function DateField({ label, ...options }: DateDraftOptions & { label: string }) {
  return <DateInput label={label} date={useDateDraft(options)} />;
}

/** Окно с заголовком и крестиком; пока идёт запрос, не закрывается.
 *  `onClose` должен быть постоянным: `Modal` при его смене заново ставит
 *  фокус в начало. */
export function ProjectDialog({
  title,
  busy,
  onClose,
  children,
}: {
  title: string;
  busy: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const busyNow = useRef(busy);
  useEffect(() => {
    busyNow.current = busy;
  }, [busy]);
  const close = useCallback(() => {
    if (!busyNow.current) onClose();
  }, [onClose]);
  return (
    <Modal open onClose={close} title={title} size="max-w-lg" dismissOnBackdrop={false}>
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
          disabled={busy}
          onClick={close}
        >
          <X size={16} aria-hidden />
        </Button>
      </div>
      {children}
    </Modal>
  );
}
