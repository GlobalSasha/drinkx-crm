/** Проект в карточке лида: полоса, кнопки по правам, предложение после перехода. */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { LeadOut, ProjectBrief, Stage } from "@/lib/types";

const h = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  push: vi.fn(),
  call: false,
  otherStage: "",
  me: { id: "me", role: "manager", can_access_lead_pool: true },
}));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, get: h.get, post: h.post } };
});
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: h.push, back: vi.fn() }),
  usePathname: () => "/leads/l1",
  useSearchParams: () => new URLSearchParams(),
}));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => ({ data: h.me }) }));
// Остальная карточка здесь не проверяется.
vi.mock("@/components/lead-card/LeadLeftColumn", () => ({
  LeadLeftColumn: ({ onPipelineMoved }: { onPipelineMoved?: (s: Stage) => void }) => (
    <button type="button" onClick={() => onPipelineMoved?.({ id: "other", name: h.otherStage } as Stage)}>
      другая воронка
    </button>
  ),
}));
vi.mock("@/lib/call-outcome", async () => {
  const actual = await vi.importActual<typeof import("@/lib/call-outcome")>("@/lib/call-outcome");
  return { ...actual, takePendingCall: () => h.call };
});
vi.mock("@/components/lead-card/StagesStepper", () => ({ StagesStepper: () => null }));
vi.mock("@/components/lead-card/feed/UnifiedFeed", () => ({ UnifiedFeed: () => null }));
vi.mock("@/components/lead-card/MobileActionBar", () => ({
  MobileActionBar: ({ stages, onStageSelect }: { stages: Stage[]; onStageSelect: (s: Stage) => void }) =>
    stages.map((s) => (
      <button key={s.id} type="button" onClick={() => onStageSelect(s)}>
        этап {s.name}
      </button>
    )),
}));

import { ApiError } from "@/lib/api-client";
import { LeadCard } from "@/components/lead-card/LeadCard";
import { testProject } from "./test-project";

const stage = (id: string, name: string, position: number, patch: Partial<Stage> = {}) =>
  ({
    id, name, position, pipeline_id: "pipe", color: "#999", rot_days: 0, probability: 10,
    is_won: false, is_lost: false, gate_criteria_json: [], ...patch,
  }) as Stage;
const STAGES = [
  stage("new", "Первый контакт", 0),
  stage("pilot", "Пилотный проект", 1),
  stage("deal", "Договор", 2),
  stage("won", "Выиграно", 3, { is_won: true }),
  stage("lost", "Отказ", 4, { is_lost: true }),
];

const LIVE = testProject({
  status: "running", day: 47, started_on: "2026-11-07", overdue_steps: 1,
  next_step: { name: "Отчёт клиенту", ends_on: "2027-01-25" },
});
const WON = testProject({ id: "p2", status: "won", day: 62, finished_at: "2026-12-01T09:00:00Z" });
const LOST = testProject({ id: "p3", name: "Первая проба", status: "lost", finished_at: "2026-05-01T09:00:00Z" });

let lead: Partial<LeadOut>;
let pipelinesPending: boolean;
let projects: ProjectBrief[] | Promise<ProjectBrief[]> | Error;

function open() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
      <a href="/today">Сегодня</a>
      <LeadCard leadId="l1" />
    </QueryClientProvider>,
  );
}
const strip = () => screen.findByRole("region", { name: "Проект" });
const button = (name: string) => screen.queryByRole("button", { name });
const asked = (path: string) => h.get.mock.calls.filter(([p]) => p === path).length;
const loaded = async () => {
  await screen.findByRole("heading", { level: 1, name: "Ромашка" });
  await waitFor(() => expect(asked("/leads/l1/projects")).toBe(1));
  await waitFor(() => expect(h.get.mock.results.length).toBeGreaterThan(3));
};

