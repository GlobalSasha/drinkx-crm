"use client";

import { useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { ErrorText, FormActions, TOUCH, TOUCH_ICON, useSave } from "./form";

const MAX_ROWS = 20;

interface Props<T> {
  title: string;
  items: T[];
  canEdit: boolean;
  /** Новая строка. Оставшиеся такими же не сохраняются. */
  blank: T;
  /** Что говорит карточка, пока список пуст. */
  empty: string;
  /** Подпись кнопок для скринридера: «Добавить {what}», «Изменить {what}». */
  what: string;
  /** «Ещё позиция». */
  addLabel: string;
  renderItem: (item: T) => ReactNode;
  /** Поля строки. `autoFocus` — у первого поля последней строки. */
  renderFields: (row: {
    draft: T;
    update: (patch: Partial<T>) => void;
    number: number;
    autoFocus: boolean;
  }) => ReactNode;
  /** Ещё один способ добавить строку, под полями. */
  extra?: (append: (item: T) => void) => ReactNode;
  onSave: (items: T[]) => Promise<unknown>;
  /** Перед списком. */
  children?: ReactNode;
}

/**
 * Карточка со списком: одна кнопка открывает все строки на правку, «Сохранить»
 * отправляет список целиком. Черновик живёт здесь: обновление проекта его не
 * трогает, и форма остаётся, даже если проект за это время завершили.
 */
export function EditableListCard<T extends object>({
  title,
  items,
  canEdit,
  blank,
  empty,
  what,
  addLabel,
  renderItem,
  renderFields,
  extra,
  onSave,
  children,
}: Props<T>) {
  const [draft, setDraft] = useState<T[] | null>(null);
  const { busy, error, setError, run } = useSave();

  const isBlank = (row: T) => JSON.stringify(row) === JSON.stringify(blank);
  function close() {
    setDraft(null);
    setError(null);
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {canEdit && !draft && (
          <Button
            variant="pill"
            size="sm"
            className={TOUCH}
            aria-label={`${items.length ? "Изменить" : "Добавить"} ${what}`}
            onClick={() => setDraft(items.length ? items : [blank])}
          >
            {items.length ? "Изменить" : "Добавить"}
          </Button>
        )}
      </CardHeader>
      {children}
      {draft ? (
        <form
          className="flex flex-col gap-4"
          onSubmit={async (e) => {
            e.preventDefault();
            if (await run(() => onSave(draft.filter((row) => !isBlank(row))))) close();
          }}
        >
          {draft.map((row, i) => (
            <div key={i} className="flex items-start gap-2">
              <div className="min-w-0 flex-1">
                {renderFields({
                  draft: row,
                  update: (patch) =>
                    setDraft((rows) => rows!.map((r, j) => (j === i ? { ...r, ...patch } : r))),
                  number: i + 1,
                  autoFocus: i === draft.length - 1,
                })}
              </div>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                className={`mt-1 shrink-0 border-transparent coarse:mt-0 ${TOUCH_ICON}`}
                aria-label={`Убрать строку ${i + 1}`}
                onClick={() => setDraft(draft.filter((_, j) => j !== i))}
              >
                <X size={14} aria-hidden />
              </Button>
            </div>
          ))}
          <div className="flex flex-col items-start gap-2">
            <Button
              type="button"
              variant="link"
              className={`h-auto px-0 ${TOUCH}`}
              disabled={draft.length >= MAX_ROWS}
              onClick={() => setDraft([...draft, blank])}
            >
              {addLabel}
            </Button>
            {extra?.((item) =>
              setDraft((rows) => [...rows!.filter((row) => !isBlank(row)), item]),
            )}
          </div>
          <ErrorText>{error}</ErrorText>
          <FormActions busy={busy} onCancel={close} />
        </form>
      ) : items.length > 0 ? (
        <ul className="flex flex-col gap-3">
          {items.map((item, i) => (
            <li key={i} className="type-body text-brand-primary [overflow-wrap:anywhere]">
              {renderItem(item)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="type-body text-brand-muted">{empty}</p>
      )}
    </Card>
  );
}
