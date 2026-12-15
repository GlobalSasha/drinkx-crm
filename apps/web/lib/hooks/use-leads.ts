import {
  keepPreviousData,
  useQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import {
  poolQueryParams,
  poolScopeParams,
  type PoolFilterState,
} from "@/lib/leads-pool-filters";
import type {
  LeadListItem,
  LeadListOut,
  LeadOut,
  PoolFacets,
  LeadCreate,
  SprintCreateIn,
  SprintCreateOut,
  MoveStageIn,
  LeadAssignIn,
  LeadAssignOut,
} from "@/lib/types";
import { Priority } from "@/lib/types";

export interface LeadFilters {
  stage_id?: string;
  // Sprint 2.3 G2: scope the board to one voronka. /today and
  // /leads-pool intentionally don't pass this — they aggregate across
  // all of the user's pipelines.
  pipeline_id?: string;
  segment?: string;
  city?: string;
  priority?: string;
  deal_type?: string;
  q?: string;
  // Sprint 3.6 G4 — filter by landing-form source.
  form_id?: string;
  // Manager workload: admin/head can scope the board to one manager
  // (assigned_to) or the whole workspace (all_assignees).
  assigned_to?: string;
  all_assignees?: boolean;
  // Opt-in for whole-workspace text search (the message-to-lead picker).
  // The kanban search box deliberately does NOT set this, so a regular
  // user's q stays scoped to their own leads.
  workspace_search?: boolean;
  // Доска: «Мои» = только где я ответственный (owned), «Я участник» =
  // только чужие лиды, куда меня позвали (participating). Без параметра
  // сервер отдаёт свои + участия — так ищут лид поиск и окна выбора.
  participation?: "owned" | "participating";
  page?: number;
  page_size?: number;
}

function buildQuery(filters: LeadFilters): string {
  const p = new URLSearchParams();
  if (filters.stage_id) p.set("stage_id", filters.stage_id);
  if (filters.pipeline_id) p.set("pipeline_id", filters.pipeline_id);
  if (filters.segment) p.set("segment", filters.segment);
  if (filters.city) p.set("city", filters.city);
  if (filters.priority) p.set("priority", filters.priority);
  if (filters.deal_type) p.set("deal_type", filters.deal_type);
  if (filters.q) p.set("q", filters.q);
  if (filters.form_id) p.set("form_id", filters.form_id);
  if (filters.assigned_to) p.set("assigned_to", filters.assigned_to);
  if (filters.all_assignees) p.set("all_assignees", "true");
  if (filters.workspace_search) p.set("workspace_search", "true");
  if (filters.participation) p.set("participation", filters.participation);
  if (filters.page) p.set("page", String(filters.page));
  p.set("page_size", String(filters.page_size ?? 200));
  const qs = p.toString();
  return qs ? `/leads?${qs}` : "/leads";
}

export function useLeads(filters: LeadFilters = {}) {
  return useQuery<LeadListOut>({
    queryKey: ["leads", filters],
    queryFn: () => api.get<LeadListOut>(buildQuery(filters)),
  });
}

/** Сервер отдаёт не больше 200 лидов за запрос (routers.py, le=200). */
const MAX_PAGE_SIZE = 200;

/**
 * Все лиды выборки — страницами по 200, пока не наберётся `total`.
 *
 * Для доски воронки: раньше она просила одну страницу на 200 и молча
 * теряла всё, что дальше (в декабре 2026 — 150 из 339 лидов). Ключ
 * начинается с "leads", поэтому оптимистичный перенос между этапами и
 * сброс кэша после правок работают с ним как с обычным списком.
 */
export function useAllLeads(
  filters: Omit<LeadFilters, "page" | "page_size"> = {},
  options: { enabled?: boolean } = {},
) {
  return useQuery<LeadListOut>({
    queryKey: ["leads", filters, "all"],
    enabled: options.enabled ?? true,
    // `signal` отменяет все страницы разом, когда условия сменились
    // раньше, чем догрузка закончилась (BUG-49): иначе на каждую букву
    // поиска уходила своя пачка запросов, и все дорабатывали до конца.
    queryFn: async ({ signal }) => {
      const first = await api.get<LeadListOut>(
        buildQuery({ ...filters, page: 1, page_size: MAX_PAGE_SIZE }),
        { signal },
      );
      const pages = Math.ceil(first.total / MAX_PAGE_SIZE);
      const rest = await Promise.all(
        Array.from({ length: Math.max(0, pages - 1) }, (_, i) =>
          api.get<LeadListOut>(
            buildQuery({ ...filters, page: i + 2, page_size: MAX_PAGE_SIZE }),
            { signal },
          ),
        ),
      );
      // Лид мог сместиться между страницами, пока они грузились — без дублей.
      const seen = new Set<string>();
      const items = [first, ...rest]
        .flatMap((p) => p.items)
        .filter((l) => (seen.has(l.id) ? false : (seen.add(l.id), true)));
      return { ...first, items, page: 1, page_size: items.length };
    },
  });
}

/** Сколько карточек базы приходит за один запрос. */
export const POOL_PAGE_SIZE = 50;

/**
 * Ключ кэша счётчиков фасетов.
 *
 * Всё, что выводит карточки из пула (взять себе, выдать менеджеру, набрать
 * спринт, вернуть в базу), обязано сбрасывать и его. Иначе на одном экране
 * список уже пустой, а подпись у фильтра всё ещё обещает «Москва (12)» —
 * до минуты, пока не истечёт `staleTime` (ARCH-03 DRIFT-3).
 */
export const POOL_FACETS_KEY = ["leads-pool-facets"] as const;

/**
 * GET /leads/pool — одна страница базы лидов.
 *
 * Весь отбор на сервере. До G6 сюда уходили только форма и needs_review,
 * фронтенд просил 500 строк и решал принадлежность к выборке у себя —
 * карточка за этой границей не находилась ни поиском, ни фильтром
 * (аудит G6). Никакого `page_size: 500` здесь больше нет и быть не должно.
 */
export function usePoolLeads(
  filters: PoolFilterState,
  page: number,
  options: { pageSize?: number; enabled?: boolean } = {},
) {
  const pageSize = options.pageSize ?? POOL_PAGE_SIZE;
  const params = poolQueryParams(filters);
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  const qs = params.toString();

  return useQuery<LeadListOut>({
    // Ключ включает фильтры и страницу: смена любого условия — другой
    // запрос, а не пересортировка уже загруженного.
    enabled: options.enabled ?? true,
    queryKey: ["leads-pool", qs],
    queryFn: () => api.get<LeadListOut>(`/leads/pool?${qs}`),
    placeholderData: keepPreviousData,
  });
}

/**
 * GET /leads/pool/facets — значения фильтров и их размеры.
 *
 * Отдельным запросом: числа зависят только от области пула (форма и
 * needs_review) и не меняются при листании и выборе фасетов, поэтому
 * переход на следующую страницу их не перезапрашивает.
 */
export function usePoolFacets(filters: PoolFilterState, enabled = true) {
  const qs = poolScopeParams(filters).toString();
  const path = qs ? `/leads/pool/facets?${qs}` : "/leads/pool/facets";
  return useQuery<PoolFacets>({
    enabled,
    queryKey: [...POOL_FACETS_KEY, qs],
    queryFn: () => api.get<PoolFacets>(path),
    staleTime: 60_000,
  });
}

export function useCreateLead() {
  const qc = useQueryClient();
  return useMutation<LeadOut, ApiError, LeadCreate>({
    mutationFn: (body) => api.post<LeadOut>("/leads", body),
    onSuccess: (_data, vars) => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      // Лид, созданный со страницы компании, должен появиться в её списке.
      if (vars.company_id) {
        qc.invalidateQueries({ queryKey: ["company", vars.company_id] });
      }
    },
  });
}

