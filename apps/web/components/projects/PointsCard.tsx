"use client";

import { useState } from "react";
import { Pencil } from "lucide-react";
import { Badge, type BadgeProps } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import {
  useAddProjectPoint,
  useDeleteProjectPoint,
  useUpdateProjectPoint,
} from "@/lib/hooks/use-projects";
import { dateLabel } from "@/lib/projects";
import type {
  ProjectOut,
  ProjectPoint,
  ProjectPointPatchIn,
  ProjectPointStatus,
} from "@/lib/types";
import {
  changedFields,
  DeleteRow,
  ErrorText,
  Field,
  FIELD,
  FormActions,
  FormFields,
  MAX_DATE,
  MIN_DATE,
  Select,
  TEXTAREA,
  TOUCH,
  TOUCH_ICON,
  useSave,
} from "./form";

const STATUS: Record<ProjectPointStatus, { label: string; variant: BadgeProps["variant"] }> = {
  preparing: { label: "Готовится", variant: "neutral" },
  problem: { label: "Есть проблема", variant: "rose" },
  ready: { label: "Готова", variant: "outline" },
  working: { label: "Работает", variant: "success" },
  stopped: { label: "Остановлена", variant: "warning" },
};
const STATUS_OPTIONS = Object.entries(STATUS).map(([value, { label }]) => (
  <option key={value} value={value}>
    {label}
  </option>
));

/** «Точки»: статус меняется прямо в строке, остальное — по карандашу. */
export function PointsCard({ project, today }: { project: ProjectOut; today: string }) {
  const [adding, setAdding] = useState(false);
  const { points } = project;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Точки{points.length > 0 && ` (${points.length})`}</CardTitle>
        {project.can_edit && !adding && (
          <Button
            variant="pill"
            size="sm"
            className={TOUCH}
            aria-label="Добавить точку"
            onClick={() => setAdding(true)}
          >
            Добавить
          </Button>
        )}
      </CardHeader>
      {adding && <NewPoint projectId={project.id} onClose={() => setAdding(false)} />}
      {points.length === 0 && !adding && (
        <p className="type-body text-brand-muted">Где стоит оборудование — пока не указано</p>
      )}
      {points.length > 0 && (
        <ul className="divide-y divide-brand-border">
          {points.map((point) => (
            <PointRow
              key={point.id}
              projectId={project.id}
              point={point}
              canEdit={project.can_edit}
              today={today}
            />
          ))}
        </ul>
      )}
    </Card>
  );
}

/** Остаётся открытой: точки обычно вносят несколько подряд. */
function NewPoint({ projectId, onClose }: { projectId: string; onClose: () => void }) {
  const add = useAddProjectPoint(projectId);
  const [name, setName] = useState("");
  const { busy, error, run } = useSave();
  return (
    <form
      className="mb-4 flex flex-col gap-3 last:mb-0"
      onSubmit={async (e) => {
        e.preventDefault();
        if (await run(() => add.mutateAsync({ name }))) setName("");
      }}
    >
      <FormFields busy={busy}>
        <Field label="Название или адрес">
          <input
            autoFocus
            required
            maxLength={200}
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={FIELD}
          />
        </Field>
        <ErrorText>{error}</ErrorText>
        <FormActions
          busy={busy}
          onCancel={onClose}
          saveLabel="Добавить точку"
          cancelLabel="Закрыть"
        />
      </FormFields>
    </form>
  );
}

