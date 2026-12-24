"use client";

import { useState } from "react";
import { Pencil } from "lucide-react";
import { C } from "@/lib/design-system";
import { apiErrorDetail } from "@/lib/api-error";

/** Сетка строки «название — значение»: одна для всех строк «Информации». */
export const INFO_ROW =
  "grid grid-cols-[7rem_minmax(0,1fr)] gap-3 items-baseline -mx-2 px-2 py-1 coarse:min-h-11 coarse:py-3 rounded-md";
export const INFO_ROW_EDITABLE = "group cursor-text hover:bg-brand-bg transition-colors";
export const INFO_INPUT =
  "w-full min-w-0 type-body bg-brand-bg border border-brand-accent/40 rounded-lg px-2 py-1 focus:outline-none focus:border-brand-accent";

/** Кнопка внутри строки: щелчок ловит сама строка, кнопка даёт клавиатуру. */
export function InfoValueButton({
  label,
  empty,
  children,
}: {
  label: string;
  empty?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={empty ? `${label}: указать` : undefined}
      title={empty ? undefined : "Изменить"}
      className={`flex w-full min-w-0 items-baseline gap-2 rounded-md text-left ${C.focusRing}`}
    >
      <span className="min-w-0 flex-1">{children}</span>
      <Pencil
        size={12}
        aria-hidden
        className="shrink-0 text-brand-muted opacity-0 group-hover:opacity-100 transition-opacity"
      />
    </button>
  );
}

/** Введено не то: сообщение для человека, поле остаётся открытым. */
export class InputError extends Error {}

/** Правка на месте: черновик, сохранение и ошибка рядом с полем. */
export function useInlineEdit(saved: string, onSave?: (v: string | null) => Promise<unknown>) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function start() {
    setDraft(saved);
    setError(null);
    setEditing(true);
  }

  async function commit() {
    if (!onSave) return;
    // Ничего не меняли — ничего не шлём: щелчок по полю и уход с него не
    // должны переписывать значение.
    if (draft.trim() === saved.trim()) {
      setEditing(false);
      return;
    }
    setBusy(true);
    try {
      await onSave(draft.trim() === "" ? null : draft.trim());
      setEditing(false);
    } catch (e) {
      // Не сохранилось — значение остаётся в поле, причина видна (BUG-50).
      setError(
        e instanceof InputError
          ? e.message
          : apiErrorDetail(e, "Не удалось сохранить. Попробуйте ещё раз."),
      );
    } finally {
      setBusy(false);
    }
  }

  return {
    editing,
    busy,
    error,
    start,
    field: {
      autoFocus: true,
      value: draft,
      disabled: busy,
      onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
        setDraft(e.target.value);
        setError(null);
      },
      onBlur: () => void commit(),
      onKeyDown: (e: React.KeyboardEvent) => {
        if (e.key === "Escape") setEditing(false);
        if (e.key === "Enter" && !(e.target instanceof HTMLTextAreaElement)) void commit();
      },
    },
  };
}

export function InlineError({ children }: { children: string | null }) {
  if (!children) return null;
  return (
    <p role="alert" className="type-hint text-rose mt-1">
      {children}
    </p>
  );
}

interface InfoRowProps {
  label: string;
  value: string | null;
  /** Подсказка — только пока поле открыто на правку. */
  hint?: string;
  readOnly?: boolean;
  rawValue?: string | null;
  onSave?: (v: string | null) => Promise<unknown>;
  inputType?: "text" | "number" | "email" | "tel" | "select";
  inputProps?: React.InputHTMLAttributes<HTMLInputElement>;
  options?: string[];
  optionLabel?: (v: string) => string;
  /** Строка не правится на месте, а открывает своё окно — как «Воронка». */
  onOpen?: () => void;
  /** Пустые поля свёрнуты: пустая строка прячется. Открытая на правку
   *  остаётся, иначе вместе с ней пропала бы ошибка сохранения. */
  collapsed?: boolean;
}

export function InfoRow({
  label,
  value,
  hint,
  readOnly,
  rawValue,
  onSave,
  inputType = "text",
  inputProps,
  options,
  optionLabel,
  onOpen,
  collapsed,
}: InfoRowProps) {
  const edit = useInlineEdit(rawValue ?? value ?? "", onSave);
  const editable = !readOnly && (!!onSave || !!onOpen);

  if (collapsed && !value && !edit.editing) return null;

  const text = value ? (
    <span className={`block type-body tabular-nums break-words [overflow-wrap:anywhere] ${C.color.text}`}>
      {value}
    </span>
  ) : (
    <span className={`block type-caption text-brand-muted`}>{editable ? "Указать" : "Не указано"}</span>
  );

  return (
    <div
      onClick={editable && !edit.editing ? (onOpen ?? edit.start) : undefined}
      className={`${INFO_ROW} ${editable && !edit.editing ? INFO_ROW_EDITABLE : ""}`}
    >
      <span className={`type-caption text-brand-muted`}>{label}</span>
      <div className="min-w-0">
        {edit.editing ? (
          <>
            {inputType === "select" ? (
              <select {...edit.field} aria-label={label} className={INFO_INPUT}>
                <option value="">— очистить —</option>
                {(options ?? []).map((opt) => (
                  <option key={opt} value={opt}>
                    {optionLabel ? optionLabel(opt) : opt}
                  </option>
                ))}
              </select>
            ) : (
              <input {...inputProps} {...edit.field} type={inputType} aria-label={label} className={INFO_INPUT} />
            )}
            {hint && <p className={`type-hint text-brand-muted mt-1`}>{hint}</p>}
          </>
        ) : editable ? (
          <InfoValueButton label={label} empty={!value}>
            {text}
          </InfoValueButton>
        ) : (
          text
        )}
        <InlineError>{edit.error}</InlineError>
      </div>
    </div>
  );
}
