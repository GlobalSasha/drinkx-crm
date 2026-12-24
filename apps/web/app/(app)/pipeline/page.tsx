"use client";
import { Suspense, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Flame, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { PipelineHeader } from "@/components/pipeline/PipelineHeader";
import { PipelineBoard } from "@/components/pipeline/PipelineBoard";
import { PipelineList } from "@/components/pipeline/PipelineList";
import { SprintModal } from "@/components/pipeline/SprintModal";
import { CreateLeadModal } from "@/components/pipeline/CreateLeadModal";
import { DuplicateMarksProvider } from "@/components/pipeline/DuplicateMarks";
import { ProjectMarksProvider } from "@/components/projects/ProjectMarks";
import { DuplicatesBanner } from "@/components/pipeline/DuplicatesBanner";
import { DuplicatesReviewModal } from "@/components/pipeline/DuplicatesReviewModal";
import { useDuplicatePairs } from "@/lib/hooks/use-lead-duplicates";
import { clientGroupCount, duplicateMarks, pairsInView } from "@/lib/duplicate-marks";
import {
  OwnerScopeDropdown,
  PARTICIPATING_SCOPE,
} from "@/components/pipeline/OwnerScopeDropdown";
import { usePipelines } from "@/lib/hooks/use-pipelines";
import { useAllLeads } from "@/lib/hooks/use-leads";
import { useProjectMarks } from "@/lib/hooks/use-projects";
import { useMe } from "@/lib/hooks/use-me";
import { useUsers } from "@/lib/hooks/use-users";
import { activeUsers } from "@/lib/active-users";
import { useDebouncedValue } from "@/lib/hooks/use-search";
import { usePipelineStore } from "@/lib/store/pipeline-store";
import { matchesRotting, parseRottingFilter } from "@/lib/rotting";

const SEARCH_DEBOUNCE_MS = 250;
const NO_MARKS = {};

export default function PipelinePage() {
  // `useSearchParams` (deep-link `?stage=…` / `?filter=…` reader)
  // requires a Suspense boundary to keep the page out of the static
  // rendering bail-out path during `next build`.
  return (
    <Suspense fallback={null}>
      <PipelinePageInner />
    </Suspense>
  );
}

function PipelinePageInner() {
  const { filters, selectedPipelineId, setSelectedPipeline } = usePipelineStore();
  const searchParams = useSearchParams();
  const stageParam = searchParams.get("stage");
  // «Устаревает» на /today и «застряли» на /team ведут сюда с фильтром.
  // Он живёт в адресе, поэтому «назад» из карточки его не теряет.
  const rotting = parseRottingFilter(searchParams.get("filter"));
  const pipelineParam = searchParams.get("pipeline");
  const meQuery = useMe();
  const pipelinesQuery = usePipelines();

  // Manager workload: admin/head can scope the board to «Мои» (self —
  // default, empty string), a specific manager (their user id), or «Все»
  // (the whole workspace, `all`). Regular users never see the control.
  const isPrivileged =
    meQuery.data?.role === "admin" || meQuery.data?.role === "head";
  const usersQuery = useUsers();

  // Deep-link from /team workload table: /pipeline?assigned_to=<id>.
  // `useSearchParams()` is synchronous on the client, so we seed the
  // scope directly from the URL — no extra leads fetch on cold load.
  // Holding a user id while not privileged is harmless: the
  // `isPrivileged &&` guards on the `useLeads` params suppress it.
  const assignedParam = searchParams.get("assigned_to") ?? "";
  const [ownerScope, setOwnerScope] = useState<string>(assignedParam);
  const router = useRouter();
  const pathname = usePathname();

  // Mirror the scope into the URL so «назад» from a lead card lands on the
  // same manager's board instead of resetting to «Мои».
  function changeOwnerScope(value: string) {
    setOwnerScope(value);
    setParam("assigned_to", value);
  }

  function setParam(key: string, value: string) {
    const params = new URLSearchParams(searchParams.toString());
    if (value) params.set(key, value);
    else params.delete(key);
    const qs = params.toString();
    router.replace((qs ? `${pathname}?${qs}` : pathname) as never, {
      scroll: false,
    });
  }

  // Resolve which pipeline to render the board for. The switcher
  // hydrates `selectedPipelineId` on mount; before that lands we
  // fall back to the workspace default so the board doesn't flicker
  // through an empty intermediate state on cold-load.
  const pipelines = pipelinesQuery.data ?? [];
  const defaultPipelineId =
    meQuery.data?.workspace.default_pipeline_id ?? null;
  const activePipelineId =
    selectedPipelineId ??
    defaultPipelineId ??
    pipelines[0]?.id ??
    null;

  // Ссылка на этап чужой для выбранной воронки: открываем ту, где этап есть.
  // Параметр сразу убираем, чтобы потом воронку можно было переключить.
  const workspaceId = meQuery.data?.workspace.id;
  useEffect(() => {
    if (!pipelineParam || !workspaceId || !pipelinesQuery.data) return;
    if (pipelinesQuery.data.some((p) => p.id === pipelineParam)) {
      setSelectedPipeline(workspaceId, pipelineParam);
    }
    setParam("pipeline", "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pipelineParam, workspaceId, pipelinesQuery.data]);

  const activePipeline = pipelines.find((p) => p.id === activePipelineId);
  // Stages come straight from the resolved Pipeline.stages now —
  // Sprint 2.3 G1 returns them eagerly. Replaces the heuristic UUID-
  // patching the previous fallback path needed.
  // Closed-as-lost leads leave the board: it shows only deals in progress.
  // They stay in the base (lost_reason kept for the refusal analysis).
  const stages = useMemo(
    () => (activePipeline?.stages ?? []).filter((s) => !s.is_lost),
    [activePipeline],
  );
  const lostStageIds = useMemo(
    () =>
      new Set(
        (activePipeline?.stages ?? []).filter((s) => s.is_lost).map((s) => s.id),
      ),
    [activePipeline],
  );

  // Server-side: pipeline + free-text search only. Segment/city
  // multi-select are applied client-side below — keeps the dropdowns
  // independent of the API's single-value query params.
  //
  // Не раньше, чем известны роль и воронка: до этого запрос уходил без
  // воронки и без выбора «чьи лиды», а его ответ тут же выбрасывался.
  // Поиск — с задержкой, а не на каждую букву (BUG-49).
  const searchQ = useDebouncedValue(filters.q, SEARCH_DEBOUNCE_MS);
  const leadsQuery = useAllLeads(
    {
      pipeline_id: activePipelineId ?? undefined,
      q: searchQ || undefined,
      assigned_to:
        isPrivileged &&
        ownerScope &&
        ownerScope !== "all" &&
        ownerScope !== PARTICIPATING_SCOPE
          ? ownerScope
          : undefined,
      all_assignees: isPrivileged && ownerScope === "all" ? true : undefined,
      // «Мои» — только где я ответственный: переданный лид отсюда уходит
      // и лежит в «Я участник» (просьба 15.12).
      participation:
        ownerScope === ""
          ? "owned"
          : ownerScope === PARTICIPATING_SCOPE
            ? "participating"
            : undefined,
    },
    { enabled: Boolean(meQuery.data && activePipelineId) },
  );

  const rawLeads = useMemo(() => leadsQuery.data?.items ?? [], [leadsQuery.data]);
  // Проигранные с доски убраны — и в счётчиках фильтров их быть не должно,
  // иначе «Москва (12)» обещает карточки, которых на доске нет.
  const openLeads = useMemo(
    () =>
      rawLeads.filter(
        (l) =>
          !(l.stage_id && lostStageIds.has(l.stage_id)) &&
          (!rotting || matchesRotting(l, rotting)),
      ),
    [rawLeads, lostStageIds, rotting],
  );

  const allLeads = useMemo(() => {
    const segSet = new Set(filters.segments);
    const countrySet = new Set(filters.countries);
    const citySet = new Set(filters.cities);
    return openLeads.filter((l) => {
      if (segSet.size > 0 && (!l.segment || !segSet.has(l.segment))) return false;
      if (countrySet.size > 0 && (!l.country || !countrySet.has(l.country))) return false;
      if (citySet.size > 0 && (!l.city || !citySet.has(l.city))) return false;
      return true;
    });
  }, [openLeads, filters.segments, filters.countries, filters.cities]);

  // Дубли: пары похожих лидов, где хотя бы один виден на доске. Метки на
  // карточках и плашка «Разобрать» — только подсказка, решает человек.
  const pairsQuery = useDuplicatePairs(Boolean(meQuery.data));
  const [reviewOpen, setReviewOpen] = useState(false);
  const visibleIds = useMemo(() => new Set(allLeads.map((l) => l.id)), [allLeads]);
  const viewPairs = useMemo(
    () => pairsInView(pairsQuery.data ?? [], visibleIds),
    [pairsQuery.data, visibleIds],
  );
  const dupMarks = useMemo(
    () => duplicateMarks(viewPairs, visibleIds),
    [viewPairs, visibleIds],
  );
  const projectMarks = useProjectMarks().data ?? NO_MARKS;
  const dupClients = useMemo(() => clientGroupCount(viewPairs), [viewPairs]);

  const isLoading =
    meQuery.isLoading || pipelinesQuery.isLoading || leadsQuery.isLoading;
  const isError =
    meQuery.isError || pipelinesQuery.isError || leadsQuery.isError;

  // Deep-link support for `/pipeline?stage={id}`. The columns mount
  // their own `id="stage-col-{id}"` so we look it up after the data
  // resolves and bring it into view.
  useEffect(() => {
    if (isLoading || isError || !stageParam) return;
    const el = document.getElementById(`stage-col-${stageParam}`);
    el?.scrollIntoView({
      behavior: "smooth",
      block: "start",
      inline: "start",
    });
  }, [isLoading, isError, stageParam, activePipelineId]);

  return (
    <div className="flex flex-col h-screen bg-brand-bg overflow-hidden">
      {/* Header derives filter options + per-option counts from the
          unfiltered set so selecting one segment doesn't hide the rest.
          Total badge reflects the visible (post-filter) count. */}
      <PipelineHeader
        leads={openLeads}
        totalCount={allLeads.length}
      />

      {/* Owner scope. «Мои» = где я ответственный (default), «Я участник» —
          чужие лиды, куда меня позвали; это видят все. Руководству ещё
          «Все» и любой менеджер — deep-link из /team через ?assigned_to=<id>. */}
      {!meQuery.isLoading && meQuery.data && (
        <div className="flex items-center gap-2 px-4 sm:px-6 py-2 bg-white border-b border-brand-border">
          <OwnerScopeDropdown
            value={ownerScope}
            onChange={changeOwnerScope}
            showTeam={isPrivileged}
            me={
              meQuery.data
                ? {
                    id: meQuery.data.id,
                    name: meQuery.data.name || meQuery.data.email,
                    avatarUrl: meQuery.data.avatar_url,
                  }
                : null
            }
            users={activeUsers(usersQuery.data?.items).map((u) => ({
              id: u.id,
              name: u.name || u.email,
              avatarUrl: u.avatar_url,
            }))}
          />
        </div>
      )}

      {rotting && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 sm:px-6 py-2 bg-warning/10 border-b border-brand-border">
          <p className="inline-flex items-center gap-2 type-caption text-brand-primary">
            <Flame size={14} className="text-warning shrink-0" aria-hidden />
            Показаны только лиды без движения
            {pipelines.length > 1 && activePipeline && ` в воронке «${activePipeline.name}»`}
          </p>
          <Button type="button" variant="ghost" size="sm" onClick={() => setParam("filter", "")}>
            Показать все
          </Button>
        </div>
      )}

      {isLoading && (
        <div className="flex-1 flex items-center justify-center">
          <Loader2 size={24} className="animate-spin text-brand-muted" />
        </div>
      )}

      {isError && (
        <div className="flex-1 flex items-center justify-center">
          <p className="text-sm text-rose">
            Ошибка загрузки данных. Проверьте подключение к API.
          </p>
        </div>
      )}

      {!isLoading && !isError && dupClients > 0 && (
        <DuplicatesBanner clients={dupClients} onReview={() => setReviewOpen(true)} />
      )}

      {!isLoading && !isError && (
        <DuplicateMarksProvider value={dupMarks}>
        <ProjectMarksProvider value={projectMarks}>
          {/* List view for narrow viewports — touch drag-drop is out of
              scope per PRD §8.6, so the Kanban is replaced by a flat
              read-only grouped list below md. */}
          <div className="md:hidden flex flex-col flex-1 min-h-0">
            <PipelineList stages={stages} leads={allLeads} initialStageId={stageParam} />
          </div>
          {/* Kanban — md+ only */}
          <div className="hidden md:flex flex-col flex-1 min-h-0">
            <PipelineBoard stages={stages} leads={allLeads} />
          </div>
        </ProjectMarksProvider>
        </DuplicateMarksProvider>
      )}

      {reviewOpen && meQuery.data && (
        <DuplicatesReviewModal
          pairs={viewPairs}
          me={{ id: meQuery.data.id, role: meQuery.data.role }}
          onClose={() => setReviewOpen(false)}
        />
      )}

      <SprintModal />
      <CreateLeadModal />
      {/* ImportWizard is mounted globally in (app)/layout.tsx so any
          page can open it via pipeline-store.openImportWizard(). */}
    </div>
  );
}
