"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams, useRouter, usePathname } from "next/navigation";
import { Loader2, AlertTriangle } from "lucide-react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import { useLead, useUpdateLead } from "@/lib/hooks/use-lead";
import { usePipelines, DEFAULT_STAGES } from "@/lib/hooks/use-pipelines";
import { DEFAULT_GATE_CRITERIA } from "@/lib/types";
import { useClaimLead, useMoveStage, useUnclaimLead } from "@/lib/hooks/use-leads";
import { useMe } from "@/lib/hooks/use-me";
import { useUsers } from "@/lib/hooks/use-users";
import { canManageLead } from "@/lib/lead-roles";
import type { Stage } from "@/lib/types";
import { ContactsTab } from "./ContactsTab";
import { DocumentsTab } from "@/components/drive/DocumentsTab";
import { useLeadDrive } from "@/lib/hooks/use-lead-drive";
import { QuoteTab } from "./QuoteTab";
import { TasksTab } from "./TasksTab";
import { NotesTab } from "./NotesTab";
import { ArchiveTab } from "./ArchiveTab";
import { UnifiedFeed } from "./feed/UnifiedFeed";
import { LeadLeftColumn } from "./LeadLeftColumn";
import { StagesStepper } from "./StagesStepper";
import { GateModal } from "./GateModal";
import { LostModal } from "./LostModal";
import { TransferModal } from "./TransferModal";
import { DuplicatesModal } from "./DuplicatesModal";
import { DeleteConfirmModal } from "./DeleteConfirmModal";
import { PoolLeadPreview } from "./PoolLeadPreview";
import { LeadCardHeader } from "./LeadCardHeader";
import { NextStepPrompt } from "./NextStepPrompt";
import { NextStepLine } from "./NextStepLine";
import { MobileActionBar } from "./MobileActionBar";
import { CallOutcomeSheet } from "./CallOutcomeSheet";
import { OUTCOME_PREFILL, takePendingCall, type CallOutcome } from "@/lib/call-outcome";
import { useFeed } from "@/lib/hooks/use-feed";
import { useContacts } from "@/lib/hooks/use-contacts";
import { useLeadTasks } from "@/lib/hooks/use-lead-tasks";
import { useLeaveGuard } from "@/lib/hooks/use-leave-guard";
import { useLeadProjects } from "@/lib/hooks/use-projects";
import { isPilotStage, isUnfinished } from "@/lib/projects";
import { CreateProjectModal } from "@/components/projects/CreateProjectModal";
import { ProjectStrip } from "@/components/projects/ProjectStrip";
import { C } from "@/lib/design-system";
import { LoadingState } from "@/components/ui/LoadingState";
import { showActionError } from "@/lib/store/error-toast";

// Lead Card v3 — two-pane: key info lives in the always-visible left column,
// the right column switches between these tabs. The old «Информация» tab is
// gone (its deal params moved to the left column).
type TabKey = "activity" | "tasks" | "contacts" | "quote" | "documents" | "notes" | "archive";

const TABS: { key: TabKey; label: string }[] = [
  { key: "activity", label: "Активность" },
  { key: "tasks", label: "Задачи" },
  { key: "contacts", label: "Контакты" },
  { key: "quote", label: "КП" },
  { key: "documents", label: "Документы" },
  { key: "notes", label: "Заметки" },
  { key: "archive", label: "Архив" },
];

interface Props {
  leadId: string;
}

export function LeadCard({ leadId }: Props) {
  const me = useMe();
  const query = useLead(leadId);
  // Mount the editable card (including feed and mutation controls) only after
  // assignment. Free pool cards use a separate preview without child queries.
  if (me.isError) return <p role="alert" className="p-6 text-rose">Не удалось проверить доступ. Обновите страницу.</p>;
  if (!me.data || query.isLoading) return <LoadingState label="Загружаем карточку…" />;
  if (query.isError || !query.data) return <p role="alert" className="p-6 text-rose">Лид недоступен или ошибка загрузки.</p>;
  // Чужой лид, который сервер всё же отдал менеджеру, — это лид, где он
  // участник: карточка открывается в режиме чтения.
  if (me.data.role === "manager" && query.data.assigned_to !== me.data.id && !query.data.assigned_to) {
    if (!me.data.can_access_lead_pool) return <p role="alert" className="p-6 text-rose">Нет доступа к этому лиду.</p>;
    return <PoolLeadPreview lead={query.data} />;
  }
  return <EditableLeadCard leadId={leadId} />;
}

