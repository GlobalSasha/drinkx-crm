"use client";

import { useId } from "react";
import { equipmentNames } from "@/components/lead-card/DealItemsEditor";
import { cn } from "@/lib/cn";
import { useProducts } from "@/lib/hooks/use-products";
import { useUpdateProject } from "@/lib/hooks/use-projects";
import type { ProjectOut } from "@/lib/types";
import { EditableListCard } from "./EditableListCard";
import { FIELD } from "./form";

/** Оборудование пилота. С позициями сделки в лиде не связано. */
export function EquipmentCard({ project }: { project: ProjectOut }) {
  const update = useUpdateProject(project.id);
  const { data: products } = useProducts();
  const listId = useId();
  return (
    <>
      <EditableListCard
        title="Оборудование"
        what="оборудование"
        addLabel="Ещё позиция"
        empty="Что ставим на пилот — пока не указано"
        items={project.equipment}
        canEdit={project.can_edit}
        blank={{ equipment: "", quantity: 1 }}
        renderItem={(it) => (
          <span className="tabular-nums">
            {it.equipment} × {it.quantity}
          </span>
        )}
        renderFields={({ draft, update: set, number, autoFocus }) => (
          <div className="flex items-center gap-2">
            <input
              aria-label={`Оборудование, строка ${number}`}
              autoFocus={autoFocus}
              list={listId}
              maxLength={50}
              placeholder="S400"
              value={draft.equipment ?? ""}
              onChange={(e) => set({ equipment: e.target.value })}
              className={FIELD}
            />
            <span className="type-caption shrink-0 text-brand-muted">×</span>
            <input
              aria-label={`Количество, строка ${number}`}
              type="number"
              inputMode="numeric"
              min={1}
              step={1}
              value={draft.quantity ?? ""}
              onChange={(e) =>
                set({ quantity: e.target.value === "" ? null : Number(e.target.value) })
              }
              className={cn(FIELD, "w-24 shrink-0 tabular-nums")}
            />
          </div>
        )}
        onSave={(equipment) => update.mutateAsync({ equipment })}
      />
      <datalist id={listId}>
        {equipmentNames(products).map((name) => (
          <option key={name} value={name} />
        ))}
      </datalist>
    </>
  );
}
