/** Окно «Создать проект»: что уходит на сервер и что делать, если этап не пускает. */
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import type { Stage } from "@/lib/types";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), push: vi.fn() }));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, get: h.get, post: h.post } };
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: h.push }) }));

import { ApiError } from "@/lib/api-client";
import { CreateProjectModal } from "./CreateProjectModal";
import { testProject } from "./test-project";

const stage = (id: string, name: string, position: number) =>
  ({ id, name, position, pipeline_id: "pipe", is_won: false, is_lost: false }) as Stage;
const STAGES = [stage("new", "Первый контакт", 0), stage("pilot", "Пилотный проект", 5), stage("deal", "Договор", 8)];
const onClose = vi.fn();

let rerender: (stageId: string) => void;
async function open(stageId = "new", stages = STAGES) {
  h.get.mockResolvedValue([{ id: "pipe", name: "Продажи", stages }]);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const modal = (stage_id: string) => (
    <QueryClientProvider client={client}>
      <CreateProjectModal
        lead={{ id: "l1", company_name: "Ромашка", pipeline_id: "pipe", stage_id }}
        onClose={onClose}
      />
    </QueryClientProvider>
  );
  const view = render(modal(stageId));
  rerender = (next) => view.rerender(modal(next));
  await screen.findByLabelText("Название");
  await waitFor(() => expect(client.isFetching()).toBe(0));
}
const click = (name: string) => userEvent.click(screen.getByRole("button", { name }));
const move = () => screen.queryByRole("checkbox", { name: "Перевести лид на этап «Пилотный проект»" });
const gate = (hard = false) =>
  new ApiError(409, {
    detail: {
      message: "Stage transition blocked by gate criteria",
      violations: [{ code: "economic_buyer_required", message: "Economic Buyer", hard }],
    },
  });
const REASON = "Почему продолжаем без этого";

beforeEach(() => {
  onClose.mockReset();
  h.get.mockReset();
  h.push.mockReset();
  h.post.mockReset().mockResolvedValue(testProject({ id: "p9" }));
});

it("creates with the suggested name, moves the lead and opens the project", async () => {
  await open();
  expect(screen.getByLabelText("Название")).toHaveValue("Пилот · Ромашка");
  expect(move()).toBeChecked();
  await click("Создать проект");
  expect(h.post.mock.calls).toEqual([
    ["/leads/l1/projects", { name: "Пилот · Ромашка", planned_start: null, move_to_pilot: true }],
  ]);
  await waitFor(() => expect(h.push).toHaveBeenCalledWith("/projects/p9"));
});

it("sends the typed name and date, and leaves the lead in place when unticked", async () => {
  await open();
  await userEvent.clear(screen.getByLabelText("Название"));
  await userEvent.type(screen.getByLabelText("Название"), "Проба");
  await userEvent.type(screen.getByLabelText(/Плановая дата запуска/), "2027-02-01");
  await userEvent.click(move()!);
  await click("Создать проект");
  expect(h.post).toHaveBeenCalledWith("/leads/l1/projects", {
    name: "Проба", planned_start: "2027-02-01", move_to_pilot: false,
  });
});

it.each([
  ["already on the pilot stage", "pilot", STAGES],
  ["further than the pilot stage", "deal", STAGES],
  ["no pilot stage in the pipeline", "new", [STAGES[0], STAGES[2]]],
])("%s: nothing to move", async (_, stageId, stages) => {
  await open(stageId, stages);
  expect(screen.queryByRole("checkbox")).toBeNull();
  await click("Создать проект");
  expect(h.post).toHaveBeenCalledWith("/leads/l1/projects", expect.objectContaining({ move_to_pilot: false }));
});

