"use client";

import { Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ChartGantt } from "lucide-react";
import { ProjectList, ProjectSignals } from "@/components/projects/ProjectList";
import { ProjectTimeline } from "@/components/projects/ProjectTimeline";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyMedia,
  EmptyTitle,
} from "@/components/ui/Empty";
import { LoadingState } from "@/components/ui/LoadingState";
import { PageContainer } from "@/components/ui/PageContainer";
import { PageHeader } from "@/components/ui/PageHeader";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import { UserSelect } from "@/components/ui/UserSelect";
import { activeUsers } from "@/lib/active-users";
import { useDesktop } from "@/lib/hooks/use-desktop";
import { useMe } from "@/lib/hooks/use-me";
import { useProjects } from "@/lib/hooks/use-projects";
import { useUsers } from "@/lib/hooks/use-users";
import { overviewRow, timelineRange } from "@/lib/project-timeline";
import { mskDate } from "@/lib/projects";
import type { ProjectBrief, UserListItemOut } from "@/lib/types";

type Tab = "active" | "finished";

export default function ProjectsPage() {
  return (
    <Suspense fallback={null}>
      <Projects />
    </Suspense>
  );
}

function Projects() {
  // Вкладка, вид и менеджер живут в адресе: «назад» из проекта возвращает
  // туда же. replaceState, а не router.replace — как в /map: без запроса
  // к серверу, useSearchParams Next обновляет сам.
  const params = useSearchParams();
  const setParam = (name: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value) next.set(name, value);
    else next.delete(name);
    const qs = next.toString();
    window.history.replaceState(null, "", qs ? `/projects?${qs}` : "/projects");
  };

  const { data: me } = useMe();
  const isLead = me?.role === "admin" || me?.role === "head";
  const tab: Tab = params.get("tab") === "finished" ? "finished" : "active";
  const view = params.get("view") === "list" ? "list" : "timeline";
  const desktop = useDesktop();

  // Менеджер из адреса действует, только если он есть в списке сотрудников:
  // ссылка могла устареть. Пока это неизвестно, список не запрашиваем.
  const users = useUsers();
  const staff = activeUsers(users.data?.items);
  const wanted = params.get("manager");
  const managerId = isLead && staff.some((u) => u.id === wanted) ? wanted : null;
  const filterKnown = !wanted || (!!me && (!isLead || !users.isPending));
  const projects = useProjects(tab, managerId ?? undefined, filterKnown);
  const staleFilter = !!wanted && !managerId && !!me && (!isLead || !!users.data);
  useEffect(() => {
    if (staleFilter) setParam("manager", null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [staleFilter]);

  return (
    <PageContainer>
      <PageHeader
        icon={<ChartGantt size={20} />}
        title="Проекты"
        actions={
          <div className="hidden md:block coarse:[&_button]:h-11">
            <SegmentedControl
              ariaLabel="Вид"
              options={[
                { value: "timeline", label: "Шкала" },
                { value: "list", label: "Список" },
              ]}
              value={view}
              onChange={(v) => setParam("view", v === "list" ? v : null)}
            />
          </div>
        }
      />
      <Tabs value={tab} onValueChange={(v) => setParam("tab", v === "finished" ? v : null)}>
        <TabsList className="mb-4">
          <TabsTrigger value="active" className="coarse:h-11">В работе</TabsTrigger>
          <TabsTrigger value="finished" className="coarse:h-11">Завершённые</TabsTrigger>
        </TabsList>
        {isLead && (
          <ManagerFilter
            value={managerId}
            onChange={(id) => setParam("manager", id)}
            users={staff}
            meId={me?.id}
          />
        )}
        <TabsContent value={tab}>
          {projects.data ? (
            projects.data.items.length === 0 ? (
              <NoProjects tab={tab} filtered={!!managerId} />
            ) : desktop && view === "timeline" ? (
              <Overview projects={projects.data.items} showManager={isLead} />
            ) : (
              <ProjectList
                projects={projects.data.items}
                today={mskDate()}
                showManager={isLead}
              />
            )
          ) : projects.isError ? (
            <Card role="alert">
              <p className="type-body text-brand-muted">Не удалось загрузить проекты.</p>
              <Button variant="pill" className="mt-3 coarse:h-11" onClick={() => projects.refetch()}>
                Повторить
              </Button>
            </Card>
          ) : (
            <LoadingState label="Загружаем проекты…" />
          )}
        </TabsContent>
      </Tabs>
    </PageContainer>
  );
}

function ManagerFilter({
  value,
  onChange,
  users,
  meId,
}: {
  value: string | null;
  onChange: (id: string | null) => void;
  users: UserListItemOut[];
  meId?: string;
}) {
  return (
    <div className="mb-4 sm:w-64">
      <UserSelect
        aria-label="Менеджер"
        value={value}
        onChange={onChange}
        users={users}
        meId={meId}
        allowEmpty
        emptyLabel="Все менеджеры"
        className="coarse:h-11"
      />
    </div>
  );
}

function Overview({ projects, showManager }: { projects: ProjectBrief[]; showManager: boolean }) {
  const router = useRouter();
  const today = mskDate();
  const range = timelineRange(projects, today);
  const byId = new Map(projects.map((p) => [p.id, p]));
  return (
    <Card>
      <ProjectTimeline
        rows={projects.map((p) => overviewRow(p, range, today))}
        range={range}
        today={today}
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        onRowClick={(id) => router.push(`/projects/${id}` as any)}
        details={(row) => (
          <ProjectSignals
            project={byId.get(row.id)!}
            today={today}
            showManager={showManager}
            note={row.note}
          />
        )}
      />
    </Card>
  );
}

function NoProjects({ tab, filtered }: { tab: Tab; filtered: boolean }) {
  const finished = tab === "finished";
  const title = filtered
    ? `У этого менеджера нет ${finished ? "завершённых проектов" : "проектов в работе"}`
    : finished
      ? "Завершённых проектов пока нет"
      : "Проектов пока нет";
  const hint = finished
    ? "Здесь будут проекты с итогом «Успешно» или «Отказ»"
    : "Проект создаётся из карточки лида";
  return (
    <Empty>
      <EmptyHeader>
        <EmptyMedia variant="icon">
          <ChartGantt />
        </EmptyMedia>
        <EmptyTitle>{title}</EmptyTitle>
        {!filtered && <EmptyDescription>{hint}</EmptyDescription>}
      </EmptyHeader>
    </Empty>
  );
}
