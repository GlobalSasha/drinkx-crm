"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ClipboardList,
  Loader2,
  Plus,
  Trash2,
} from "lucide-react";
import { clsx } from "clsx";

import { T } from "@/lib/design-system";
import { pageContainerVariants } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/LoadingState";
import { Modal } from "@/components/ui/Modal";
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/Empty";
import { useMe } from "@/lib/hooks/use-me";
import {
  useDeleteForm,
  useFormAnalytics,
  useForms,
  useToggleFormActive,
} from "@/lib/hooks/use-forms";
import { relativeTime } from "@/lib/relative-time";
import { FormEditor } from "@/components/forms/FormEditor";
import { FormStatsCard } from "@/components/forms/FormStatsCard";
import type { FormAnalytics, WebFormOut } from "@/lib/types";


export default function FormsPage() {
  const router = useRouter();
  const { data: me, isLoading: meLoading } = useMe();
  const formsQuery = useForms();
  const analyticsQuery = useFormAnalytics();
  const toggleActive = useToggleFormActive();
  const deleteForm = useDeleteForm();

  const [editing, setEditing] = useState<WebFormOut | null>(null);
  const [creating, setCreating] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<WebFormOut | null>(null);

  // Role guard — admin/head only. Wait for `me` to resolve before
  // bouncing so freshly-loaded admins don't get redirected to /today
  // during the first render.
  useEffect(() => {
    if (meLoading) return;
    if (!me) return;
    if (me.role !== "admin" && me.role !== "head") {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      router.replace("/today" as any);
    }
  }, [me, meLoading, router]);

  const items = formsQuery.data?.items ?? [];

  function openEditor(form: WebFormOut) {
    setEditing(form);
  }

  function openCreator() {
    setCreating(true);
  }

  function closeEditor() {
    setEditing(null);
    setCreating(false);
  }

  function handleDelete() {
    if (!confirmDelete) return;
    deleteForm.mutate(confirmDelete.id, {
      onSuccess: () => setConfirmDelete(null),
    });
  }

  if (meLoading || (!me && !formsQuery.isError)) {
    return (
      <div className="flex-1 flex items-center justify-center min-h-[60vh]">
        <LoadingState />
      </div>
    );
  }

  if (me && me.role !== "admin" && me.role !== "head") {
    // Already kicking off the redirect via useEffect — render nothing
    // to avoid a flash of forbidden content.
    return null;
  }

  return (
    <>
      <div className={pageContainerVariants({ surface: "data" })}>
        <PageHeader
          icon={<ClipboardList size={20} />}
          title="Формы"
          actions={
            <>
              <span className="text-brand-muted text-xs tabular-nums">
                {items.length}
              </span>
              <Button onClick={openCreator}>
                <Plus size={15} />
                Новая форма
              </Button>
            </>
          }
        />

        {formsQuery.isLoading && (
          <LoadingState />
        )}

        {formsQuery.isError && (
          <div className="flex items-center gap-2 px-4 py-3 rounded-xl bg-rose/10 text-rose text-sm">
            <AlertCircle size={14} />
            Не удалось загрузить формы.
          </div>
        )}

        {!formsQuery.isLoading && !formsQuery.isError && items.length === 0 && (
          <EmptyState onCreate={openCreator} />
        )}

        {items.length > 0 && (
          <div className="rounded-card border border-brand-border bg-white overflow-hidden overflow-x-auto">
            <div className="min-w-4xl">
              <div className={`grid grid-cols-[minmax(200px,1fr)_180px_90px_110px_140px_100px] items-center gap-3 px-4 py-2.5 bg-brand-bg border-b border-brand-border type-table-header text-brand-muted`}>
                <span>Название</span>
                <span>Slug</span>
                <span className="text-right">Подач</span>
                <span>Активна</span>
                <span>Создана</span>
                <span />
              </div>
              <div className="divide-y divide-brand-border">
                {items.map((form) => (
                  <FormRow
                    key={form.id}
                    form={form}
                    onClick={() => openEditor(form)}
                    onToggleActive={(next) =>
                      toggleActive.mutate({
                        id: form.id,
                        is_active: next,
                      })
                    }
                    onDelete={() => setConfirmDelete(form)}
                  />
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Channel analytics */}
        <ChannelAnalyticsSection query={analyticsQuery} />
      </div>

      <FormEditor
        open={creating || !!editing}
        form={editing ?? undefined}
        onClose={closeEditor}
        onSaved={(saved) => {
          // Editor stays open and switches to edit-mode for the saved
          // record so the manager can immediately copy the embed code.
          setCreating(false);
          setEditing(saved);
        }}
      />

      {confirmDelete && (
        <ConfirmDeleteModal
          form={confirmDelete}
          isPending={deleteForm.isPending}
          onCancel={() => setConfirmDelete(null)}
          onConfirm={handleDelete}
        />
      )}
    </>
  );
}

// ---------------------------------------------------------------------------
// Row
// ---------------------------------------------------------------------------

function FormRow({
  form,
  onClick,
  onToggleActive,
  onDelete,
}: {
  form: WebFormOut;
  onClick: () => void;
  onToggleActive: (next: boolean) => void;
  onDelete: () => void;
}) {
  return (
    <div
      onClick={onClick}
      className="grid grid-cols-[minmax(200px,1fr)_180px_90px_110px_140px_100px] items-center gap-3 px-4 py-3 cursor-pointer hover:bg-brand-bg/50 transition-colors"
    >
      <div className="min-w-0">
        <div className="text-sm font-semibold text-brand-primary truncate">{form.name}</div>
        {form.redirect_url && (
          <div className={`${T.mono} text-brand-muted truncate`}>
            → {form.redirect_url}
          </div>
        )}
        <FormStatsCard formId={form.id} />
      </div>
      <span className={`${T.mono} text-brand-muted truncate`}>
        /{form.slug}
      </span>
      <span className="text-right text-sm font-mono text-brand-primary tabular-nums">
        {form.submissions_count}
      </span>
      <button
        onClick={(e) => {
          e.stopPropagation();
          onToggleActive(!form.is_active);
        }}
        className={clsx(
          "relative inline-flex w-9 h-5 rounded-full transition-colors",
          form.is_active ? "bg-brand-accent" : "bg-brand-border",
        )}
        aria-pressed={form.is_active}
        aria-label={form.is_active ? "Деактивировать форму" : "Активировать форму"}
      >
        <span
          className={clsx(
            "absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white border border-black/10 transition-transform",
            form.is_active && "translate-x-4",
          )}
        />
      </button>
      <span className={`${T.mono} text-brand-muted`}>
        {relativeTime(form.created_at)}
      </span>
      <div className="flex items-center justify-end">
        <button
          onClick={(e) => {
            e.stopPropagation();
            onDelete();
          }}
          className="p-1.5 rounded-lg text-brand-muted hover:bg-brand-bg hover:text-rose transition-colors"
          aria-label="Удалить форму"
        >
          <Trash2 size={14} />
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Empty state
// ---------------------------------------------------------------------------

function EmptyState({ onCreate }: { onCreate: () => void }) {
  return (
    <Empty>
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <ClipboardList />
        </EmptyMedia>
        <EmptyTitle>Пока нет ни одной формы</EmptyTitle>
        <EmptyDescription>
          Создайте форму, чтобы лиды с лендинга приходили в CRM автоматически —
          без ручного копирования из почты.
        </EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <Button onClick={onCreate}>
          <Plus size={15} />
          Новая форма
        </Button>
      </EmptyContent>
    </Empty>
  );
}

// ---------------------------------------------------------------------------
// Channel analytics table
// ---------------------------------------------------------------------------

function ChannelAnalyticsSection({
  query,
}: {
  query: { isLoading: boolean; isError: boolean; data?: FormAnalytics };
}) {
  const { isLoading, isError, data } = query;
  const rows = data?.rows ?? [];
  const totalLeads = data?.total_leads ?? 0;
  const totalSubmissions = data?.total_submissions ?? 0;
  const totalWon = data?.total_won ?? 0;
  const totalConversion = totalLeads > 0 ? totalWon / totalLeads : 0;

  return (
    <div className="mt-8">
      <h2 className="type-card-title mb-4">Аналитика по каналам</h2>

      {isLoading && (
        <LoadingState />
      )}

      {isError && (
        <div className="flex items-center gap-2 px-4 py-3 rounded-xl bg-rose/10 text-rose text-sm">
          <AlertCircle size={14} />
          Не удалось загрузить аналитику.
        </div>
      )}

      {!isLoading && !isError && rows.length === 0 && (
        <p className="text-sm text-brand-muted py-4">Данных пока нет.</p>
      )}

      {!isLoading && !isError && rows.length > 0 && (
        <div className="overflow-x-auto rounded-card border border-brand-border bg-white">
          <table className="w-full text-sm min-w-md">
            <thead>
              <tr className={`bg-brand-bg border-b border-brand-border type-table-header text-brand-muted text-left`}>
                <th className="px-4 py-2.5">Канал</th>
                <th className="px-4 py-2.5 text-right">Заявки</th>
                <th className="px-4 py-2.5 text-right">Лиды</th>
                <th className="px-4 py-2.5 text-right">Выиграно</th>
                <th className="px-4 py-2.5 text-right">Конверсия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-brand-border">
              {rows.map((row) => (
                <tr key={`${row.form_id}-${row.channel}`} className="hover:bg-brand-bg/50 transition-colors">
                  <td className="px-4 py-3 font-medium text-brand-primary">{row.channel}</td>
                  <td className="px-4 py-3 text-right font-mono tabular-nums text-brand-primary">{row.submissions}</td>
                  <td className="px-4 py-3 text-right font-mono tabular-nums text-brand-primary">{row.leads}</td>
                  <td className="px-4 py-3 text-right font-mono tabular-nums text-brand-primary">{row.won}</td>
                  <td className="px-4 py-3 text-right font-mono tabular-nums text-brand-primary">
                    {`${(row.conversion * 100).toFixed(0)}%`}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr className={`bg-brand-bg border-t border-brand-border ${T.mono} font-semibold text-brand-primary`}>
                <td className="px-4 py-2.5">Итого</td>
                <td className="px-4 py-2.5 text-right tabular-nums">{totalSubmissions}</td>
                <td className="px-4 py-2.5 text-right tabular-nums">{totalLeads}</td>
                <td className="px-4 py-2.5 text-right tabular-nums">{totalWon}</td>
                <td className="px-4 py-2.5 text-right tabular-nums">
                  {`${(totalConversion * 100).toFixed(0)}%`}
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Confirm delete modal
// ---------------------------------------------------------------------------

function ConfirmDeleteModal({
  form,
  isPending,
  onCancel,
  onConfirm,
}: {
  form: WebFormOut;
  isPending: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <Modal open onClose={onCancel} title="Удалить форму?">
      <h2 className="type-card-title text-brand-primary">
        Удалить форму?
      </h2>
      <p className="text-sm text-brand-muted mt-2">
        Форма «{form.name}» будет деактивирована — embed-код вернёт{" "}
        <span className="font-mono">410 Gone</span>, лиды перестанут
        приходить. История подач (
        <span className="font-mono">{form.submissions_count}</span>)
        сохранится для отчётности.
      </p>
      <div className="mt-5 flex items-center justify-end gap-2">
        <Button variant="ghost" onClick={onCancel} disabled={isPending}>
          Отмена
        </Button>
        <Button variant="destructive" onClick={onConfirm} disabled={isPending}>
          {isPending && <Loader2 size={13} className="animate-spin" />}
          Деактивировать
        </Button>
      </div>
    </Modal>
  );
}
