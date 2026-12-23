"use client";

import { useUpdateProject } from "@/lib/hooks/use-projects";
import type { ProjectOut } from "@/lib/types";
import { EditableListCard } from "./EditableListCard";
import { Field, FIELD } from "./form";

/** Критерии успеха: обычный текст, без расчётов. */
export function CriteriaCard({ project }: { project: ProjectOut }) {
  const update = useUpdateProject(project.id);
  return (
    <EditableListCard
      title="Критерии успеха"
      what="критерии успеха"
      addLabel="Ещё критерий"
      empty={
        project.can_edit
          ? "По чему клиент поймёт, что пилот удался (необязательно)"
          : "Критерии не указаны"
      }
      items={project.criteria}
      canEdit={project.can_edit}
      blank={{ name: "", target: "", fact: "", source: "" }}
      renderItem={(c) => (
        <>
          <span className="block font-medium">{c.name}</span>
          {(c.target || c.fact) && (
            <span className="block">
              {[c.target && `Цель: ${c.target}`, c.fact && `Факт: ${c.fact}`]
                .filter(Boolean)
                .join(" · ")}
            </span>
          )}
          {c.source && <span className="type-caption block text-brand-muted">{c.source}</span>}
        </>
      )}
      renderFields={({ draft, update: set, autoFocus }) => (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Показатель">
            <input
              autoFocus={autoFocus}
              maxLength={200}
              placeholder="Чашек в день"
              value={draft.name ?? ""}
              onChange={(e) => set({ name: e.target.value })}
              className={FIELD}
            />
          </Field>
          <Field label="Цель" optional>
            <input
              maxLength={500}
              placeholder="Не меньше 80"
              value={draft.target ?? ""}
              onChange={(e) => set({ target: e.target.value })}
              className={FIELD}
            />
          </Field>
          <Field label="Факт" optional>
            <input
              maxLength={500}
              value={draft.fact ?? ""}
              onChange={(e) => set({ fact: e.target.value })}
              className={FIELD}
            />
          </Field>
          <Field label="Откуда цифры, за какой период" optional>
            <input
              maxLength={500}
              value={draft.source ?? ""}
              onChange={(e) => set({ source: e.target.value })}
              className={FIELD}
            />
          </Field>
        </div>
      )}
      onSave={(criteria) => update.mutateAsync({ criteria })}
    />
  );
}
