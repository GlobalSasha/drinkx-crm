"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, CheckCircle2, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { ApiError } from "@/lib/api-client";
import {
  useDismissPair,
  useMergePair,
  useTrashPairLead,
} from "@/lib/hooks/use-lead-duplicates";
import type { DuplicateLeadBrief, DuplicatePair, DuplicateReason } from "@/lib/types";

interface Me {
  id: string;
  role: string;
}

interface Props {
  pairs: DuplicatePair[];
  me: Me;
  onClose: () => void;
}

const REASON_TEXT: Record<DuplicateReason, string> = {
  inn: "один ИНН",
  site: "один сайт",
  phone: "один телефон",
  email: "одна почта",
  name: "похожее название",
};

type Pending = "merge" | "trash" | null;

const isLeader = (me: Me) => me.role === "admin" || me.role === "head";

/** Какой лид пары оставить по умолчанию: свой, а не из общей базы; затем
 *  тот, где больше работы; затем более ранний. */
export function defaultKeep(pair: DuplicatePair, me: Me): string {
  const { a, b } = pair;
  if ((a.assigned_to === null) !== (b.assigned_to === null)) {
    return a.assigned_to === null ? b.id : a.id;
  }
  const work = (l: DuplicateLeadBrief) => l.open_tasks_count * 3 + l.comments_count;
  if (work(a) !== work(b)) return work(a) > work(b) ? a.id : b.id;
  if (!isLeader(me)) {
    if (a.assigned_to === me.id && b.assigned_to !== me.id) return a.id;
    if (b.assigned_to === me.id && a.assigned_to !== me.id) return b.id;
  }
  return (a.created_at ?? "") <= (b.created_at ?? "") ? a.id : b.id;
}

/** Менеджер не может оставить лид из общей базы: оставленный лид должен
 *  быть его, иначе после слияния клиент уйдёт в базу. */
function canKeep(lead: DuplicateLeadBrief, me: Me): boolean {
  return isLeader(me) || lead.assigned_to === me.id;
}

function canTrash(lead: DuplicateLeadBrief, me: Me): boolean {
  return isLeader(me) || lead.assigned_to === me.id;
}

/**
 * Разбор дублей из воронки: пары по одной, рядом. Оставить один лид и
 * влить в него второй, отправить второй в корзину или отметить, что это
 * разные клиенты. Слияние и удаление — в два нажатия, ничего не
 * происходит само (анти-паттерн №4).
 */