beforeEach(() => {
  h.call = false;
  h.otherStage = "Пилот в сети";
  pipelinesPending = false;
  h.me = { id: "me", role: "manager", can_access_lead_pool: true };
  lead = {
    id: "l1", company_name: "Ромашка", pipeline_id: "pipe", stage_id: "new",
    assigned_to: "me", assignment_status: "assigned", created_at: "2026-12-01T09:00:00Z",
  };
  projects = [];
  h.push.mockReset();
  h.post.mockReset().mockImplementation(async (path: string, body: { stage_id: string }) => {
    if (path === "/leads/l1/move-stage") return (lead = { ...lead, stage_id: body.stage_id });
    return testProject();
  });
  h.get.mockReset().mockImplementation(async (path: string) => {
    if (path === "/leads/l1") return lead;
    if (path === "/leads/l1/projects") {
      if (projects instanceof Error) throw projects;
      return projects;
    }
    if (path === "/pipelines" && pipelinesPending) return new Promise(() => {});
    if (path === "/pipelines") return [{ id: "pipe", name: "Продажи", stages: STAGES }];
    if (path.startsWith("/leads/l1/tasks")) {
      return { items: [], next_cursor: null, counts: { total: 0, open: 0, done: 0, overdue: 0 } };
    }
    if (path === "/leads/l1/drive") return { enabled: false };
    if (path.startsWith("/leads/l1/feed")) return { items: [], next_cursor: null };
    if (path === "/users") return { items: [], total: 0 };
    return [];
  });
});

