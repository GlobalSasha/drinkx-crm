/** Каждая запись кладёт свежий проект в кэш и обновляет всё, где он виден. */
import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, ...http } };
});

import { ApiError } from "@/lib/api-client";
import {
  useAddProjectPoint,
  useAddProjectStep,
  useConvertProject,
  useCreateProject,
  useDeclineProject,
  useDeleteProject,
  useDeleteProjectPoint,
  useDeleteProjectStep,
  useLaunchProject,
  useLeadProjects,
  useProject,
  useProjectMarks,
  useProjectPeople,
  useProjects,
  useResumeProject,
  useUpdateProject,
  useUpdateProjectPoint,
  useUpdateProjectStep,
} from "./use-projects";

const PROJECT = { id: "p1", lead_id: "l1", name: "Пилот" };
const SHARED = [
  ["projects"],
  ["project-marks"],
  ["project-people"],
  ["lead-projects", "l1"],
  ["lead", "l1"],
  ["leads"],
  ["leads-pool"],
  ["feed", "l1"],
  ["stage-durations", "l1"],
];

function setup() {
  const qc = new QueryClient({
    defaultOptions: { mutations: { retry: false }, queries: { retry: false } },
  });
  const spy = vi.spyOn(qc, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
  return { qc, wrapper, keys: () => spy.mock.calls.map(([arg]) => arg?.queryKey) };
}

beforeEach(() => {
  for (const fn of Object.values(http)) fn.mockReset().mockResolvedValue(PROJECT);
});

const convert = { deal_items: [], commercial_model: "sale" as const };
const decline = { reason: "Дорого", close_lead: false };
const launch = { started_on: "2026-03-08", working_point_ids: ["pt1"] };

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const WRITES: [string, () => any, unknown, "post" | "patch" | "delete", string, unknown?][] = [
  ["create", () => useCreateProject("l1"), { name: "Пилот", move_to_pilot: true }, "post", "/leads/l1/projects", { name: "Пилот", move_to_pilot: true }],
  ["patch", () => useUpdateProject("p1"), { name: "Б" }, "patch", "/projects/p1", { name: "Б" }],
  ["add step", () => useAddProjectStep("p1"), { name: "Меню" }, "post", "/projects/p1/steps", { name: "Меню" }],
  ["patch step", () => useUpdateProjectStep("p1"), { stepId: "s1", body: { ends_on: null } }, "patch", "/projects/p1/steps/s1", { ends_on: null }],
  ["delete step", () => useDeleteProjectStep("p1"), "s1", "delete", "/projects/p1/steps/s1"],
  ["add point", () => useAddProjectPoint("p1"), { name: "Склад" }, "post", "/projects/p1/points", { name: "Склад" }],
  ["patch point", () => useUpdateProjectPoint("p1"), { pointId: "pt1", body: { status: "ready" } }, "patch", "/projects/p1/points/pt1", { status: "ready" }],
  ["delete point", () => useDeleteProjectPoint("p1"), "pt1", "delete", "/projects/p1/points/pt1"],
  ["launch", () => useLaunchProject("p1"), launch, "post", "/projects/p1/launch", launch],
  ["convert", () => useConvertProject("p1"), convert, "post", "/projects/p1/convert", convert],
  ["decline", () => useDeclineProject("p1"), decline, "post", "/projects/p1/decline", decline],
  ["resume", () => useResumeProject("p1"), undefined, "post", "/projects/p1/resume"],
];

describe.each(WRITES)("%s", (_name, hook, vars, method, path, body) => {
  it("calls its route, stores the project and refreshes every view of it", async () => {
    const { qc, wrapper, keys } = setup();
    const { result } = renderHook(hook, { wrapper });
    await act(() => result.current.mutateAsync(vars));

    expect(http[method]).toHaveBeenCalledWith(...(body === undefined ? [path] : [path, body]));
    expect(qc.getQueryData(["project", "p1"])).toEqual(PROJECT);
    expect(keys()).toEqual(expect.arrayContaining(SHARED));
  });
});

it("delete drops the project and refreshes the rest", async () => {
  http.delete.mockResolvedValue(null);
  const { qc, wrapper, keys } = setup();
  qc.setQueryData(["project", "p1"], PROJECT);
  const { result } = renderHook(() => useDeleteProject(), { wrapper });
  await act(() => result.current.mutateAsync({ projectId: "p1", leadId: "l1" }));

  expect(http.delete).toHaveBeenCalledWith("/projects/p1");
  expect(qc.getQueryData(["project", "p1"])).toBeUndefined();
  expect(keys()).toEqual(expect.arrayContaining(SHARED));
});

it.each([403, 404, 409])("a delete refused with %s rereads the project", async (status) => {
  http.delete.mockRejectedValue(new ApiError(status, { detail: "x" }));
  const { qc, wrapper, keys } = setup();
  qc.setQueryData(["project", "p1"], PROJECT);
  const { result } = renderHook(() => useDeleteProject(), { wrapper });
  await act(() => result.current.mutateAsync({ projectId: "p1", leadId: "l1" }).catch(() => {}));
  expect(keys()).toEqual(expect.arrayContaining([["project", "p1"], ...SHARED]));
});

it.each([
  ["create", () => useCreateProject("l1"), { name: "Пилот", move_to_pilot: false }],
  ["resume from the lead card", () => useResumeProject("p1", "l1"), undefined],
])("%s refused with 409 rereads the lead's projects", async (_name, hook, vars) => {
  http.post.mockRejectedValue(new ApiError(409, { detail: "x" }));
  const { wrapper, keys } = setup();
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const { result } = renderHook(hook as () => any, { wrapper });
  await act(() => result.current.mutateAsync(vars).catch(() => {}));
  expect(keys()).toEqual(expect.arrayContaining([["lead-projects", "l1"], ["project-marks"]]));
});

describe("reads", () => {
  it.each([
    ["list", () => useProjects("active"), "/projects?tab=active"],
    ["list of a manager", () => useProjects("finished", "u1"), "/projects?tab=finished&manager_id=u1"],
    ["project", () => useProject("p1"), "/projects/p1"],
    ["lead", () => useLeadProjects("l1", true), "/leads/l1/projects"],
    ["marks", () => useProjectMarks(), "/projects/marks"],
    ["people", () => useProjectPeople(), "/projects/people"],
  ])("%s", async (_name, hook, path) => {
    const { wrapper } = setup();
    const { result } = renderHook(hook as () => { isSuccess: boolean }, { wrapper });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(http.get.mock.calls[0][0]).toBe(path);
  });

  it("does not ask for lead projects when disabled", () => {
    const { wrapper } = setup();
    renderHook(() => useLeadProjects("l1", false), { wrapper });
    expect(http.get).not.toHaveBeenCalled();
  });
});