export function DuplicatesReviewModal({ pairs: allPairs, me, onClose }: Props) {
  const [index, setIndex] = useState(0);
  // Разобранное прячем сразу, не дожидаясь, пока список пар обновится с
  // сервера: иначе пару можно нажать второй раз. Ушедший лид (влит или в
  // корзине) уносит все свои пары.
  const [goneLeads, setGoneLeads] = useState<ReadonlySet<string>>(new Set());
  const [goneKeys, setGoneKeys] = useState<ReadonlySet<string>>(new Set());
  const pairs = useMemo(
    () =>
      allPairs.filter(
        (p) =>
          !goneLeads.has(p.a.id) &&
          !goneLeads.has(p.b.id) &&
          !goneKeys.has(`${p.a.id}:${p.b.id}`),
      ),
    [allPairs, goneLeads, goneKeys],
  );
  const [keepByPair, setKeepByPair] = useState<Record<string, string>>({});
  const [pending, setPending] = useState<Pending>(null);
  const [error, setError] = useState<{ key: string; text: string } | null>(null);
  const merge = useMergePair();
  const trash = useTrashPairLead();
  const dismiss = useDismissPair();
  const busy = merge.isPending || trash.isPending || dismiss.isPending;

  const current = pairs[Math.min(index, pairs.length - 1)];
  const pairKey = current ? `${current.a.id}:${current.b.id}` : "";
  const keepId = current ? (keepByPair[pairKey] ?? defaultKeep(current, me)) : "";
  const [kept, other] = useMemo(() => {
    if (!current) return [undefined, undefined];
    return current.a.id === keepId ? [current.a, current.b] : [current.b, current.a];
  }, [current, keepId]);

  function fail(err: unknown) {
    const detail = err instanceof ApiError ? (err.body as { detail?: string } | undefined)?.detail : undefined;
    setError({
      key: pairKey,
      text: typeof detail === "string" ? detail : "Не получилось. Обновите страницу и попробуйте ещё раз.",
    });
    setPending(null);
  }

  // Пара уходит из списка — на её место встаёт следующая, поэтому номер
  // не двигаем.
  function done() {
    setPending(null);
    setError(null);
  }

  function confirm() {
    if (!kept || !other || busy) return;
    const leaving = other.id;
    const onSuccess = () => {
      setGoneLeads((prev) => new Set(prev).add(leaving));
      done();
    };
    if (pending === "merge") {
      merge.mutate({ masterId: kept.id, duplicateId: other.id }, { onSuccess, onError: fail });
    } else if (pending === "trash") {
      trash.mutate(other.id, { onSuccess, onError: fail });
    }
  }

  function markDifferent() {
    if (!current || busy) return;
    setError(null);
    const key = pairKey;
    dismiss.mutate([current.a.id, current.b.id], {
      onSuccess: () => {
        setGoneKeys((prev) => new Set(prev).add(key));
        done();
      },
      onError: fail,
    });
  }

  function pick(id: string) {
    if (busy) return;
    setPending(null);
    setKeepByPair((prev) => ({ ...prev, [pairKey]: id }));
  }

  return (
    <Modal open onClose={onClose} title="Разобрать дубли" size="max-w-2xl" dismissOnBackdrop={false}>
      <div className="-m-6 p-6 max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-3 mb-4">
          <div className="min-w-0">
            <h2 className="text-base font-semibold tracking-tight text-brand-primary">
              Разобрать дубли
              {current && pairs.length > 1 && (
                <span className="ml-2 text-brand-muted font-normal tabular-nums">
                  {Math.min(index, pairs.length - 1) + 1} из {pairs.length}
                </span>
              )}
            </h2>
            {current && (
              <p className="text-xs text-brand-muted mt-0.5">
                Совпало: {current.reasons.map((r) => REASON_TEXT[r]).join(", ")}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-black/5 text-brand-muted transition-colors shrink-0"
            aria-label="Закрыть"
          >
            <X size={18} />
          </button>
        </div>

        {!current && (
          <div className="flex flex-col items-center gap-2 py-12 text-center">
            <CheckCircle2 size={28} className="text-brand-accent" />
            <p className="text-sm text-brand-primary">Все дубли разобраны</p>
            <Button type="button" variant="pill" size="sm" onClick={onClose} className="mt-2">
              Закрыть
            </Button>
          </div>
        )}

        {current && kept && other && (
          <>
            <p className="text-xs text-brand-muted mb-2">
              Нажмите на лид, который оставить. Всё из второго переедет в него.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {[current.a, current.b].map((lead) => (
                <LeadSide
                  key={lead.id}
                  lead={lead}
                  me={me}
                  keep={lead.id === keepId}
                  selectable={canKeep(lead, me)}
                  onPick={() => pick(lead.id)}
                />
              ))}
            </div>

            {error?.key === pairKey && (
              <div className="mt-3 flex items-start gap-2 bg-rose/5 border border-rose/20 rounded-xl px-3 py-2">
                <AlertTriangle size={14} className="text-rose shrink-0 mt-0.5" />
                <p className="text-xs text-rose">{error.text}</p>
              </div>
            )}

            {pending && (
              <div className="mt-3 flex items-start gap-2 bg-warning/5 border border-warning/20 rounded-xl px-3 py-2">
                <AlertTriangle size={14} className="text-warning shrink-0 mt-0.5" />
                <p className="text-xs text-brand-primary">
                  {pending === "merge" ? (
                    <>
                      Комментарии, задачи, файлы и контакты «{other.company_name}» переедут в «
                      {kept.company_name}», а сам лид уйдёт в архив. <b>Отменить объединение нельзя.</b>
                    </>
                  ) : (
                    <>
                      «{other.company_name}» уйдёт в корзину вместе со своей историей. Вернуть
                      можно в разделе «Настройки» → «Корзина».
                    </>
                  )}
                </p>
              </div>
            )}

            <div className="mt-4 flex flex-wrap gap-2 justify-end">
              {pending ? (
                <>
                  <Button type="button" variant="pill" size="sm" onClick={() => setPending(null)} disabled={busy}>
                    Назад
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant={pending === "trash" ? "destructive" : "primary"}
                    onClick={confirm}
                    disabled={busy}
                  >
                    {busy && <Loader2 size={13} className="animate-spin" />}
                    {pending === "merge" ? "Да, объединить" : "Да, в корзину"}
                  </Button>
                </>
              ) : (
                <>
                  <Button type="button" variant="ghost" size="sm" onClick={markDifferent} disabled={busy}>
                    {dismiss.isPending && <Loader2 size={13} className="animate-spin" />}
                    Это разные клиенты
                  </Button>
                  {canTrash(other, me) && (
                    <Button
                      type="button"
                      variant="pill"
                      size="sm"
                      onClick={() => setPending("trash")}
                      disabled={busy}
                    >
                      Второй — в корзину
                    </Button>
                  )}
                  <Button type="button" size="sm" onClick={() => setPending("merge")} disabled={busy}>
                    Объединить
                  </Button>
                </>
              )}
            </div>

            {pairs.length > 1 && !pending && (
              <div className="mt-4 pt-3 border-t border-brand-border flex justify-between">
                <Button
                  type="button"
                  variant="link"
                  size="sm"
                  disabled={index === 0 || busy}
                  onClick={() => setIndex((i) => Math.max(0, i - 1))}
                >
                  ← Предыдущая
                </Button>
                <Button
                  type="button"
                  variant="link"
                  size="sm"
                  disabled={index >= pairs.length - 1 || busy}
                  onClick={() => setIndex((i) => Math.min(pairs.length - 1, i + 1))}
                >
                  Пропустить →
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}

function LeadSide({
  lead,
  me,
  keep,
  selectable,
  onPick,
}: {
  lead: DuplicateLeadBrief;
  me: Me;
  keep: boolean;
  selectable: boolean;
  onPick: () => void;
}) {
  const owner =
    lead.assigned_to === null
      ? "общая база"
      : lead.assigned_to === me.id
        ? "вы"
        : (lead.owner_name ?? "коллега");
  const rows: [string, string][] = [
    ["Этап", lead.stage_name ?? "—"],
    ["Ответственный", owner],
    ["Задачи", lead.open_tasks_count ? `${lead.open_tasks_count} открыт.` : "—"],
    ["Комментарии", lead.comments_count ? String(lead.comments_count) : "—"],
    ["Сайт", lead.website ?? "—"],
    ["Телефон", lead.phone ?? "—"],
    ["Город", lead.city ?? "—"],
  ];
  // Карточку лида из общей базы менеджеру не открыть — ссылку не даём.
  const linkable = me.role === "admin" || me.role === "head" || lead.assigned_to === me.id;
  return (
    <div
      role={selectable ? "radio" : undefined}
      aria-checked={selectable ? keep : undefined}
      tabIndex={selectable ? 0 : undefined}
      onClick={selectable ? onPick : undefined}
      onKeyDown={
        selectable
          ? (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onPick();
              }
            }
          : undefined
      }
      className={`rounded-xl border p-3 text-sm transition-colors ${
        keep ? "border-brand-accent bg-brand-soft/40" : "border-brand-border"
      } ${selectable ? "cursor-pointer hover:border-brand-accent/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent" : ""}`}
    >
      <div className="flex items-center gap-2 mb-2 min-w-0">
        {linkable ? (
          <Link
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            href={`/leads/${lead.id}` as any}
            onClick={(e) => e.stopPropagation()}
            className="font-semibold text-brand-primary truncate hover:underline"
          >
            {lead.company_name}
          </Link>
        ) : (
          <span className="font-semibold text-brand-primary truncate">{lead.company_name}</span>
        )}
        {keep && (
          <span className="ml-auto shrink-0 rounded bg-brand-accent px-1.5 text-xs font-semibold leading-4 text-white">
            оставить
          </span>
        )}
      </div>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 gap-y-0.5 text-xs">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-brand-muted">{k}</dt>
            <dd className="text-brand-primary break-words">{v}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
