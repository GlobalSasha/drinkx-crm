"use client";

import { createContext, useContext } from "react";
import Link from "next/link";
import { cn } from "@/lib/cn";
import { C } from "@/lib/design-system";
import { markLabel } from "@/lib/projects";
import type { ProjectMark } from "@/lib/types";

/** Метки проектов для воронки: один запрос на страницу, карточка берёт свою
 *  отсюда — по той же причине, что и метку дубля (`DuplicateMarks`). */
const ProjectMarksContext = createContext<Readonly<Record<string, ProjectMark>>>({});

export const ProjectMarksProvider = ProjectMarksContext.Provider;

export function useProjectMark(leadId: string): ProjectMark | undefined {
  return useContext(ProjectMarksContext)[leadId];
}

const CHIP =
  "inline-block rounded bg-brand-panel px-1.5 text-xs font-semibold leading-4 text-brand-muted-strong";

export function ProjectChip({ mark }: { mark: ProjectMark }) {
  return <span className={cn(CHIP, "shrink-0 whitespace-nowrap")}>{markLabel(mark)}</span>;
}

/** Метка-ссылка для доски: сама карточка вокруг неё открывает лид. */
export function ProjectChipLink({ mark }: { mark: ProjectMark }) {
  return (
    <Link
      href={`/projects/${mark.project_id}`}
      title={`${markLabel(mark)}. Открыть проект`}
      // Иначе браузер потащит ссылку вместо карточки.
      draggable={false}
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}
      className={cn(CHIP, "min-w-0 truncate transition-colors hover:bg-brand-border", C.focusRing)}
    >
      {markLabel(mark)}
    </Link>
  );
}