export function useMoveStage() {
  const qc = useQueryClient();

  return useMutation<
    LeadOut,
    ApiError,
    { leadId: string; body: MoveStageIn; previousLead?: LeadListItem }
  >({
    mutationFn: ({ leadId, body }) =>
      api.post<LeadOut>(`/leads/${leadId}/move-stage`, body),
    onMutate: async ({ leadId, body }) => {
      // Cancel in-flight refetches to avoid race conditions.
      await qc.cancelQueries({ queryKey: ["leads"] });

      // Snapshot all leads query caches for rollback.
      const snapshots: [unknown[], LeadListOut | undefined][] = [];
      qc.getQueriesData<LeadListOut>({ queryKey: ["leads"] }).forEach(
        ([key, data]) => {
          snapshots.push([key as unknown[], data]);
          if (!data) return;
          qc.setQueryData<LeadListOut>(key as unknown[], {
            ...data,
            items: data.items.map((l) =>
              l.id === leadId ? { ...l, stage_id: body.stage_id } : l
            ),
          });
        }
      );
      return { snapshots };
    },
    onError: (_err, _vars, context) => {
      const ctx = context as { snapshots: [unknown[], LeadListOut | undefined][] } | undefined;
      ctx?.snapshots.forEach(([key, data]) => {
        qc.setQueryData(key as unknown[], data);
      });
    },
    onSuccess: (data, { leadId }) => {
      // Карточка лида читает свой кэш, а не списки: без этого после смены
      // этапа она оставалась на старом до перезагрузки страницы (BUG-15).
      qc.setQueryData(["lead", leadId], data);
    },
    onSettled: (_data, _err, { leadId }) => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead", leadId] });
      qc.invalidateQueries({ queryKey: ["stage-durations", leadId] });
      qc.invalidateQueries({ queryKey: ["feed", leadId] });
    },
  });
}

