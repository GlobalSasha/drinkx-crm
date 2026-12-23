"use client";

import { useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { useFreshProject, useUpdateProject } from "@/lib/hooks/use-projects";
import type { ProjectOut } from "@/lib/types";
import { ErrorText, FormActions, FormFields, TOUCH, TOUCH_ICON, useSave } from "./form";

const MAX_ROWS = 20;

type ListName = "equipment" | "people" | "criteria" | "documents";
type Row<K extends ListName> = ProjectOut[K][number];

interface Props<K extends ListName> {
  project: ProjectOut;
  field: K;
  title: string;
  /** Новая строка. Оставшиеся такими же не сохраняются. */
  blank: Row<K>;
  /** Что говорит карточка, пока список пуст. */
  empty: string;
  /** Подпись кнопок для скринридера: «Добавить {what}», «Изменить {what}». */
  what: string;
  /** «Ещё позиция». */
  addLabel: string;
  renderItem: (item: Row<K>) => ReactNode;
  /** Поля строки. `autoFocus` — у первого поля последней строки. */
  renderFields: (row: {
    draft: Row<K>;
    update: (patch: Partial<Row<K>>) => void;
    number: number;
    autoFocus: boolean;
  }) => ReactNode;
  /** Ещё один способ добавить строку, под полями. */
  extra?: (append: (item: Row<K>) => void) => ReactNode;
  /** Перед списком. */
  children?: ReactNode;
}

/**
 * Карточка со списком: одна кнопка открывает все строки на правку, «Сохранить»
 * отправляет список целиком. Черновик живёт здесь: обновление проекта его не
 * трогает, и форма остаётся, даже если проект за это время завершили.
 *
 * Раз список уходит целиком, перед отправкой сверяем его с сервером: чужие
 * строки, добавленные за время правки, иначе пропали бы.
 */
export function EditableListCard<K extends ListName>({
  project,
  field,
  title,
  blank,
  empty,
  what,
  addLabel,
  renderItem,
  renderFields,
  extra,
  children,
}: Props<K>) {
  const rowsOf = (p: ProjectOut) => p[field] as Row<K>[];
  const items = rowsOf(project);
  const fresh = useFreshProject(project.id);
  const update = useUpdateProject(project.id);
  const [opening, setOpening] = useState(false);
  const [draft, setDraft] = useState<Row<K>[] | null>(null);
  // Список, с которого начат черновик.
  const [base, setBase] = useState<Row<K>[]>([]);
  // Что в списке теперь, если его успел изменить кто-то другой.
  const [theirs, setTheirs] = useState<Row<K>[] | null>(null);
  const { busy, error, setError, run } = useSave();

  const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
  const isBlank = (row: Row<K>) => same(row, blank);

  async function open() {
    setOpening(true);
    // Не перечитался — начинаем с того, что на экране: сверка будет и при сохранении.
    const now = await fresh().catch(() => project);
    setOpening(false);
    if (!now.can_edit) return;
    const rows = rowsOf(now);
    setBase(rows);
    setDraft(rows.length ? rows : [blank]);
  }
  function close() {
    setDraft(null);
    setTheirs(null);
    setError(null);
  }
  async function save(expected: Row<K>[]) {
    let sent = false;
    const ok = await run(async () => {
      const now = rowsOf(await fresh());
      if (!same(now, expected)) return setTheirs(now);
      await update.mutateAsync({ [field]: draft!.filter((row) => !isBlank(row)) });
      sent = true;
    });
    if (ok && sent) close();
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        {project.can_edit && !draft && (
          <Button
            variant="pill"
            size="sm"
            className={TOUCH}
            aria-label={`${items.length ? "Изменить" : "Добавить"} ${what}`}
            disabled={opening}
            onClick={() => void open()}
          >
            {items.length ? "Изменить" : "Добавить"}
          </Button>
        )}
      </CardHeader>
      {children}
      {draft ? (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            void save(base);
          }}
        >
          <FormFields busy={busy}>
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
            {theirs ? (
              <div className="flex flex-col gap-3 rounded-lg border border-brand-border bg-brand-bg p-4">
                <div role="alert">
                  <p className="type-body font-medium text-brand-primary">
                    Список изменили, пока вы правили
                  </p>
                  <p className="type-caption text-brand-muted">
                    «Сохранить мой» заменит его вашими строками. Сейчас в списке:
                  </p>
                </div>
                {theirs.length > 0 ? (
                  <Rows items={theirs} renderItem={renderItem} />
                ) : (
                  <p className="type-body text-brand-muted">Пусто</p>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="pill"
                    size="sm"
                    className={TOUCH}
                    onClick={() => {
                      setBase(theirs);
                      void save(theirs);
                    }}
                  >
                    Сохранить мой
                  </Button>
                  <Button type="button" variant="ghost" size="sm" className={TOUCH} onClick={close}>
                    Взять новый список
                  </Button>
                </div>
              </div>
            ) : (
              <FormActions busy={busy} onCancel={close} />
            )}
          </FormFields>
        </form>
      ) : items.length > 0 ? (
        <Rows items={items} renderItem={renderItem} />
      ) : (
        <p className="type-body text-brand-muted">{empty}</p>
      )}
    </Card>
  );
}

function Rows<T>({ items, renderItem }: { items: T[]; renderItem: (item: T) => ReactNode }) {
  return (
    <ul className="flex flex-col gap-3">
      {items.map((item, i) => (
        <li key={i} className="type-body text-brand-primary [overflow-wrap:anywhere]">
          {renderItem(item)}
        </li>
      ))}
    </ul>
  );
}
