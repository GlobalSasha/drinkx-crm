"use client";

// «Настройки → Корзина»: удалённые лиды и кнопка «Восстановить».
// Кому что видно, решает сервер (см. use-lead-trash). Безвозвратного
// удаления здесь нет намеренно.

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle, Loader2, RotateCcw, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/Button";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/Empty";
import { LoadingState } from "@/components/ui/LoadingState";
import { SearchInput } from "@/components/ui/SearchInput";
import { useLeadTrash, useRestoreLead } from "@/lib/hooks/use-lead-trash";
import { useMe } from "@/lib/hooks/use-me";
import { useUsers } from "@/lib/hooks/use-users";
import type { LeadListItem } from "@/lib/types";

type Notice =
  | { kind: "restored"; id: string; name: string }
  | { kind: "error"; text: string };

function deletedAt(iso: string): string {
  return new Date(iso).toLocaleString("ru-RU", {
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function LeadTrashSection() {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  const { data: me } = useMe();
  const { data: users } = useUsers();
  const trash = useLeadTrash(q);
  const restore = useRestoreLead();
  const [notice, setNotice] = useState<Notice | null>(null);

  const seesAll = me?.role === "admin" || me?.role === "head";

  function ownerLabel(lead: LeadListItem): string {
    if (!lead.assigned_to) return "не назначен";
    const owner = users?.items.find((u) => u.id === lead.assigned_to);
    if (!owner) return "—";
    return owner.deactivated_at ? `${owner.name} (отключён)` : owner.name;
  }

  function onRestore(lead: LeadListItem) {
    setNotice(null);
    restore.mutate(lead.id, {
      onSuccess: () => setNotice({ kind: "restored", id: lead.id, name: lead.company_name }),
      onError: (err) =>
        setNotice({
          kind: "error",
          text:
            err.status === 404
              ? `Лида «${lead.company_name}» уже нет в корзине. Возможно, его вернул кто-то другой.`
              : `Не удалось восстановить «${lead.company_name}». Попробуйте ещё раз.`,
        }),
    });
  }

  return (
    <section className="space-y-4">
      <div>
        <h2 className="type-card-title text-brand-primary">Корзина</h2>
        <p className="type-body text-brand-muted mt-1">
          {seesAll ? "Удалённые лиды всей команды." : "Ваши удалённые лиды."} Лид вернётся на
          прежний этап вместе с контактами, задачами и историей.
        </p>
      </div>

      <SearchInput
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={200}
        placeholder="Название, телефон, почта или ИНН"
        aria-label="Поиск в корзине"
      />

      <div role="status" aria-live="polite">
        {notice?.kind === "restored" && (
          <div className="flex items-start gap-2 rounded-xl border border-success/20 bg-success/5 px-3 py-2">
            <CheckCircle size={16} className="mt-0.5 shrink-0 text-success" aria-hidden />
            <p className="type-body min-w-0 break-words text-brand-primary">
              Лид «{notice.name}» восстановлен.{" "}
              <Link
                href={`/leads/${notice.id}`}
                className="font-semibold text-brand-accent-text underline underline-offset-2"
              >
                Открыть карточку
              </Link>
            </p>
          </div>
        )}
        {notice?.kind === "error" && (
          <div className="flex items-start gap-2 rounded-xl border border-rose/20 bg-rose/5 px-3 py-2">
            <AlertTriangle size={16} className="mt-0.5 shrink-0 text-rose" aria-hidden />
            <p className="type-body min-w-0 break-words text-rose">{notice.text}</p>
          </div>
        )}
      </div>

      {trash.isPending ? (
        <LoadingState label="Загружаем корзину…" />
      ) : trash.isError && trash.items.length === 0 ? (
        <div className="flex flex-col items-center gap-3 py-12">
          <p className="type-body text-rose">Не удалось загрузить корзину</p>
          <Button variant="ghost" size="sm" onClick={() => trash.refetch()}>
            Повторить
          </Button>
        </div>
      ) : trash.items.length === 0 ? (
        <Empty>
          <EmptyHeader>
            <EmptyMedia variant="icon"><Trash2 /></EmptyMedia>
            <EmptyTitle>{q ? "Ничего не нашлось" : "Корзина пуста"}</EmptyTitle>
            <EmptyDescription>
              {q
                ? "Попробуйте другое название или номер телефона."
                : "Удалённые лиды появятся здесь."}
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <>
          <p className="type-caption text-brand-muted tabular-nums">
            {q ? "Найдено" : "В корзине"}: {trash.total}
          </p>
          <ul className="space-y-2">
            {trash.items.map((lead) => {
              const busy = restore.isPending && restore.variables === lead.id;
              return (
                <li
                  key={lead.id}
                  className="flex flex-col gap-3 rounded-card border border-brand-border bg-white px-4 py-3 sm:flex-row sm:items-center"
                >
                  <div className="min-w-0 flex-1">
                    <p className="type-body break-words font-semibold text-brand-primary">
                      {lead.company_name}
                    </p>
                    <p className="type-caption mt-1 break-words text-brand-muted">
                      Ответственный: {ownerLabel(lead)}
                    </p>
                    {lead.deleted_at && (
                      <p className="type-caption text-brand-muted">
                        Удалён {deletedAt(lead.deleted_at)}
                      </p>
                    )}
                  </div>
                  <Button
                    type="button"
                    variant="pill"
                    className="w-full shrink-0 sm:w-auto"
                    onClick={() => onRestore(lead)}
                    disabled={restore.isPending}
                    aria-label={`Восстановить «${lead.company_name}»`}
                  >
                    {busy ? (
                      <Loader2 size={16} className="animate-spin" aria-hidden />
                    ) : (
                      <RotateCcw size={16} aria-hidden />
                    )}
                    Восстановить
                  </Button>
                </li>
              );
            })}
          </ul>
          {trash.hasNextPage && (
            <div className="flex justify-center">
              <Button
                variant="ghost"
                onClick={() => trash.fetchNextPage()}
                disabled={trash.isFetchingNextPage}
              >
                {trash.isFetchingNextPage ? "Загружаем…" : "Показать ещё"}
              </Button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