function PointRow({
  projectId,
  point,
  canEdit,
  today,
}: {
  projectId: string;
  point: ProjectPoint;
  canEdit: boolean;
  today: string;
}) {
  // Статус, с которым открыли форму; null — форма закрыта.
  const [editing, setEditing] = useState<ProjectPointStatus | null>(null);
  const update = useUpdateProjectPoint(projectId);
  const { busy, error, setError, run } = useSave();

  if (editing) {
    return (
      <li className="py-4 first:pt-0 last:pb-0">
        <PointForm
          projectId={projectId}
          point={point}
          status={editing}
          refusal={error}
          onClose={() => {
            setError(null);
            setEditing(null);
          }}
        />
      </li>
    );
  }

  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
        <div className="min-w-0 basis-full sm:flex-1 sm:basis-0">
          <p className="type-body font-medium text-brand-primary [overflow-wrap:anywhere]">
            {point.name}
          </p>
          {point.problem && (
            <p className="type-caption text-rose [overflow-wrap:anywhere]">
              Что мешает: {point.problem}
            </p>
          )}
          {point.started_on && (
            <p className="type-caption text-brand-muted">
              Запуск: {dateLabel(point.started_on, today)}
            </p>
          )}
          {point.note && (
            <p className="type-caption whitespace-pre-line text-brand-muted [overflow-wrap:anywhere]">
              {point.note}
            </p>
          )}
        </div>
        {canEdit ? (
          <>
            <Select
              aria-label={`Статус: ${point.name}`}
              value={point.status}
              disabled={busy}
              onChange={(e) => {
                const status = e.target.value as ProjectPointStatus;
                // У проблемы обязателен текст — его спросит форма.
                if (status === "problem") setEditing(status);
                else void run(() => update.mutateAsync({ pointId: point.id, body: { status } }));
              }}
              className="flex-1 sm:w-40 sm:flex-none"
            >
              {STATUS_OPTIONS}
            </Select>
            <Button
              variant="ghost"
              size="icon-sm"
              className={`border-transparent ${TOUCH_ICON}`}
              aria-label={`Изменить точку: ${point.name}`}
              disabled={busy}
              onClick={() => setEditing(point.status)}
            >
              <Pencil size={14} aria-hidden />
            </Button>
          </>
        ) : (
          <Badge variant={STATUS[point.status].variant}>{STATUS[point.status].label}</Badge>
        )}
      </div>
      <ErrorText>{error}</ErrorText>
    </li>
  );
}

function PointForm({
  projectId,
  point,
  status,
  refusal,
  onClose,
}: {
  projectId: string;
  point: ProjectPoint;
  status: ProjectPointStatus;
  refusal: string | null;
  onClose: () => void;
}) {
  const update = useUpdateProjectPoint(projectId);
  const remove = useDeleteProjectPoint(projectId);
  const [opened] = useState({
    name: point.name,
    status: point.status,
    problem: point.problem ?? "",
    started_on: point.started_on ?? "",
    note: point.note ?? "",
  });
  const [draft, setDraft] = useState({ ...opened, status });
  const { busy, error, setError, run } = useSave(refusal);
  const bind = (field: keyof typeof draft) => ({
    value: draft[field],
    onChange: (
      e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>,
    ) => {
      setDraft((d) => ({ ...d, [field]: e.target.value }));
      setError(null);
    },
  });
  const problem = draft.status === "problem";

  async function save() {
    if (problem && !draft.problem.trim()) return setError("Напишите, что мешает");
    const { problem: text, started_on, ...changed } = changedFields(draft, opened);
    const body: ProjectPointPatchIn = {
      ...changed,
      ...(started_on !== undefined && { started_on: started_on || null }),
      // Текст живёт только вместе со статусом «Есть проблема».
      ...(problem &&
        (changed.status || text !== undefined) && {
          status: draft.status,
          problem: draft.problem,
        }),
    };
    if (Object.keys(body).length === 0) return onClose();
    if (await run(() => update.mutateAsync({ pointId: point.id, body }))) onClose();
  }

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <FormFields busy={busy}>
        <Field label="Название или адрес">
          <input required maxLength={200} {...bind("name")} className={FIELD} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Статус">
            <Select {...bind("status")}>{STATUS_OPTIONS}</Select>
          </Field>
          <Field label="Дата запуска" optional>
            <input
              type="date"
              min={MIN_DATE}
              max={MAX_DATE}
              {...bind("started_on")}
              className={FIELD}
            />
          </Field>
        </div>
        {problem && (
          <Field label="Что мешает">
            <textarea
              autoFocus
              rows={2}
              maxLength={500}
              {...bind("problem")}
              className={TEXTAREA}
            />
          </Field>
        )}
        <Field label="Заметка" optional>
          <textarea rows={2} maxLength={5000} {...bind("note")} className={TEXTAREA} />
        </Field>
        <ErrorText>{error}</ErrorText>
        <FormActions busy={busy} onCancel={onClose}>
          <DeleteRow
            prompt="Удалить точку?"
            busy={busy}
            onConfirm={async () => void (await run(() => remove.mutateAsync(point.id)))}
          />
        </FormActions>
      </FormFields>
    </form>
  );
}
