/**
 * BUG-49: доска воронки.
 *  - запрос лидов уходил до того, как известны роль и воронка, и тут же
 *    выбрасывался;
 *  - поиск запрашивал все страницы на каждую букву;
 *  - счётчики в фильтрах считали и проигранные сделки, которых на доске нет.
 */
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { LeadListItem } from "@/lib/types";

const h = vi.hoisted(() => ({
  me: { data: undefined as unknown, isLoading: true, isError: false },
  pipelines: { data: undefined as unknown, isLoading: true, isError: false },
  allLeadsCalls: [] as Array<{ filters: Record<string, unknown>; options?: { enabled?: boolean } }>,
  leads: [] as LeadListItem[],
  headerLeads: [] as LeadListItem[][],
  search: "",
  replace: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: h.replace }),
  usePathname: () => "/pipeline",
  useSearchParams: () => new URLSearchParams(h.search),
}));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => h.me }));
vi.mock("@/lib/hooks/use-pipelines", () => ({ usePipelines: () => h.pipelines }));
vi.mock("@/lib/hooks/use-users", () => ({ useUsers: () => ({ data: { items: [] } }) }));
vi.mock("@/lib/hooks/use-leads", () => ({
  useAllLeads: (filters: Record<string, unknown>, options?: { enabled?: boolean }) => {
    h.allLeadsCalls.push({ filters, options });
    return {
      data: { items: h.leads, total: h.leads.length },
      isLoading: false,
      isError: false,
    };
  },
}));
vi.mock("@/components/pipeline/PipelineHeader", () => ({
  PipelineHeader: ({ leads }: { leads: LeadListItem[] }) => {
    h.headerLeads.push(leads);
    return null;
  },
}));
vi.mock("@/components/pipeline/PipelineBoard", () => ({ PipelineBoard: () => null }));
vi.mock("@/components/pipeline/PipelineList", () => ({ PipelineList: () => null }));
vi.mock("@/components/pipeline/SprintModal", () => ({ SprintModal: () => null }));
vi.mock("@/lib/hooks/use-lead-duplicates", () => ({ useDuplicatePairs: () => ({ data: [] }) }));
vi.mock("@/lib/hooks/use-projects", () => ({ useProjectMarks: () => ({ data: {} }) }));
vi.mock("@/components/pipeline/CreateLeadModal", () => ({ CreateLeadModal: () => null }));
vi.mock("@/components/pipeline/OwnerScopeDropdown", () => ({ OwnerScopeDropdown: () => null, PARTICIPATING_SCOPE: "participating" }));

import PipelinePage from "./page";
import { usePipelineStore } from "@/lib/store/pipeline-store";

const PIPELINE = {
  id: "p1",
  stages: [
    { id: "s-open", is_lost: false },
    { id: "s-lost", is_lost: true },
  ],
};

function lead(id: string, stage_id: string): LeadListItem {
  return { id, stage_id, segment: "Ритейл", city: "Москва", country: "Россия" } as unknown as LeadListItem;
}

function ready() {
  h.me = {
    data: { id: "me", role: "manager", workspace: { default_pipeline_id: "p1" } },
    isLoading: false,
    isError: false,
  };
  h.pipelines = { data: [PIPELINE], isLoading: false, isError: false };
}

describe("/pipeline — запросы и счётчики", () => {
  beforeEach(() => {
    h.me = { data: undefined, isLoading: true, isError: false };
    h.pipelines = { data: undefined, isLoading: true, isError: false };
    h.allLeadsCalls.length = 0;
    h.headerLeads.length = 0;
    h.leads = [];
    h.search = "";
    h.replace.mockClear();
    usePipelineStore.setState((s) => ({ filters: { ...s.filters, q: "" } }));
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it("пока роль и воронка неизвестны — лиды не запрашиваются", () => {
    render(<PipelinePage />);
    expect(h.allLeadsCalls.length).toBeGreaterThan(0);
    expect(h.allLeadsCalls.every((c) => c.options?.enabled === false)).toBe(true);
  });

  it("роль и воронка известны — запрос по этой воронке", () => {
    ready();
    render(<PipelinePage />);
    const last = h.allLeadsCalls.at(-1)!;
    expect(last.options?.enabled).toBe(true);
    expect(last.filters.pipeline_id).toBe("p1");
  });

  it("«Мои» — только где я ответственный, без лидов-участий", () => {
    ready();
    render(<PipelinePage />);
    expect(h.allLeadsCalls.at(-1)!.filters.participation).toBe("owned");
  });

  it("проигранные не попадают в счётчики фильтров", () => {
    ready();
    h.leads = [lead("a", "s-open"), lead("b", "s-lost")];
    render(<PipelinePage />);
    expect(h.headerLeads.at(-1)!.map((l) => l.id)).toEqual(["a"]);
  });

  it("?filter=rotting оставляет только застрявших, «Показать все» снимает отбор", () => {
    ready();
    h.search = "assigned_to=u2&filter=rotting";
    h.leads = [
      { ...lead("stuck", "s-open"), is_rotting_stage: true },
      { ...lead("ok", "s-open"), is_rotting_stage: false },
    ];
    render(<PipelinePage />);
    expect(h.headerLeads.at(-1)!.map((l) => l.id)).toEqual(["stuck"]);
    fireEvent.click(screen.getByRole("button", { name: "Показать все" }));
    expect(h.replace).toHaveBeenCalledWith("/pipeline?assigned_to=u2", { scroll: false });
  });

  it("?pipeline открывает воронку этапа и убирается из адреса", () => {
    ready();
    h.me = { ...h.me, data: { id: "me", role: "manager", workspace: { id: "w", default_pipeline_id: "p1" } } };
    h.pipelines = { ...h.pipelines, data: [PIPELINE, { id: "p2", stages: [] }] };
    h.search = "stage=s9&pipeline=p2";
    render(<PipelinePage />);
    expect(h.allLeadsCalls.at(-1)!.filters.pipeline_id).toBe("p2");
    expect(h.replace).toHaveBeenCalledWith("/pipeline?stage=s9", { scroll: false });
    usePipelineStore.setState({ selectedPipelineId: null });
  });

  it("поиск уходит на сервер с задержкой, а не на каждую букву", () => {
    vi.useFakeTimers();
    ready();
    render(<PipelinePage />);
    act(() => usePipelineStore.getState().setQ("К"));
    act(() => usePipelineStore.getState().setQ("Ко"));
    act(() => usePipelineStore.getState().setQ("Кофе"));
    expect(h.allLeadsCalls.some((c) => c.filters.q)).toBe(false);

    act(() => {
      vi.advanceTimersByTime(300);
    });
    const queries = h.allLeadsCalls.map((c) => c.filters.q).filter(Boolean);
    expect(new Set(queries)).toEqual(new Set(["Кофе"]));
  });
});
