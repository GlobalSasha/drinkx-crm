/** Перетащили на этап пилота — предлагаем создать проект. */
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import type { LeadListItem, ProjectMark, Stage } from "@/lib/types";

const h = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  drop: (_: unknown) => {},
}));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, get: h.get, post: h.post } };
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@dnd-kit/core", async () => {
  const actual = await vi.importActual<typeof import("@dnd-kit/core")>("@dnd-kit/core");
  return {
    ...actual,
    DndContext: ({ children, onDragEnd }: { children: ReactNode; onDragEnd: (e: unknown) => void }) => {
      h.drop = onDragEnd;
      return children;
    },
    DragOverlay: () => null,
  };
});
vi.mock("./PipelineColumn", () => ({ PipelineColumn: () => null }));

import { ApiError } from "@/lib/api-client";
import { PipelineBoard } from "./PipelineBoard";

const NEW = "00000000-0000-4000-8000-000000000001";
const PILOT = "00000000-0000-4000-8000-000000000002";
const stages = [
  { id: NEW, name: "Первый контакт", position: 0, pipeline_id: "pipe" },
  { id: PILOT, name: "Пилотный проект", position: 1, pipeline_id: "pipe" },
] as Stage[];
const leads = [
  { id: "l1", company_name: "Ромашка", pipeline_id: "pipe", stage_id: NEW },
] as LeadListItem[];
let marks: Record<string, ProjectMark>;
const asked = () => h.get.mock.calls.filter(([p]) => p === "/projects/marks").length;

async function dropOn(stageId: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <PipelineBoard stages={stages} leads={leads} />
    </QueryClientProvider>,
  );
  await waitFor(() => expect(asked()).toBe(1));
  await act(async () => h.drop({ active: { id: "l1" }, over: { id: stageId } }));
  await waitFor(() => expect(asked()).toBeGreaterThan(1));
}
const offer = () => screen.queryByRole("dialog", { name: "Создать проект" });

beforeEach(() => {
  marks = {};
  h.post.mockReset().mockResolvedValue({ id: "l1" });
  h.get.mockReset().mockImplementation(async (path: string) =>
    path === "/projects/marks" ? marks : [{ id: "pipe", name: "Продажи", stages }],
  );
});

it("offers a project; «Не сейчас» does nothing else", async () => {
  await dropOn(PILOT);
  await waitFor(() => expect(offer()).toBeInTheDocument());
  expect(screen.getByLabelText("Название")).toHaveValue("Пилот · Ромашка");
  expect(
    screen.getByText("Если у лида уже был проект, его можно вернуть в работу в карточке лида."),
  ).toBeInTheDocument();
  // Лид уже на этапе пилота.
  expect(screen.queryByRole("checkbox")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Не сейчас" }));
  expect(offer()).toBeNull();
  expect(h.post).toHaveBeenCalledTimes(1);
});

it("no offer when the lead already has a live project", async () => {
  marks = { l1: { project_id: "p1", status: "preparation", day: null } };
  await dropOn(PILOT);
  expect(offer()).toBeNull();
});

it("a refusal is explained in Russian", async () => {
  h.post.mockRejectedValue(
    new ApiError(409, {
      detail: {
        message: "Stage transition blocked by gate criteria",
        violations: [{ code: "economic_buyer_required", message: "Economic Buyer", hard: false }],
      },
    }),
  );
  await dropOn(PILOT);
  expect(
    await screen.findByText("Заблокировано: Не указан контакт, который принимает решение о покупке"),
  ).toBeInTheDocument();
});

it("no offer after a refused move", async () => {
  h.post.mockRejectedValue(new Error("x"));
  await dropOn(PILOT);
  expect(offer()).toBeNull();
});