export function useTransferLead() {
  const qc = useQueryClient();
  return useMutation<
    LeadOut,
    ApiError,
    {
      leadId: string;
      to_user_id: string;
      comment?: string | null;
      keep_as_participant?: boolean;
    }
  >({
    mutationFn: ({ leadId, to_user_id, comment, keep_as_participant }) =>
      api.post<LeadOut>(`/leads/${leadId}/transfer`, {
        to_user_id,
        comment: comment ?? null,
        keep_as_participant: keep_as_participant ?? true,
      }),
    onSuccess: (_lead, vars) => {
      qc.invalidateQueries({ queryKey: ["lead", vars.leadId] });
      qc.invalidateQueries({ queryKey: ["lead-participants", vars.leadId] });
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
  });
}

export function useCreateSprint() {
  const qc = useQueryClient();
  return useMutation<SprintCreateOut, ApiError, SprintCreateIn>({
    mutationFn: (body) => api.post<SprintCreateOut>("/leads/sprint", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["leads-pool"] });
      qc.invalidateQueries({ queryKey: POOL_FACETS_KEY });
    },
  });
}

// ---- Today screen ----

const PRIORITY_ORDER: Record<Priority, number> = { A: 0, B: 1, C: 2, D: 3 };

/**
 * Fetches all leads (no assigned_to filter — auth integration is Phase 2).
 * Sorts client-side: next_action_at ASC NULLS LAST, then priority A>B>C>D,
 * then created_at DESC.
 *
 * NOTE: We intentionally omit the assigned_to filter here. Once /auth/me lands
 * in a future sprint, pass `assigned_to=currentUser.id`. For now we show all
 * leads so the screen is usable in dev/demo mode.
 */
export function useTodayLeads() {
  const query = useQuery<LeadListOut>({
    queryKey: ["leads", { page_size: 200 }],
    queryFn: () => api.get<LeadListOut>("/leads?page_size=200"),
  });

  const sorted = [...(query.data?.items ?? [])].sort((a, b) => {
    const aDate = a.next_action_at ? new Date(a.next_action_at).getTime() : Infinity;
    const bDate = b.next_action_at ? new Date(b.next_action_at).getTime() : Infinity;
    if (aDate !== bDate) return aDate - bDate;

    const aPri = a.priority ? PRIORITY_ORDER[a.priority] : 99;
    const bPri = b.priority ? PRIORITY_ORDER[b.priority] : 99;
    if (aPri !== bPri) return aPri - bPri;

    return new Date(b.created_at).getTime() - new Date(a.created_at).getTime();
  });

  return { ...query, sorted };
}

// ---- Claim lead ----

/**
 * POST /leads/{id}/claim — move a pool lead into the current user's pipeline.
 * Optimistically removes the lead from the leads-pool cache immediately.
 * On 409 (race): reverts + emits error for caller to show a toast.
 */
export function useClaimLead() {
  const qc = useQueryClient();

  return useMutation<LeadOut, ApiError, string>({
    mutationFn: (leadId) => api.post<LeadOut>(`/leads/${leadId}/claim`),

    onMutate: async (leadId) => {
      await qc.cancelQueries({ queryKey: ["leads-pool"] });

      // Snapshot all pool cache entries for rollback.
      const snapshots: [unknown[], LeadListOut | undefined][] = [];
      qc.getQueriesData<LeadListOut>({ queryKey: ["leads-pool"] }).forEach(
        ([key, data]) => {
          snapshots.push([key as unknown[], data]);
          if (!data) return;
          qc.setQueryData<LeadListOut>(key as unknown[], {
            ...data,
            items: data.items.filter((l) => l.id !== leadId),
            total: Math.max(0, data.total - 1),
          });
        }
      );
      return { snapshots };
    },

    onError: (_err, _leadId, _context) => {
      // Plan 026: do NOT restore a whole pre-mutation snapshot — with two
      // overlapping claims, restoring a stale snapshot can resurrect a lead
      // the other claim already removed. Just invalidate and let the refetch
      // (onSettled) reconcile to the true server state.
      qc.invalidateQueries({ queryKey: ["leads-pool"] });
    },

    onSuccess: () => {
      // Newly claimed lead is now in the user's pipeline.
      qc.invalidateQueries({ queryKey: ["lead"] });
      qc.invalidateQueries({ queryKey: ["leads"] });
    },

    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["leads-pool"] });
      qc.invalidateQueries({ queryKey: POOL_FACETS_KEY });
    },
  });
}

/**
 * POST /leads/assign — руководитель/админ выдаёт карточки из базы менеджеру.
 * Без optimistic update — результат зависит от того, что реально осталось
 * в пуле на сервере (см. `only_pool`).
 */
export function useAssignLeads() {
  const qc = useQueryClient();
  return useMutation<LeadAssignOut, ApiError, LeadAssignIn>({
    mutationFn: (body) => api.post<LeadAssignOut>("/leads/assign", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["leads-pool"] });
      qc.invalidateQueries({ queryKey: POOL_FACETS_KEY });
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["team-stats"] });
    },
  });
}

/**
 * POST /leads/{id}/unclaim — release the lead back to the workspace pool.
 * Backend rejects with 403 unless the current user is the owner.
 */
export function useUnclaimLead() {
  const qc = useQueryClient();
  return useMutation<LeadOut, ApiError, string>({
    mutationFn: (leadId) => api.post<LeadOut>(`/leads/${leadId}/unclaim`),
    onSuccess: (_data, leadId) => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["leads-pool"] });
      qc.invalidateQueries({ queryKey: POOL_FACETS_KEY });
      qc.invalidateQueries({ queryKey: ["lead", leadId] });
    },
  });
}
