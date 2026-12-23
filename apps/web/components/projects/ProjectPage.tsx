"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChartGantt, ChevronLeft } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/Empty";
import { InlineConfirm } from "@/components/ui/InlineConfirm";
import { LoadingState } from "@/components/ui/LoadingState";
import { PageContainer } from "@/components/ui/PageContainer";
import { C } from "@/lib/design-system";
import { useMe } from "@/lib/hooks/use-me";
import { useDeleteProject, useProject } from "@/lib/hooks/use-projects";
import { mskDate } from "@/lib/projects";
import type { ProjectOut } from "@/lib/types";
import { ConvertModal } from "./ConvertModal";
import { CriteriaCard } from "./CriteriaCard";
import { DeclineModal } from "./DeclineModal";
import { DocumentsLinksCard } from "./DocumentsLinksCard";
import { EquipmentCard } from "./EquipmentCard";
import { ErrorText, TOUCH, useSave } from "./form";
import { LaunchModal } from "./LaunchModal";
import { PeopleCard } from "./PeopleCard";
import { PointsCard } from "./PointsCard";
import { ProjectHeader, type ProjectDialogName } from "./ProjectHeader";
import { StepsCard } from "./StepsCard";

export function ProjectPage({ projectId }: { projectId: string }) {
  const router = useRouter();
  const [deleted, setDeleted] = useState(false);
  // Удалённый проект больше не запрашиваем: до перехода мелькнуло бы «не найден».
  const { data: project, error, refetch } = useProject(deleted ? "" : projectId);

  function onDeleted() {
    setDeleted(true);
    // replace: «назад» не должен вести на удалённый проект.
    router.replace("/projects");
  }

  return (
    <PageContainer surface="detail">
      <Link
        href="/projects"
        className={`type-label mb-4 inline-flex items-center gap-1 rounded-full text-brand-muted transition-colors hover:text-brand-primary coarse:min-h-11 ${C.focusRing}`}
      >
        <ChevronLeft size={16} aria-hidden /> Проекты
      </Link>
      {/* 422 — в адресе не номер проекта. */}
      {error?.status === 404 || error?.status === 422 ? (
        <NotFound />
      ) : project ? (
        <Content project={project} onDeleted={onDeleted} />
      ) : error ? (
        <Card role="alert">
          <p className="type-body text-brand-muted">Не удалось загрузить проект.</p>
          <Button variant="pill" className="mt-3 coarse:h-11" onClick={() => refetch()}>
            Повторить
          </Button>
        </Card>
      ) : (
        <LoadingState label={deleted ? undefined : "Загружаем проект…"} />
      )}
    </PageContainer>
  );
}

const COLUMN = "contents lg:flex lg:min-w-0 lg:flex-1 lg:flex-col lg:gap-6";

function Content({ project, onDeleted }: { project: ProjectOut; onDeleted: () => void }) {
  const today = mskDate();
  const [dialog, setDialog] = useState<ProjectDialogName | null>(null);
  const close = useCallback(() => setDialog(null), []);

  return (
    <div className="flex flex-col gap-4 sm:gap-6">
      <ProjectHeader project={project} today={today} onOpen={setDialog} />
      <StepsCard project={project} today={today} />
      {/* Две независимые колонки без пустот между карточками разной высоты;
          на узком экране `order` возвращает порядок описания. */}
      <div className="flex flex-col gap-4 sm:gap-6 lg:flex-row lg:items-start">
        <div className={COLUMN}>
          <div className="order-1">
            <EquipmentCard project={project} />
          </div>
          <div className="order-3">
            <PeopleCard project={project} />
          </div>
          <div className="order-5">
            <DocumentsLinksCard project={project} />
          </div>
        </div>
        <div className={COLUMN}>
          <div className="order-2">
            <PointsCard project={project} today={today} />
          </div>
          <div className="order-4">
            <CriteriaCard project={project} />
          </div>
        </div>
      </div>
      <DeleteProject project={project} onDeleted={onDeleted} />
      {dialog === "launch" && <LaunchModal project={project} onClose={close} />}
      {dialog === "convert" && <ConvertModal project={project} onClose={close} />}
      {dialog === "decline" && <DeclineModal project={project} onClose={close} />}
    </div>
  );
}

/** Правило сервера: подготовку удаляет ответственный, остальное — руководство. */
function DeleteProject({ project, onDeleted }: { project: ProjectOut; onDeleted: () => void }) {
  const { data: me } = useMe();
  const remove = useDeleteProject();
  const { busy, error, run } = useSave();
  const isHead = me?.role === "admin" || me?.role === "head";
  if (!(project.status === "preparation" ? project.can_manage : isHead)) return null;

  async function confirm() {
    const ok = await run(() =>
      remove.mutateAsync({ projectId: project.id, leadId: project.lead_id }),
    );
    if (ok) onDeleted();
  }

  return (
    <div className="flex flex-col items-start gap-2">
      <InlineConfirm
        prompt="Удалить проект насовсем? Лид останется."
        confirmLabel="Да, удалить"
        onConfirm={confirm}
        destructive
        busy={busy}
        className="flex-wrap coarse:[&_button]:min-h-11 coarse:[&_button]:px-4"
      >
        {(ask) => (
          <Button variant="ghost" size="sm" className={TOUCH} onClick={ask}>
            Удалить проект
          </Button>
        )}
      </InlineConfirm>
      <ErrorText>{error}</ErrorText>
    </div>
  );
}

function NotFound() {
  return (
    <Empty>
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <ChartGantt />
        </EmptyMedia>
        <EmptyTitle>Проект не найден</EmptyTitle>
        <EmptyDescription>Его удалили или у вас нет доступа к этому лиду</EmptyDescription>
      </EmptyHeader>
      <EmptyContent>
        <Button asChild variant="pill" className={TOUCH}>
          <Link href="/projects">Все проекты</Link>
        </Button>
      </EmptyContent>
    </Empty>
  );
}
