"use client";

import { useState } from "react";
import { Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import {
  useAddProjectStep,
  useDeleteProjectStep,
  useUpdateProjectStep,
} from "@/lib/hooks/use-projects";
import { projectRows, timelineRange } from "@/lib/project-timeline";
import { dateLabel } from "@/lib/projects";
import type { ProjectOut, ProjectStep, ProjectStepCreateIn } from "@/lib/types";
import {
  DateField,
  DeleteRow,
  ErrorText,
  Field,
  FIELD,
  FormActions,
  MAX_DATE,
  MIN_DATE,
  TOUCH,
  TOUCH_ICON,
  useSave,
} from "./form";
import { ProjectTimeline } from "./ProjectTimeline";

/** «Сроки»: шкала и этапы под ней. Срок и «Готово» правятся прямо в строке. */
export function StepsCard({ project, today }: { project: ProjectOut; today: string }) {
  const [adding, setAdding] = useState(false);
  const add = useAddProjectStep(project.id);
  const range = timelineRange([project], today);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Сроки</CardTitle>
        {project.can_edit && !adding && (
          <Button variant="pill" size="sm" className={TOUCH} onClick={() => setAdding(true)}>
            <Plus size={14} aria-hidden /> Этап
          </Button>
        )}
      </CardHeader>
      {adding && (
        <div className="mb-6">
          <StepForm
            saveLabel="Добавить этап"
            onSave={(body) => add.mutateAsync(body)}
            onClose={() => setAdding(false)}
          />
        </div>
      )}
      <ProjectTimeline rows={projectRows(project, range, today)} range={range} today={today} />
      {project.steps.length > 0 && (
        <ul className="mt-4 divide-y divide-brand-border border-t border-brand-border">
          {project.steps.map((step) => (
            <StepRow
              key={step.id}
              projectId={project.id}
              step={step}
              canEdit={project.can_edit}
              today={today}
            />
          ))}
        </ul>
      )}
    </Card>
  );
}

function StepRow({
  projectId,
  step,
  canEdit,
  today,
}: {
  projectId: string;
  step: ProjectStep;
  canEdit: boolean;
  today: string;
}) {
  const [editing, setEditing] = useState(false);
  const update = useUpdateProjectStep(projectId);
  const remove = useDeleteProjectStep(projectId);
  const tick = useSave();
  const removal = useSave();

  if (editing) {
    return (
      <li className="py-4 last:pb-0">
        <StepForm
          step={step}
          onSave={(body) => update.mutateAsync({ stepId: step.id, body })}
          onClose={() => setEditing(false)}
          onDelete={() => void removal.run(() => remove.mutateAsync(step.id))}
        />
        <ErrorText>{removal.error}</ErrorText>
      </li>
    );
  }

  const facts = [
    step.starts_on && `начало ${dateLabel(step.starts_on, today)}`,
    !canEdit && step.ends_on && `срок ${dateLabel(step.ends_on, today)}`,
    step.responsible,
  ].filter(Boolean);

  return (
    <li className="py-3 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-2/3 lg:basis-0">
          <p className="type-body font-medium text-brand-primary [overflow-wrap:anywhere]">
            {step.name}
          </p>
          {facts.length > 0 && (
            <p className="type-caption text-brand-muted [overflow-wrap:anywhere]">
              {facts.join(" · ")}
            </p>
          )}
          {step.overdue && <p className="type-label text-rose">Просрочен</p>}
        </div>
        {canEdit ? (
          <>
            <span className="order-1 flex items-center gap-2 lg:order-none">
              <span aria-hidden className="type-caption text-brand-muted">
                Срок
              </span>
              <DateField
                label={`Срок: ${step.name}`}
                value={step.ends_on}
                onSave={(ends_on) => update.mutateAsync({ stepId: step.id, body: { ends_on } })}
              />
            </span>
            <label className="type-body order-1 flex cursor-pointer items-center gap-2 text-brand-primary coarse:min-h-11 lg:order-none">
              <input
                type="checkbox"
                aria-label={`Готово: ${step.name}`}
                checked={tick.busy ? !step.done : step.done}
                onChange={(e) => {
                  const done = e.target.checked;
                  void tick.run(() => update.mutateAsync({ stepId: step.id, body: { done } }));
                }}
                className="h-4 w-4 accent-brand-accent"
              />
              Готово
            </label>
            <Button
              variant="ghost"
              size="icon-sm"
              className={`border-transparent ${TOUCH_ICON}`}
              aria-label={`Изменить этап: ${step.name}`}
              onClick={() => setEditing(true)}
            >
              <Pencil size={14} aria-hidden />
            </Button>
          </>
        ) : (
          step.done && <span className="type-label text-success">Готово</span>
        )}
      </div>
      <ErrorText>{tick.error}</ErrorText>
    </li>
  );
}

function StepForm({
  step,
  saveLabel,
  onSave,
  onClose,
  onDelete,
}: {
  step?: ProjectStep;
  saveLabel?: string;
  onSave: (body: ProjectStepCreateIn) => Promise<unknown>;
  onClose: () => void;
  onDelete?: () => void;
}) {
  const [draft, setDraft] = useState({
    name: step?.name ?? "",
    starts_on: step?.starts_on ?? "",
    ends_on: step?.ends_on ?? "",
    responsible: step?.responsible ?? "",
  });
  const { busy, error, run } = useSave();
  const bind = (field: keyof typeof draft) => ({
    value: draft[field],
    onChange: (e: React.ChangeEvent<HTMLInputElement>) =>
      setDraft((d) => ({ ...d, [field]: e.target.value })),
    className: FIELD,
  });

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={async (e) => {
        e.preventDefault();
        const ok = await run(() =>
          onSave({
            name: draft.name,
            starts_on: draft.starts_on || null,
            ends_on: draft.ends_on || null,
            responsible: draft.responsible,
          }),
        );
        if (ok) onClose();
      }}
    >
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Field label="Название этапа">
          <input autoFocus required maxLength={200} {...bind("name")} />
        </Field>
        <Field label="Срок">
          <input type="date" min={MIN_DATE} max={MAX_DATE} {...bind("ends_on")} />
        </Field>
        <Field label="Начало" optional>
          <input type="date" min={MIN_DATE} max={MAX_DATE} {...bind("starts_on")} />
        </Field>
        <Field label="Ответственный" optional>
          <input maxLength={200} {...bind("responsible")} />
        </Field>
      </div>
      <ErrorText>{error}</ErrorText>
      <FormActions busy={busy} onCancel={onClose} saveLabel={saveLabel}>
        {onDelete && <DeleteRow prompt="Удалить этап?" onConfirm={onDelete} />}
      </FormActions>
    </form>
  );
}
