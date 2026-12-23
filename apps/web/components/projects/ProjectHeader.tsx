"use client";

import { useState } from "react";
import Link from "next/link";
import { Pencil } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { C } from "@/lib/design-system";
import { useResumeProject, useUpdateProject } from "@/lib/hooks/use-projects";
import { dateLabel, missingText, mskDate } from "@/lib/projects";
import type { ProjectOut } from "@/lib/types";
import {
  DateField,
  ErrorText,
  FIELD,
  FormActions,
  FormFields,
  TOUCH,
  TOUCH_ICON,
  useSave,
} from "./form";
import { ProjectStatusBadge } from "./ProjectList";

export type ProjectDialogName = "launch" | "convert" | "decline";

interface Props {
  project: ProjectOut;
  today: string;
  onOpen: (dialog: ProjectDialogName) => void;
}

/** Название, статус, лид, дата запуска и действия с проектом. */
export function ProjectHeader({ project: p, today, onOpen }: Props) {
  const finished = p.status === "won" || p.status === "lost";
  return (
    <header className="flex flex-col gap-4">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex min-w-0 flex-col items-start gap-2">
          <Name project={p} />
          <ProjectStatusBadge project={p} />
        </div>
        <Actions project={p} onOpen={onOpen} />
      </div>
      <div className="type-body flex flex-col gap-x-6 gap-y-2 text-brand-muted sm:flex-row sm:flex-wrap sm:items-center">
        <span className="min-w-0 [overflow-wrap:anywhere]">
          Лид:{" "}
          <Link
            href={`/leads/${p.lead_id}`}
            className={`rounded-md font-medium text-brand-primary underline underline-offset-4 coarse:inline-flex coarse:min-h-11 coarse:items-center ${C.focusRing}`}
          >
            {p.company_name}
          </Link>
        </span>
        <span>Менеджер: {p.manager_name ?? "не назначен"}</span>
        <Start project={p} today={today} />
        {finished && p.finished_at && (
          <span>Завершён {dateLabel(mskDate(p.finished_at), today)}</span>
        )}
      </div>
      {p.status === "lost" && p.lost_reason && (
        <p className="type-body text-brand-primary [overflow-wrap:anywhere]">
          Причина отказа: {p.lost_reason}
        </p>
      )}
      {p.status === "preparation" && p.missing.length > 0 && (
        <p className="type-body text-brand-muted">Не заполнено: {missingText(p.missing)}</p>
      )}
      {!p.can_manage && (
        <p className="type-caption text-brand-muted">
          Только просмотр: проект ведёт ответственный за лид
        </p>
      )}
    </header>
  );
}

function Actions({ project: p, onOpen }: Omit<Props, "today">) {
  const resume = useResumeProject(p.id);
  const { busy, error, run } = useSave();

  if (p.can_edit) {
    return (
      <div className="flex shrink-0 flex-wrap gap-2">
        {p.status === "preparation" && (
          <Button className={TOUCH} onClick={() => onOpen("launch")}>
            Пилот запущен
          </Button>
        )}
        <Button
          variant={p.status === "preparation" ? "pill" : "primary"}
          className={TOUCH}
          onClick={() => onOpen("convert")}
        >
          Перевести в сделку
        </Button>
        <Button variant="ghost" className={TOUCH} onClick={() => onOpen("decline")}>
          Отказ
        </Button>
      </div>
    );
  }
  const finished = p.status === "won" || p.status === "lost";
  if (!p.can_manage || !finished || p.lead_closed) return null;
  return (
    <div className="flex shrink-0 flex-col gap-2 lg:items-end">
      <Button
        variant="pill"
        className={`self-start lg:self-end ${TOUCH}`}
        disabled={busy}
        onClick={() => void run(() => resume.mutateAsync())}
      >
        Вернуть в работу
      </Button>
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

function Name({ project: p }: { project: ProjectOut }) {
  const update = useUpdateProject(p.id);
  const [draft, setDraft] = useState<string | null>(null);
  const { busy, error, setError, run } = useSave();

  if (draft === null) {
    return (
      <div className="type-page-title min-w-0 max-w-full text-brand-primary [overflow-wrap:anywhere]">
        {/* Строчный: карандаш стоит сразу за последним словом. */}
        <h1 className="inline">{p.name}</h1>
        {p.can_edit && (
          <Button
            variant="ghost"
            size="icon-sm"
            className={`ml-1 border-transparent align-middle ${TOUCH_ICON}`}
            aria-label="Изменить название"
            onClick={() => setDraft(p.name)}
          >
            <Pencil size={14} aria-hidden />
          </Button>
        )}
      </div>
    );
  }

  const cancel = () => {
    setDraft(null);
    setError(null);
  };
  return (
    <form
      className="flex w-full flex-col gap-2 sm:w-96"
      onSubmit={async (e) => {
        e.preventDefault();
        if (await run(() => update.mutateAsync({ name: draft }))) setDraft(null);
      }}
    >
      <h1 className="sr-only">{p.name}</h1>
      <FormFields busy={busy}>
        <input
          autoFocus
          aria-label="Название проекта"
          maxLength={200}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") cancel();
          }}
          className={FIELD}
        />
        <ErrorText>{error}</ErrorText>
        <FormActions busy={busy} onCancel={cancel} />
      </FormFields>
    </form>
  );
}

/** План до запуска, фактическая дата после. Точки хранят свои даты сами. */
function Start({ project: p, today }: { project: ProjectOut; today: string }) {
  const update = useUpdateProject(p.id);
  const planned = p.status === "preparation" || !p.started_on;
  const label = planned ? "Плановый запуск" : "Дата запуска";
  const value = planned ? p.planned_start : p.started_on;

  if (!p.can_edit) {
    if (!value) return null;
    return (
      <span>
        {label}: {dateLabel(value, today)}
      </span>
    );
  }
  return (
    <span className="flex items-center gap-2">
      {label}
      <DateField
        key={label}
        label={label}
        value={value}
        max={planned ? undefined : today}
        onSave={(date) =>
          update.mutateAsync(planned ? { planned_start: date } : { started_on: date })
        }
      />
    </span>
  );
}