function EditableLeadCard({ leadId }: Props) {
  const { data: lead, isLoading, isError } = useLead(leadId);
  const pipelinesQuery = usePipelines();
  const updateLead = useUpdateLead(leadId);
  const moveStage = useMoveStage();
  const unclaim = useUnclaimLead();
  const claim = useClaimLead();
  const me = useMe().data;
  const usersQuery = useUsers();
  const router = useRouter();
  const pathname = usePathname();

  const searchParams = useSearchParams();
  const tabParam = searchParams.get("tab");
  const initialTab: TabKey = TABS.some((t) => t.key === tabParam)
    ? (tabParam as TabKey)
    : "activity";
  const [activeTab, setActiveTab] = useState<TabKey>(initialTab);
  const headerRef = useRef<HTMLElement>(null);
  const tabsRef = useRef<HTMLDivElement>(null);
  const [revealRequest, setRevealRequest] = useState(0);
  const [gateTarget, setGateTarget] = useState<Stage | null>(null);
  const [lostStage, setLostStage] = useState<Stage | null>(null);
  const [transferOpen, setTransferOpen] = useState(false);
  const [dupOpen, setDupOpen] = useState(false);
  // Lead Card v2: «Закрыто» button is now a tiny dropdown so the
  // manager picks Won / Lost without going through CloseModal's
  // grid. Won → straight call into useMoveStage; Lost → opens the
  // existing LostModal with the required reason field.
  const [deleteOpen, setDeleteOpen] = useState(false);
  // Header dropdowns («Закрыть сделку ▾» and «⋯») are now Radix-driven —
  // Esc handling and click-outside come for free from DropdownMenu.
  const [toast, setToast] = useState<string | null>(null);
  // Lead Card v3 — the composer (right column, Активность) is driven into
  // task mode by «Поставить задачу» in the header's «Что дальше». State lives
  // here so the header and the feed can talk.
  const [composerModeRequest, setComposerModeRequest] = useState<
    "comment" | "task" | "call" | "file" | null
  >(null);
  const [composerPrefill, setComposerPrefill] = useState<string | null>(null);
  // «Как прошёл звонок?» — asked when the manager returns to this card
  // after tapping «Позвонить» (see lib/call-outcome.ts).
  const [callOutcomeOpen, setCallOutcomeOpen] = useState(false);
  useEffect(() => {
    const check = () => {
      if (document.visibilityState === "visible" && takePendingCall(leadId)) {
        setCallOutcomeOpen(true);
      }
    };
    check();
    document.addEventListener("visibilitychange", check);
    window.addEventListener("focus", check);
    return () => {
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("focus", check);
    };
  }, [leadId]);
  function applyCallOutcome(outcome: CallOutcome) {
    const { mode, text } = OUTCOME_PREFILL[outcome];
    setCallOutcomeOpen(false);
    setActiveTab("activity");
    setComposerPrefill(text);
    setComposerModeRequest(mode);
  }

  // «← объединён из N» note — derived from the `system` audit Activity the
  // merge writes (payload_json.merged_lead_ids). Reuses the feed cache that
  // the Activity tab already populates (same query key), so no extra fetch.
  const feed = useFeed(leadId);
  const mergedFromCount = useMemo(() => {
    let n = 0;
    for (const page of feed.data?.pages ?? []) {
      for (const item of page.items) {
        const ids = item.payload_json?.merged_lead_ids;
        if (item.type === "system" && Array.isArray(ids)) n += ids.length;
      }
    }
    return n;
  }, [feed.data]);

  // Задачи лида — тот же кеш, что у вкладки «Задачи» и строки «Что дальше»
  // в шапке. Счётчик открытых считает сервер по всей выборке, а не по
  // загруженной странице ленты, поэтому старая задача тоже учитывается.
  const leadTasks = useLeadTasks(leadId);
  // Диск не подключён — вкладки «Документы» нет. Пока ответ не пришёл или
  // пришла ошибка, открытую по ссылке вкладку не прячем: там видно, что не так.
  const drive = useLeadDrive(leadId);
  const showDocuments = drive.data
    ? drive.data.enabled
    : activeTab === "documents";
  const tabs = TABS.filter((t) => t.key !== "documents" || showDocuments);
  // Оба запроса карточка делает и так — лишних обращений к серверу нет.
  const { data: contacts } = useContacts(leadId);
  const tabCounts: Partial<Record<TabKey, number>> = {
    tasks: leadTasks.counts?.open,
    contacts: contacts?.length,
  };
  // На телефоне строка разделов листается: активный раздел держим на виду.
  const tabListRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const list = tabListRef.current;
    const active = list?.querySelector<HTMLElement>('[data-state="active"]');
    if (!list || !active) return;
    list.scrollLeft = active.offsetLeft - (list.clientWidth - active.offsetWidth) / 2;
  }, [activeTab]);
  const driveOff = drive.data?.enabled === false;
  useEffect(() => {
    if (driveOff && activeTab === "documents") setActiveTab("activity");
  }, [driveOff, activeTab]);

  // Stages of the lead's own pipeline — not simply the first one in the list,
  // which showed another funnel's stages once the workspace had several.
  const leadPipeline =
    pipelinesQuery.data?.find((p) => p.id === lead?.pipeline_id) ??
    pipelinesQuery.data?.[0];
  const stages: Stage[] =
    leadPipeline?.stages ??
    DEFAULT_STAGES.map((s, i) => ({
      ...s,
      id: `fallback-${i}`,
      pipeline_id: "default",
    }));

  const currentStage = stages.find((s) => s.id === lead?.stage_id);
  const displayStage = currentStage ?? stages[0];

  // Lead Card v3 — Phase 2: when the manager leaves a card that has no open
  // task (and isn't closed), prompt them to schedule the next step. The guard
  // intercepts in-app link clicks; the original href is held in `pendingHref`
  // until the manager saves a task or skips.
  const [pendingHref, setPendingHref] = useState<string | null>(null);
  // Пока счётчик неизвестен (грузится или ошибка), считаем, что задача есть:
  // лучше не спросить, чем спросить про шаг, который уже поставлен.
  const hasOpenTask =
    leadTasks.isPending || leadTasks.isError || (leadTasks.counts?.open ?? 0) > 0;
  const leadClosed = !!(currentStage?.is_won || currentStage?.is_lost);
  const handleIntercept = useCallback((href: string) => setPendingHref(href), []);

  // Пока проект не завершён, работа видна в нём, и следующий шаг не спрашиваем.
  // Данные ещё не пришли — тоже молчим.
  const projects = useLeadProjects(leadId, true);
  const hasLiveProject = !!projects.data?.some(isUnfinished);
  const noStepNeeded = !projects.data || hasLiveProject;
  useLeaveGuard(
    !!lead && !leadClosed && !hasOpenTask && !noStepNeeded,
    pathname,
    handleIntercept,
  );
  // "offer" — предложила CRM после перехода на этап пилота.
  const [projectDialog, setProjectDialog] = useState<"create" | "offer" | null>(null);
  const closeProjectDialog = useCallback(() => setProjectDialog(null), []);

  /** Лид перешёл на этап. Если это пилот, а проектов у лида ещё не было, один раз
   *  предлагаем создать. Прежний проект виден в полосе, его можно вернуть там. */
  async function offerProject(stage: Stage) {
    if (!isPilotStage(stage) || stage.id === lead?.stage_id) return;
    const { data, isSuccess } = await projects.refetch({ cancelRefetch: false });
    if (isSuccess && data.length === 0) setProjectDialog((open) => open ?? "offer");
  }

  /** Прокручивает к вкладкам, если их не видно: иначе вкладка открывается за
   *  краем экрана, и нажатие кажется неработающим. */
  const revealTabs = useCallback(() => {
    const header = headerRef.current;
    const tabs = tabsRef.current;
    if (!header || !tabs) return;
    // Высота закреплённой шапки разная: длинное название занимает две строки.
    // На телефоне она не закреплена, сверху только строка меню.
    const offset =
      getComputedStyle(header).position === "sticky" ? header.offsetHeight + 16 : 80;
    const top = tabs.getBoundingClientRect().top;
    if (top >= offset - 16 && top <= window.innerHeight / 2) return;
    tabs.style.scrollMarginTop = `${offset}px`;
    tabs.scrollIntoView({ block: "start" });
  }, []);

  function openTabFromLeft(tab: TabKey) {
    setActiveTab(tab);
    revealTabs();
  }

  // Ссылка на вкладку (напоминание, поиск, список задач) может вести на уже
  // открытую карточку. Метку снимаем с адреса, чтобы та же ссылка сработала
  // и во второй раз.
  useEffect(() => {
    if (!TABS.some((t) => t.key === tabParam)) return;
    setActiveTab(tabParam as TabKey);
    setRevealRequest((n) => n + 1);
    const url = new URL(window.location.href);
    url.searchParams.delete("tab");
    window.history.replaceState(null, "", url);
  }, [tabParam]);

  // Блоки над вкладками догружаются и сдвигают их вниз, поэтому первые 10 секунд
  // держим вкладки на экране — пока человек сам не начал листать.
  useEffect(() => {
    if (!revealRequest) return;
    revealTabs();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(revealTabs);
    observer.observe(document.body);
    const stop = () => observer.disconnect();
    const timer = setTimeout(stop, 10_000);
    const events = ["wheel", "touchstart", "pointerdown", "keydown"] as const;
    events.forEach((e) => window.addEventListener(e, stop, { passive: true }));
    return () => {
      stop();
      clearTimeout(timer);
      events.forEach((e) => window.removeEventListener(e, stop));
    };
  }, [revealRequest, revealTabs]);

  function showToast(msg: string) {
    setToast(msg);
    setTimeout(() => setToast(null), 2500);
  }

  function handleStageSelect(stage: Stage) {
    if (!lead) return;
    const hasCriteria =
      (stage.gate_criteria_json?.length ?? 0) > 0 || stage.position > 0;
    if (hasCriteria) {
      setGateTarget(stage);
    } else {
      moveStage.mutate(
        { leadId, body: { stage_id: stage.id } },
        {
          onSuccess: () => void offerProject(stage),
          onError: (err) => showActionError("Не удалось сменить этап", err),
        },
      );
    }
  }

  function handleReturnToPool() {
    if (!lead || unclaim.isPending) return;
    unclaim.mutate(leadId, {
      onSuccess: () => router.push("/pipeline"),
      onError: () => showToast("Не удалось вернуть лид в базу. Попробуйте ещё раз."),
    });
  }

  function handleClaim() {
    if (!lead || claim.isPending) return;
    claim.mutate(leadId, {
      onSuccess: () => showToast("Лид в работе"),
      onError: (err) => {
        const msg =
          err.status === 409
            ? "Эту карточку только что взял другой менеджер"
            : "Не удалось взять лид в работу";
        showToast(msg);
      },
    });
  }

  if (isLoading) {
    return (
      <div className="font-sans min-h-screen bg-brand-bg flex items-center justify-center">
        <Loader2 size={24} className="animate-spin text-brand-muted" />
      </div>
    );
  }

  if (isError || !lead) {
    return (
      <div className="font-sans min-h-screen bg-brand-bg flex flex-col items-center justify-center gap-4">
        <AlertTriangle size={24} className="text-rose" />
        <p className="type-caption text-rose">Лид не найден или ошибка загрузки</p>
        <Link href="/pipeline" className={`type-caption ${C.color.accent}`}>
          ← Назад к воронке
        </Link>
      </div>
    );
  }

  const isWon = !!displayStage?.is_won;
  const isLost = !!displayStage?.is_lost;
  const closedAt = isWon ? lead.won_at : isLost ? lead.lost_at : null;
  const isClosed = isWon || isLost;
  // Пока этап не известен, лид может оказаться закрытым.
  const projectsAllowed = !isClosed && (!!currentStage || !lead.stage_id);
  const canManage = canManageLead(me, lead);
  const ownerUser = usersQuery.data?.items.find((u) => u.id === lead.assigned_to);
  const ownerName = ownerUser?.name || ownerUser?.email || "ответственный";
  const wonStage = stages.find((s) => s.is_won) ?? null;
  const lostStageRef = stages.find((s) => s.is_lost) ?? null;

  function handleCloseWon() {
    if (!wonStage) return;
    // Soft-gate advisory: route the Won close through the same GateModal
    // surface as every other stage move. The modal shows unmet readiness
    // criteria as a NON-blocking warning — the manager always proceeds via
    // «Переместить» (server never blocks a Won move). See B1.
    setGateTarget(wonStage);
  }

  function handleCloseLost() {
    if (!lostStageRef) return;
    setLostStage(lostStageRef);
  }

  return (
    <div className="font-sans min-h-screen bg-brand-bg flex flex-col">
      <Tabs value={activeTab} onValueChange={(v) => setActiveTab(v as TabKey)}>
      {/* Sticky header — 2 rows per spec. Sticky on md+ only: on a phone it
          is ~half the screen and would leave no room above the keyboard. */}
      <header ref={headerRef} className="md:sticky md:top-0 z-20 bg-white border-b border-brand-border">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-4">
          <LeadCardHeader
            lead={lead}
            stages={stages}
            displayStage={displayStage}
            meId={me?.id}
            mergedFromCount={mergedFromCount}
            isClosed={isClosed}
            isWon={isWon}
            isLost={isLost}
            closedAt={closedAt}
            wonStage={wonStage}
            lostStageRef={lostStageRef}
            claimPending={claim.isPending}
            unclaimPending={unclaim.isPending}
            onClaim={handleClaim}
            onReturnToPool={handleReturnToPool}
            onTransfer={() => setTransferOpen(true)}
            onCloseWon={handleCloseWon}
            onCloseLost={handleCloseLost}
            onFindDuplicates={() => setDupOpen(true)}
            onDelete={() => setDeleteOpen(true)}
            onStageSelect={handleStageSelect}
            onCreateProject={
              projects.data && !hasLiveProject && projectsAllowed
                ? () => setProjectDialog("create")
                : undefined
            }
            readOnly={!canManage}
            onRename={(name) =>
              updateLead.mutate(
                { company_name: name },
                { onError: () => showToast("Не удалось сохранить название") },
              )
            }
          >
            {/* Funnel progress — self-fetching, so it doesn't bloat this
                component; sits in the title column of the header. */}
            <StagesStepper
              leadId={lead.id}
              currentStageDays={lead.current_stage_days}
              isRotting={lead.is_rotting_stage}
              wonStageId={wonStage?.id}
              lostStageId={lostStageRef?.id}
            />
            {!isClosed && lead.assignment_status !== "pool" && (
              <NextStepLine
                leadId={lead.id}
                ownerId={lead.assigned_to}
                quiet={noStepNeeded}
                onPlanTask={() => {
                  setActiveTab("activity");
                  setComposerModeRequest("task");
                }}
              />
            )}
          </LeadCardHeader>
        </div>
      </header>

      {/* Body — two columns: info (left, always visible) + activity (right, tabbed) */}
      {/* AppShell already provides the <main> landmark; this is a content wrapper. */}
      <div className="flex-1 max-w-6xl mx-auto w-full px-4 sm:px-6 py-4 sm:py-6">
        <ProjectStrip leadId={lead.id} canManage={canManage && projectsAllowed} />
        {/* Two columns from lg, not md: at 768 the sidebar and the left column
            leave ~130px for the tabs. On lg+ the tab strip takes its own row
            over the right column, so the first left card lines up with the
            top of the tab content. */}
        {!canManage && (
          <p className="mb-4 rounded-card border border-brand-border bg-brand-soft px-4 py-2 type-caption text-brand-primary">
            Вы участник лида. Этап, поля и передачу меняет ответственный — {ownerName}.
          </p>
        )}
        <div className="grid grid-cols-1 lg:grid-cols-[340px_minmax(0,1fr)] gap-4 lg:gap-x-6">
          {/* Left column — key info, always visible regardless of the active tab */}
          <div className="min-w-0 lg:col-start-1 lg:row-start-2">
            <LeadLeftColumn
              lead={lead}
              onOpenTab={(t) => openTabFromLeft(t as TabKey)}
              readOnly={!canManage}
              onPipelineMoved={(stage) => void offerProject(stage)}
            />
          </div>

          {/* Right column — tab switcher + the active tab's content */}
          <div ref={tabsRef} className="min-w-0 scroll-mt-20 lg:col-start-2 lg:row-start-1">
            <TabsList ref={tabListRef} aria-label="Разделы карточки">
              {tabs.map((tab) => {
                const count = tabCounts[tab.key];
                return (
                  <TabsTrigger key={tab.key} value={tab.key}>
                    {tab.label}
                    {!!count && (
                      <span className="ml-1.5 type-caption tabular-nums text-brand-muted">{count}</span>
                    )}
                  </TabsTrigger>
                );
              })}
            </TabsList>
          </div>

          <div className="min-w-0 lg:col-start-2 lg:row-start-2">
            <TabsContent value="activity">
              <UnifiedFeed
                leadId={lead.id}
                composerModeRequest={composerModeRequest}
                composerPrefill={composerPrefill}
                onComposerModeRequestConsumed={() => {
                  setComposerModeRequest(null);
                  setComposerPrefill(null);
                }}
              />
            </TabsContent>
            <TabsContent value="tasks"><TasksTab leadId={lead.id} /></TabsContent>
            <TabsContent value="contacts"><ContactsTab lead={lead} readOnly={!canManage} /></TabsContent>
            <TabsContent value="quote"><QuoteTab lead={lead} readOnly={!canManage} /></TabsContent>
            <TabsContent value="documents"><DocumentsTab lead={lead} readOnly={!canManage} /></TabsContent>
            <TabsContent value="notes"><NotesTab leadId={lead.id} readOnly={!canManage} /></TabsContent>
            <TabsContent value="archive"><ArchiveTab leadId={lead.id} /></TabsContent>
          </div>
        </div>
        {/* Room for the phone action bar so it never hides the last item. */}
        <div className="h-24 md:hidden" aria-hidden />
      </div>
      </Tabs>

      <MobileActionBar
        readOnly={!canManage}
        lead={lead}
        stages={stages}
        currentStageId={lead.stage_id}
        onComment={() => {
          setActiveTab("activity");
          setComposerModeRequest("comment");
        }}
        onTask={() => {
          setActiveTab("activity");
          setComposerModeRequest("task");
        }}
        onStageSelect={handleStageSelect}
      />

      {/* Modals */}
      {gateTarget && (
        <GateModal
          leadId={lead.id}
          targetStage={gateTarget}
          fallbackCriteria={
            gateTarget.is_won
              ? DEFAULT_GATE_CRITERIA[
                  Math.max(
                    0,
                    ...stages
                      .filter((s) => !s.is_won && !s.is_lost)
                      .map((s) => s.position),
                  )
                ] ?? []
              : undefined
          }
          onClose={() => setGateTarget(null)}
          onSuccess={() => {
            if (gateTarget.is_won) showToast("Сделка отмечена выигранной");
            void offerProject(gateTarget);
            setGateTarget(null);
          }}
        />
      )}

      {transferOpen && (
        <TransferModal
          leadId={lead.id}
          currentAssignedTo={lead.assigned_to ?? null}
          onClose={() => setTransferOpen(false)}
          onSuccess={() => showToast("Лид передан")}
        />
      )}

      {dupOpen && (
        <DuplicatesModal
          leadId={lead.id}
          masterName={lead.company_name}
          onClose={() => setDupOpen(false)}
          onSuccess={(n) =>
            showToast(
              n === 1 ? "1 дубль объединён" : `${n} дублей объединено`,
            )
          }
        />
      )}

      {/* CloseModal removed (Lead Card v2): the «Закрыть сделку ▾»
          dropdown in the header now triggers Won inline or routes Lost
          to LostModal below. */}

      {lostStage && (
        <LostModal
          leadId={lead.id}
          lostStage={lostStage}
          companyName={lead.company_name}
          onClose={() => setLostStage(null)}
          onSuccess={() => showToast("Лид помечен Проигран")}
        />
      )}

      {deleteOpen && (
        <DeleteConfirmModal
          leadId={lead.id}
          companyName={lead.company_name}
          onClose={() => setDeleteOpen(false)}
        />
      )}

      {callOutcomeOpen && (
        <CallOutcomeSheet
          company={lead.company_name}
          onPick={applyCallOutcome}
          onClose={() => setCallOutcomeOpen(false)}
        />
      )}

      {/* Предложение ждёт, пока закроются остальные окна. */}
      {(projectDialog === "create" ||
        (projectDialog === "offer" &&
          !gateTarget && !lostStage && !transferOpen && !dupOpen && !deleteOpen && !pendingHref &&
          !callOutcomeOpen)) && (
        <CreateProjectModal
          lead={lead}
          offer={projectDialog === "offer" ? "lead" : undefined}
          onClose={closeProjectDialog}
        />
      )}

      {pendingHref && (
        <NextStepPrompt
          leadId={lead.id}
          company={lead.company_name}
          onSaved={() => {
            const href = pendingHref;
            setPendingHref(null);
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            router.push(href as any);
          }}
          onSkip={() => {
            const href = pendingHref;
            setPendingHref(null);
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            router.push(href as any);
          }}
        />
      )}

      {toast && (
        <div className="fixed bottom-24 md:bottom-6 left-1/2 -translate-x-1/2 bg-brand-primary text-white type-label px-5 py-2.5 rounded-full z-50 transition">
          {toast}
        </div>
      )}
    </div>
  );
}
