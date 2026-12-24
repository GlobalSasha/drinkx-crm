"use client";
// /automations — Sprint 2.5 G1.
//
// Workspace automation rules: trigger → condition → action. Admin/head
// curate; managers may read for visibility (the spec keeps the read
// open). Modal-based builder, table list with toggle/edit/delete +
// run-history drawer. Send/dispatch is stubbed in v1 (the action
// stages an Activity row instead of actually sending) — see
// `app/automation_builder/services._send_template_action` for the
// rationale.
import { useState } from "react";
import { Plus, Workflow } from "lucide-react";

import { pageContainerVariants } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import { Button } from "@/components/ui/Button";
import { LoadError } from "@/components/ui/LoadError";
import { LoadingState } from "@/components/ui/LoadingState";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/Empty";
import {
  useAutomations,
  useDeleteAutomation,
} from "@/lib/hooks/use-automations";
import { useMe } from "@/lib/hooks/use-me";
import type { AutomationOut } from "@/lib/types";

import { AutomationEditor } from "@/components/automations/AutomationEditor";
import { AutomationsTable } from "@/components/automations/AutomationsTable";
import { DeleteAutomationModal } from "@/components/automations/DeleteAutomationModal";
import { RunsDrawer } from "@/components/automations/RunsDrawer";

export default function AutomationsPage() {
  const me = useMe();
  const listQuery = useAutomations();
  const del = useDeleteAutomation();

  const isAdminOrHead =
    me.data?.role === "admin" || me.data?.role === "head";
  const items = listQuery.data ?? [];

  const [editing, setEditing] = useState<AutomationOut | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [runsFor, setRunsFor] = useState<AutomationOut | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AutomationOut | null>(null);

  function openCreate() {
    setEditing(null);
    setEditorOpen(true);
  }

  function openEdit(a: AutomationOut) {
    setEditing(a);
    setEditorOpen(true);
  }

  function onDelete(a: AutomationOut) {
    setDeleteTarget(a);
  }

  function confirmDelete() {
    if (!deleteTarget) return;
    del.mutate(deleteTarget.id);
    setDeleteTarget(null);
  }

  return (
    <div className={pageContainerVariants({ surface: "data" })}>
      <PageHeader
        icon={<Workflow size={20} />}
        title="Автоматизации"
        subtitle="Когда происходит событие → проверяем условие → выполняем действие."
        actions={
          isAdminOrHead && (
            <Button type="button" onClick={openCreate}>
              <Plus size={13} />
              Новая автоматизация
            </Button>
          )
        }
      />

      {listQuery.isLoading ? (
        <LoadingState />
      ) : listQuery.isLoadingError ? (
        <LoadError text="Не удалось загрузить автоматизации." onRetry={listQuery.refetch} />
      ) : items.length === 0 ? (
        <Empty>
          <EmptyHeader>
            <EmptyMedia variant="icon">
              <Workflow />
            </EmptyMedia>
            <EmptyTitle>Автоматизаций пока нет.</EmptyTitle>
            <EmptyDescription>
              Например: «когда лид перешёл в Pilot → создать задачу
              ‘связаться с ЛПР’».
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <AutomationsTable
          items={items}
          isAdminOrHead={isAdminOrHead}
          deletePending={del.isPending}
          onShowRuns={setRunsFor}
          onEdit={openEdit}
          onDelete={onDelete}
        />
      )}

      {editorOpen && (
        <AutomationEditor
          automation={editing}
          onClose={() => setEditorOpen(false)}
        />
      )}

      {runsFor && (
        <RunsDrawer
          automation={runsFor}
          onClose={() => setRunsFor(null)}
        />
      )}

      {deleteTarget && (
        <DeleteAutomationModal
          automation={deleteTarget}
          onClose={() => setDeleteTarget(null)}
          onConfirm={confirmDelete}
        />
      )}
    </div>
  );
}
