"use client";

import Link from "next/link";
import { Button } from "@/components/ui/Button";
import { C } from "@/lib/design-system";
import { useLeadProjects, useResumeProject } from "@/lib/hooks/use-projects";
import { dateLabel, isUnfinished, mskDate, overdueText, statusLabel } from "@/lib/projects";
import type { ProjectBrief } from "@/lib/types";
import { ErrorText, TOUCH, useSave } from "./form";
import { ProjectStatusBadge } from "./ProjectList";

interface Props {
  leadId: string;
  /** Менять лид может ответственный и руководство; участник только смотрит. */
  canManage: boolean;
  leadClosed: boolean;
}

/** Проект лида под шапкой карточки. Завершённые — тихой строкой со ссылками. */
export function ProjectStrip({ leadId, canManage, leadClosed }: Props) {
  const { data: projects, isError, isFetching, refetch } = useLeadProjects(leadId, true);

  if (!projects) {
    if (!isError) return null;
    return (
      <div role="alert" className="mb-4 flex flex-wrap items-center gap-3 type-caption text-brand-muted">
        Не удалось загрузить проекты лида
        <Button
          variant="ghost"
          size="sm"
          className={TOUCH}
          disabled={isFetching}
          onClick={() => void refetch()}
        >
          Повторить
        </Button>
      </div>
    );
  }
  if (projects.length === 0) return null;

  const live = projects.find(isUnfinished);
  const finished = projects
    .filter((p) => !isUnfinished(p))
    .sort((a, b) => (b.finished_at ?? "").localeCompare(a.finished_at ?? ""));
  return (
    <section
      aria-label="Проект"
      className="mb-4 flex flex-col gap-3 rounded-card border border-brand-border bg-white px-6 py-4"
    >
      {live && <Live project={live} />}
      {finished.length > 0 && (
        <Finished projects={finished} canResume={canManage && !leadClosed && !live} />
      )}
    </section>
  );
}

function Live({ project: p }: { project: ProjectBrief }) {
  const today = mskDate();
  const overdue = overdueText(p.overdue_steps);
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2 type-body text-brand-primary">
        <span className="flex items-center gap-2">
          <span className="type-label text-brand-muted">Проект</span>
          <ProjectStatusBadge project={p} />
        </span>
        {p.status === "preparation" && p.planned_start && (
          <span>Запуск: {dateLabel(p.planned_start, today)}</span>
        )}
        {p.next_step && (
          <span className="min-w-0 [overflow-wrap:anywhere]">
            Срок: {p.next_step.name}, {dateLabel(p.next_step.ends_on, today)}
          </span>
        )}
        {overdue && <span className="type-label text-rose">{overdue}</span>}
      </div>
      <Button asChild variant="pill" size="sm" className={`shrink-0 self-start sm:self-auto ${TOUCH}`}>
        <Link href={`/projects/${p.id}`}>Открыть проект</Link>
      </Button>
    </div>
  );
}

function Finished({ projects, canResume }: { projects: ProjectBrief[]; canResume: boolean }) {
  const [latest] = projects;
  const resume = useResumeProject(latest.id, latest.lead_id);
  const { busy, error, run } = useSave();
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-4 gap-y-1 type-caption text-brand-muted">
          <span>{projects.length === 1 ? "Завершённый проект:" : "Завершённые проекты:"}</span>
          {projects.map((p) => (
            <span key={p.id} className="min-w-0 [overflow-wrap:anywhere]">
              <Link
                href={`/projects/${p.id}`}
                className={`rounded-md text-brand-primary underline underline-offset-4 coarse:inline-flex coarse:min-h-11 coarse:items-center ${C.focusRing}`}
              >
                {p.name}
              </Link>{" "}
              · {statusLabel(p)}
            </span>
          ))}
        </div>
        {canResume && (
          <Button
            variant="ghost"
            size="sm"
            className={`shrink-0 self-start sm:self-auto ${TOUCH}`}
            disabled={busy}
            title={projects.length > 1 ? `Вернуть в работу «${latest.name}»` : undefined}
            onClick={() => void run(() => resume.mutateAsync())}
          >
            Вернуть в работу
          </Button>
        )}
      </div>
      <ErrorText>{error}</ErrorText>
    </div>
  );
}