it("gate refusal: with a reason the lead moves first, then the project is created", async () => {
  h.post.mockRejectedValueOnce(gate());
  await open();
  await userEvent.type(screen.getByLabelText("Название"), " 2");
  await click("Создать проект");
  expect(await screen.findByText("Не указан контакт, который принимает решение о покупке")).toBeInTheDocument();
  expect(h.push).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Название")).toHaveValue("Пилот · Ромашка 2");

  await click("Перевести и создать");
  expect(h.post).toHaveBeenCalledTimes(1);
  await userEvent.type(screen.getByLabelText(REASON), "ЛПР в отпуске");
  await click("Перевести и создать");
  await waitFor(() => expect(h.push).toHaveBeenCalledWith("/projects/p9"));
  expect(h.post.mock.calls.slice(1)).toEqual([
    ["/leads/l1/move-stage", { stage_id: "pilot", gate_skipped: true, skip_reason: "ЛПР в отпуске" }],
    ["/leads/l1/projects", { name: "Пилот · Ромашка 2", planned_start: null, move_to_pilot: false }],
  ]);
});

it("gate refusal: the project can be created without moving the lead", async () => {
  h.post.mockRejectedValueOnce(gate());
  await open();
  await click("Создать проект");
  await screen.findByLabelText(REASON);
  await click("Создать, не переводя лид");
  await waitFor(() => expect(h.push).toHaveBeenCalledWith("/projects/p9"));
  expect(h.post.mock.calls.slice(1)).toEqual([
    ["/leads/l1/projects", { name: "Пилот · Ромашка", planned_start: null, move_to_pilot: false }],
  ]);
});

it("a hard refusal leaves only creating without the move", async () => {
  h.post.mockRejectedValueOnce(gate(true));
  await open();
  await click("Создать проект");
  expect(await screen.findByRole("button", { name: "Создать, не переводя лид" })).toBeInTheDocument();
  expect(screen.queryByLabelText(REASON)).toBeNull();
  expect(screen.queryByRole("button", { name: "Перевести и создать" })).toBeNull();
});

it("if the lead moved but creating failed, a retry only creates", async () => {
  h.post
    .mockRejectedValueOnce(gate())
    .mockResolvedValueOnce({ id: "l1", stage_id: "pilot" })
    .mockRejectedValueOnce(new TypeError("Failed to fetch"));
  await open();
  await click("Создать проект");
  await userEvent.type(await screen.findByLabelText(REASON), "ЛПР в отпуске");
  await click("Перевести и создать");
  expect(await screen.findByText(/Не удалось сохранить/)).toBeInTheDocument();
  expect(screen.getByText("Лид уже на этапе «Пилотный проект»")).toBeInTheDocument();
  await click("Создать проект");
  await waitFor(() => expect(h.push).toHaveBeenCalledWith("/projects/p9"));
  expect(h.post.mock.calls.map(([path]) => path)).toEqual([
    "/leads/l1/projects", "/leads/l1/move-stage", "/leads/l1/projects", "/leads/l1/projects",
  ]);
});

it("a conflict is shown in the server's words", async () => {
  h.post.mockRejectedValue(new ApiError(409, { detail: "У лида уже есть незавершённый проект" }));
  await open();
  await click("Создать проект");
  expect(await screen.findByText("У лида уже есть незавершённый проект")).toBeInTheDocument();
  expect(screen.queryByText(/не проходит проверку/)).toBeNull();
});

it("if the lead moved but the reply was lost, the refusal goes away", async () => {
  h.post.mockRejectedValueOnce(gate()).mockRejectedValueOnce(new TypeError("Failed to fetch"));
  await open();
  await click("Создать проект");
  await userEvent.type(await screen.findByLabelText(REASON), "ЛПР в отпуске");
  await click("Перевести и создать");
  await screen.findByText(/Не удалось сохранить/);
  // Карточка перечиталась: лид уже на пилоте.
  rerender("pilot");
  expect(screen.queryByText(/не проходит проверку/)).toBeNull();
  expect(screen.queryByLabelText(REASON)).toBeNull();
  await click("Создать проект");
  expect(h.post).toHaveBeenLastCalledWith("/leads/l1/projects", {
    name: "Пилот · Ромашка", planned_start: null, move_to_pilot: false,
  });
});