describe("strip", () => {
  it("a live project: status with the day, the deadline, a link; nothing to create", async () => {
    projects = [LIVE, WON];
    open();
    const region = await strip();
    expect(region).toHaveTextContent("Идёт · 47-й день");
    expect(region).toHaveTextContent("Отчёт клиенту, 25 января");
    expect(region).toHaveTextContent("Просрочен этап");
    expect(within(region).getByRole("link", { name: "Открыть проект" })).toHaveAttribute("href", "/projects/p1");
    // Прежний проект — тихой ссылкой, вернуть его при живом нельзя.
    expect(within(region).getByRole("link", { name: "Пилот · Ромашка" })).toHaveAttribute("href", "/projects/p2");
    expect(button("Создать проект")).toBeNull();
    expect(button("Вернуть в работу")).toBeNull();
  });

  it("only finished projects: links, a new one, and the latest can be returned", async () => {
    projects = [LOST, WON];
    open();
    const region = await strip();
    expect(within(region).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual([
      "/projects/p2", "/projects/p3",
    ]);
    expect(button("Создать проект")).toBeInTheDocument();
    await userEvent.click(within(region).getByRole("button", { name: "Вернуть в работу" }));
    expect(h.post).toHaveBeenCalledWith("/projects/p2/resume");
  });

  it("a refused return shows the reason and rereads the projects", async () => {
    projects = [WON];
    h.post.mockRejectedValue(new ApiError(409, { detail: "У лида уже есть незавершённый проект" }));
    open();
    await strip();
    const before = asked("/leads/l1/projects");
    await userEvent.click(button("Вернуть в работу")!);
    expect(await screen.findByText("У лида уже есть незавершённый проект")).toBeInTheDocument();
    await waitFor(() => expect(asked("/leads/l1/projects")).toBeGreaterThan(before));
  });

  it("no projects: only the button in the header", async () => {
    open();
    await loaded();
    expect(await screen.findByRole("button", { name: "Создать проект" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Проект" })).toBeNull();
  });

  it("a failed load says so and offers to repeat, not to create", async () => {
    projects = new ApiError(500, {});
    open();
    expect(await screen.findByText("Не удалось загрузить проекты лида")).toBeInTheDocument();
    expect(button("Создать проект")).toBeNull();
    projects = [LIVE];
    await userEvent.click(button("Повторить")!);
    expect(await strip()).toHaveTextContent("Идёт · 47-й день");
  });

  it("a participant sees the live project and cannot create", async () => {
    lead.assigned_to = "other";
    projects = [LIVE];
    open();
    expect(within(await strip()).getByRole("link", { name: "Открыть проект" })).toBeInTheDocument();
    expect(button("Создать проект")).toBeNull();
  });

  it("a participant sees finished projects without actions", async () => {
    lead.assigned_to = "other";
    projects = [WON];
    open();
    await strip();
    expect(button("Создать проект")).toBeNull();
    expect(button("Вернуть в работу")).toBeNull();
  });

  it("a closed lead has no actions either", async () => {
    lead.stage_id = "won";
    projects = [WON];
    open();
    await strip();
    expect(button("Создать проект")).toBeNull();
    expect(button("Вернуть в работу")).toBeNull();
  });

  it("no actions until the stage is known", async () => {
    pipelinesPending = true;
    projects = [WON];
    open();
    await strip();
    expect(button("Создать проект")).toBeNull();
    expect(button("Вернуть в работу")).toBeNull();
  });

  it("the pool preview does not ask for projects", async () => {
    lead = { ...lead, assigned_to: null, assignment_status: "pool" };
    open();
    expect(await screen.findByRole("button", { name: "Взять себе" })).toBeInTheDocument();
    expect(asked("/leads/l1/projects")).toBe(0);
  });
});

describe("next step", () => {
  const leave = () => userEvent.click(screen.getByRole("link", { name: "Сегодня" }));
  const prompt = () => screen.queryByRole("dialog", { name: "Запланируйте следующий шаг" });

  it("is asked for when no project is live", async () => {
    projects = [WON];
    open();
    await strip();
    expect(await screen.findByText("Нет следующего шага")).toBeInTheDocument();
    await leave();
    expect(prompt()).toBeInTheDocument();
  });

  it("is not asked for while a project is live", async () => {
    projects = [LIVE];
    open();
    await strip();
    expect(screen.queryByText("Нет следующего шага")).toBeNull();
    await leave();
    expect(prompt()).toBeNull();
  });

  it("is not asked for while projects are loading", async () => {
    projects = new Promise(() => {});
    open();
    await loaded();
    await leave();
    expect(prompt()).toBeNull();
    expect(screen.queryByText("Нет следующего шага")).toBeNull();
  });
});

describe("offer after a move to a pilot stage", () => {
  const offer = () => screen.queryByRole("dialog", { name: "Создать проект" });
  async function moveTo(name: string) {
    await userEvent.click(screen.getByRole("button", { name: `этап ${name}` }));
    await userEvent.click(await screen.findByRole("button", { name: "Переместить" }));
    await waitFor(() => expect(button("Переместить")).toBeNull());
  }

  it("comes once per transition, after the stage dialog", async () => {
    open();
    await loaded();
    await moveTo("Пилотный проект");
    expect(await screen.findByRole("dialog", { name: "Создать проект" })).toBeInTheDocument();
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(screen.queryByText(/уже был проект/)).toBeNull();
    const posts = h.post.mock.calls.length;
    await userEvent.click(button("Не сейчас")!);
    expect(offer()).toBeNull();
    expect(h.post).toHaveBeenCalledTimes(posts);
    expect(h.push).not.toHaveBeenCalled();

    // Тот же этап ещё раз — не переход.
    await moveTo("Пилотный проект");
    expect(offer()).toBeNull();
    // На первый этап лид возвращается без окна.
    await userEvent.click(screen.getByRole("button", { name: "этап Первый контакт" }));
    await waitFor(() => expect(lead.stage_id).toBe("new"));
    expect(offer()).toBeNull();
    await moveTo("Пилотный проект");
    expect(await screen.findByRole("dialog", { name: "Создать проект" })).toBeInTheDocument();
  });

  it("comes after a move to a pilot stage of another pipeline", async () => {
    open();
    await loaded();
    await userEvent.click(button("другая воронка")!);
    expect(await screen.findByRole("dialog", { name: "Создать проект" })).toBeInTheDocument();
  });

  it("does not come after a move to another stage of another pipeline", async () => {
    h.otherStage = "Первый контакт";
    open();
    await loaded();
    const before = asked("/leads/l1/projects");
    await userEvent.click(button("другая воронка")!);
    await act(async () => {});
    expect(asked("/leads/l1/projects")).toBe(before);
    expect(offer()).toBeNull();
  });

  it("does not come when there is a finished project to return", async () => {
    projects = [WON];
    open();
    await strip();
    const before = asked("/leads/l1/projects");
    await moveTo("Пилотный проект");
    await waitFor(() => expect(asked("/leads/l1/projects")).toBeGreaterThan(before));
    await act(async () => {});
    expect(offer()).toBeNull();
    expect(button("Вернуть в работу")).toBeInTheDocument();
    expect(button("Создать проект")).toBeInTheDocument();
  });

  it("waits for the call outcome window", async () => {
    open();
    await loaded();
    h.call = true;
    act(() => void window.dispatchEvent(new Event("focus")));
    h.call = false;
    expect(await screen.findByRole("dialog", { name: "Как прошёл звонок?" })).toBeInTheDocument();
    const before = asked("/leads/l1/projects");
    await userEvent.click(button("другая воронка")!);
    await waitFor(() => expect(asked("/leads/l1/projects")).toBeGreaterThan(before));
    await act(async () => {});
    expect(offer()).toBeNull();
    await userEvent.keyboard("{Escape}");
    expect(await screen.findByRole("dialog", { name: "Создать проект" })).toBeInTheDocument();
  });

  it("does not come when a project is live", async () => {
    projects = [LIVE];
    open();
    await strip();
    const before = asked("/leads/l1/projects");
    await moveTo("Пилотный проект");
    await waitFor(() => expect(asked("/leads/l1/projects")).toBeGreaterThan(before));
    expect(offer()).toBeNull();
  });
});
