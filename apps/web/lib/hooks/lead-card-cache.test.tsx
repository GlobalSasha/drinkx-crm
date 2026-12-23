/**
 * План 030: кэши карточки лида и страницы компании.
 *
 * BUG-15. `useMoveStage` сбрасывал только списки `["leads"]`. Карточка лида
 * читает `["lead", id]`, время на этапах — `["stage-durations", id]`, ленту —
 * `["feed", id]`: после смены этапа она оставалась на старом.
 *
 * BUG-17. Лид, созданный со страницы компании, не появлялся в её списке:
 * `["company", id]` не сбрасывался.
 */
import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";

const { apiPost } = vi.hoisted(() => ({ apiPost: vi.fn() }));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, post: apiPost } };
});

import { ApiError } from "@/lib/api-client";
import { useMergeLeads, useMergePair } from "./use-lead-duplicates";
import { useCreateLead, useMoveStage, useTransferLead } from "./use-leads";

const LEAD = "lead-1";

function setup() {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const spy = vi.spyOn(qc, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
  return { qc, spy, wrapper };
}

function invalidatedKeys(spy: { mock: { calls: unknown[][] } }): string[] {
  return spy.mock.calls.map(([arg]) =>
    JSON.stringify((arg as { queryKey?: unknown } | undefined)?.queryKey),
  );
}

beforeEach(() => {
  apiPost.mockReset();
});

describe("useMoveStage", () => {
  it("кладёт ответ в кэш карточки и сбрасывает всё, где виден этап", async () => {
    const moved = { id: LEAD, stage_id: "stage-2" };
    apiPost.mockResolvedValue(moved);
    const { qc, spy, wrapper } = setup();
    qc.setQueryData(["lead", LEAD], { id: LEAD, stage_id: "stage-1" });

    const { result } = renderHook(() => useMoveStage(), { wrapper });
    result.current.mutate({ leadId: LEAD, body: { stage_id: "stage-2" } });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(qc.getQueryData(["lead", LEAD])).toEqual(moved);
    const keys = invalidatedKeys(spy);
    for (const key of [
      ["leads"],
      ["lead", LEAD],
      ["stage-durations", LEAD],
      ["feed", LEAD],
      // Закрыли лид — закрылся и его проект.
      ["project-marks"],
      ["lead-projects", LEAD],
      ["projects"],
      ["project"],
    ]) {
      expect(keys).toContain(JSON.stringify(key));
    }
  });

  it("при отказе карточку не переписывает, но перечитывает", async () => {
    apiPost.mockRejectedValue(new ApiError(409, { detail: { message: "Blocked" } }));
    const { qc, spy, wrapper } = setup();
    const before = { id: LEAD, stage_id: "stage-1" };
    qc.setQueryData(["lead", LEAD], before);

    const { result } = renderHook(() => useMoveStage(), { wrapper });
    result.current.mutate({ leadId: LEAD, body: { stage_id: "stage-2" } });
    await waitFor(() => expect(result.current.isError).toBe(true));

    expect(qc.getQueryData(["lead", LEAD])).toEqual(before);
    expect(invalidatedKeys(spy)).toContain(JSON.stringify(["lead", LEAD]));
  });
});

describe("useCreateLead", () => {
  it("шлёт company_id и сбрасывает кэш этой компании", async () => {
    apiPost.mockResolvedValue({ id: "lead-2" });
    const { spy, wrapper } = setup();

    const { result } = renderHook(() => useCreateLead(), { wrapper });
    result.current.mutate({ company_name: "Ромашка", company_id: "co-1" });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(apiPost).toHaveBeenCalledWith("/leads", {
      company_name: "Ромашка",
      company_id: "co-1",
    });
    const keys = invalidatedKeys(spy);
    expect(keys).toContain(JSON.stringify(["leads"]));
    expect(keys).toContain(JSON.stringify(["company", "co-1"]));
  });

  it("без компании кэш компаний не трогает", async () => {
    apiPost.mockResolvedValue({ id: "lead-2" });
    const { spy, wrapper } = setup();

    const { result } = renderHook(() => useCreateLead(), { wrapper });
    result.current.mutate({ company_name: "Ромашка" });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(invalidatedKeys(spy).some((k) => k.includes("company"))).toBe(false);
  });
});

it.each([
  ["передача", () => useTransferLead(), { leadId: LEAD, to_user_id: "u2" }],
  ["слияние в карточке", () => useMergeLeads(LEAD), ["lead-2"]],
  ["слияние пары", () => useMergePair(), { masterId: LEAD, duplicateId: "lead-2" }],
])("%s сбрасывает проекты", async (_name, hook, vars) => {
  apiPost.mockResolvedValue({ id: LEAD });
  const { spy, wrapper } = setup();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const { result } = renderHook(hook as () => any, { wrapper });
  result.current.mutate(vars);
  await waitFor(() => expect(result.current.isSuccess).toBe(true));
  const keys = invalidatedKeys(spy);
  for (const key of [["projects"], ["project"], ["project-marks"]]) {
    expect(keys).toContain(JSON.stringify(key));
  }
});
