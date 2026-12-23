import Link from "next/link";
import { cn } from "@/lib/cn";
import { dateLabel, overdueText, statusLabel } from "@/lib/projects";
import type { ProjectBrief, ProjectStatus } from "@/lib/types";
import { Badge, type BadgeProps } from "@/components/ui/Badge";

const STATUS_VARIANT: Record<ProjectStatus, BadgeProps["variant"]> = {
  preparation: "neutral",
  running: "outline",
  won: "success",
  lost: "rose",
};

export function ProjectStatusBadge({ project }: { project: Pick<ProjectBrief, "status" | "day"> }) {
  return <Badge variant={STATUS_VARIANT[project.status]}>{statusLabel(project)}</Badge>;
}

interface SignalsProps {
  project: ProjectBrief;
  /** Сегодня по Москве, YYYY-MM-DD. */
  today: string;
  /** Имя менеджера нужно только тем, кто видит чужие проекты. */
  showManager: boolean;
}

/** Название проекта, если менеджер его менял: компания уже стоит в строке. */
function customName({ name, company_name }: ProjectBrief): string | null {
  return name === `Пилот · ${company_name}` ? null : name;
}

function Status({ project: p, today }: Omit<SignalsProps, "showManager">) {
  return (
    <span className="flex flex-col items-start gap-1">
      <ProjectStatusBadge project={p} />
      {p.status === "preparation" && p.planned_start && (
        <span className="type-caption text-brand-muted">
          Запуск: {dateLabel(p.planned_start, today)}
        </span>
      )}
    </span>
  );
}

function Deadline({ project: p, today }: Omit<SignalsProps, "showManager">) {
  if (!p.next_step) return null;
  return (
    <span className="type-caption block text-brand-muted-strong [overflow-wrap:anywhere]">
      Срок: {p.next_step.name}, {dateLabel(p.next_step.ends_on, today)}
    </span>
  );
}

/** Что требует внимания. `note` — просрочка или другая подпись строки словами. */
function Attention({ project: p, note }: { project: ProjectBrief; note?: string | null }) {
  return (
    <>
      {note && (
        <span className={p.overdue_steps > 0 ? "type-label text-rose" : "type-caption text-brand-muted"}>
          {note}
        </span>
      )}
      {p.problems.map(({ point, problem }, i) => (
        <span key={i} className="type-caption text-rose [overflow-wrap:anywhere]">
          {point}: {problem}
        </span>
      ))}
      {p.no_dates && <span className="type-label text-warning">Нет сроков</span>}
    </>
  );
}

/** Те же сведения столбиком — под названием строки на общей шкале. */
export function ProjectSignals({
  project,
  today,
  showManager,
  note,
}: SignalsProps & { note?: string }) {
  const name = customName(project);
  return (
    <>
      {name && <span className="type-caption truncate text-brand-muted" title={name}>{name}</span>}
      <Status project={project} today={today} />
      <Deadline project={project} today={today} />
      <Attention project={project} note={note} />
      {showManager && project.manager_name && (
        <span className="type-caption truncate text-brand-muted">{project.manager_name}</span>
      )}
    </>
  );
}

/** Список проектов: строка целиком — ссылка на проект. Порядок — серверный. */
export function ProjectList({
  projects,
  today,
  showManager,
}: Omit<SignalsProps, "project"> & { projects: ProjectBrief[] }) {
  return (
    <ul className="divide-y divide-brand-border rounded-card border border-brand-border bg-white">
      {projects.map((p) => {
        const name = customName(p);
        return (
          <li key={p.id} className="group">
            <Link
              href={`/projects/${p.id}`}
              className={cn(
                "grid gap-2 px-4 py-4 transition-colors hover:bg-brand-bg sm:px-6 xl:items-baseline xl:gap-4",
                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-accent",
                "group-first:rounded-t-card group-last:rounded-b-card",
                showManager ? "xl:grid-cols-5" : "xl:grid-cols-4",
              )}
            >
              <span className="flex min-w-0 flex-col gap-1">
                <span className="type-body font-medium text-brand-primary [overflow-wrap:anywhere]">
                  {p.company_name}
                </span>
                {name && (
                  <span className="type-caption text-brand-muted [overflow-wrap:anywhere]">{name}</span>
                )}
              </span>
              <Status project={p} today={today} />
              <span className="min-w-0 empty:hidden xl:empty:block">
                <Deadline project={p} today={today} />
              </span>
              <span className="flex min-w-0 flex-col gap-1 empty:hidden xl:empty:flex">
                <Attention project={p} note={overdueText(p.overdue_steps)} />
              </span>
              {showManager && (
                <span className="type-caption min-w-0 text-brand-muted empty:hidden">
                  {p.manager_name}
                </span>
              )}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
