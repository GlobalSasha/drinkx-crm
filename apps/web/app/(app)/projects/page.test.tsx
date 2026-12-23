/** Раздел «Проекты»: что видно в строке, кому виден фильтр, что помнит адрес. */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ProjectBrief } from "@/lib/types";

const h = vi.hoisted(() => ({
  get: vi.fn(),
  push: vi.fn(),
  role: "manager",
  meReady: true,
  usersReady: true,
}));

vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, get: h.get } };
});
// Как в Next: history.replaceState сам обновляет useSearchParams.
vi.mock("next/navigation", async () => {
  const { useSyncExternalStore } = await vi.importActual<typeof import("react")>("react");
  const subscribe = (cb: () => void) => {
    window.addEventListener("test-url", cb);
    return () => window.removeEventListener("test-url", cb);
  };
  return {
    useRouter: () => ({ push: h.push }),
    useSearchParams: () =>
      new URLSearchParams(useSyncExternalStore(subscribe, () => window.location.search)),
  };
});
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => ({ data: h.meReady ? { id: "me", role: h.role } : undefined }),
}));
vi.mock("@/lib/hooks/use-users", () => ({
  useUsers: () => ({
    isPending: !h.usersReady,
    data: h.usersReady
      ? { items: [{ id: "u1", name: "Анна", email: "a@example.com", role: "manager" }] }
      : undefined,
  }),
}));

import { ApiError } from "@/lib/api-client";
import ProjectsPage from "./page";

function project(patch: Partial<ProjectBrief> = {}): ProjectBrief {
  return {
    id: "p1",
    lead_id: "l1",
    company_name: "Ромашка",
    manager_id: "u1",
    manager_name: "Анна",
    name: "Пилот · Ромашка",
    status: "running",
    day: 47,
    planned_start: null,
    started_on: "2026-03-08",
    finished_at: null,
    created_at: "2026-02-02T09:00:00Z",
    overdue_steps: 0,
    next_step: null,
    problems: [],
    no_dates: false,
    steps: [],
    ...patch,
  };
}

const LATE = project({
  overdue_steps: 2,
  next_step: { name: "Документы", ends_on: "2020-04-19" },
  problems: [{ point: "Склад", problem: "нет розетки" }],
});
const UNDATED = project({
  id: "p2",
  company_name: "Василёк",
  name: "Кофе в офисах",
  status: "preparation",
  day: null,
  started_on: null,
  no_dates: true,
});

let desktop: boolean;
let widthChanged: () => void;

function open(url = "/projects") {
  window.history.replaceState(null, "", url);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const page = () => (
    <QueryClientProvider client={client}>
      <ProjectsPage />
    </QueryClientProvider>
  );
  const { rerender } = render(page());
  return { rerender: () => rerender(page()) };
}

const serve = (...items: ProjectBrief[]) => h.get.mockResolvedValue({ items });
const timeline = () => screen.queryByRole("region", { name: "Шкала сроков" });

beforeEach(() => {
  h.get.mockReset();
  h.push.mockReset();
  h.role = "manager";
  h.meReady = true;
  h.usersReady = true;
  desktop = false;
  window.matchMedia = vi.fn().mockImplementation(() => ({
    get matches() {
      return desktop;
    },
    addEventListener: (_: string, cb: () => void) => (widthChanged = cb),
    removeEventListener: vi.fn(),
  }));
  const replace = window.history.replaceState.bind(window.history);
  vi.spyOn(window.history, "replaceState").mockImplementation((...args) => {
    replace(...args);
    window.dispatchEvent(new Event("test-url"));
  });
});
afterEach(() => vi.restoreAllMocks());

describe("states", () => {
  it("shows loading, then where projects come from when there are none", async () => {
    serve();
    open();
    expect(screen.getByRole("status")).toHaveTextContent("Загружаем проекты…");
    expect(await screen.findByText("Проектов пока нет")).toBeInTheDocument();
    expect(screen.getByText("Проект создаётся из карточки лида")).toBeInTheDocument();
  });

  it("has its own empty text for finished projects", async () => {
    serve();
    open("/projects?tab=finished");
    expect(await screen.findByText("Завершённых проектов пока нет")).toBeInTheDocument();
    expect(h.get).toHaveBeenCalledWith("/projects?tab=finished");
  });

  it("shows a load error and retries", async () => {
    h.get.mockRejectedValueOnce(new ApiError(500, null));
    open();
    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось загрузить проекты");
    serve(LATE);
    await userEvent.click(screen.getByRole("button", { name: "Повторить" }));
    expect(await screen.findByText("Ромашка")).toBeInTheDocument();
  });
});

describe.each([
  ["list on a phone", false, "link"],
  ["timeline on a computer", true, "button"],
] as const)("%s", (_name, isDesktop, role) => {
  beforeEach(() => {
    desktop = isDesktop;
  });

  it("shows what needs attention, in the server order", async () => {
    h.role = "head";
    serve(LATE, UNDATED);
    open();
    const late = await screen.findByRole(role, { name: /Ромашка/ });
    for (const text of [
      "Идёт · 47-й день",
      "Срок: Документы, 19 апреля 2020",
      "Склад: нет розетки",
      "Анна",
    ]) {
      expect(within(late).getByText(text)).toBeInTheDocument();
    }
    expect(within(late).queryByText("Пилот · Ромашка")).toBeNull();
    expect(within(late).queryByText("Нет сроков")).toBeNull();

    const undated = screen.getByRole(role, { name: /Василёк/ });
    for (const text of ["Кофе в офисах", "Подготовка", "Нет сроков"]) {
      expect(within(undated).getByText(text)).toBeInTheDocument();
    }
    expect(late.compareDocumentPosition(undated)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("does not repeat the manager to themselves", async () => {
    serve(LATE);
    open();
    await screen.findByText("Ромашка");
    expect(screen.queryByText("Анна")).toBeNull();
  });
});

describe("overdue steps", () => {
  it("are counted in the list", async () => {
    serve(LATE);
    open();
    expect(await screen.findByText("Просрочено 2 этапа")).toBeInTheDocument();
  });

  it("are named in the timeline", async () => {
    desktop = true;
    const late = { name: "Документы", starts_on: null, ends_on: "2026-04-01", responsible: null, done: false, overdue: true };
    serve(project({ overdue_steps: 1, steps: [{ id: "s1", ...late }] }));
    open();
    expect(await screen.findByText("Просрочен этап")).toBeInTheDocument();
  });
});

it("the list tells the planned launch of a project in preparation", async () => {
  serve({ ...UNDATED, planned_start: "2020-03-08", no_dates: false });
  open();
  expect(await screen.findByText("Запуск: 8 марта 2020")).toBeInTheDocument();
});

describe("opening a project", () => {
  it("the list row is a link", async () => {
    serve(LATE);
    open();
    expect(await screen.findByRole("link", { name: /Ромашка/ })).toHaveAttribute("href", "/projects/p1");
  });

  it("the timeline row navigates", async () => {
    desktop = true;
    serve(LATE);
    open();
    await userEvent.click(await screen.findByRole("button", { name: /Ромашка/ }));
    expect(h.push).toHaveBeenCalledWith("/projects/p1");
  });
});

describe("view", () => {
  it("is the timeline on a computer, the list by choice, and the address remembers it", async () => {
    desktop = true;
    serve(LATE);
    open();
    await screen.findByText("Ромашка");
    expect(timeline()).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Список" }));
    expect(timeline()).toBeNull();
    expect(window.location.search).toBe("?view=list");

    await userEvent.click(screen.getByRole("button", { name: "Шкала" }));
    expect(timeline()).toBeInTheDocument();
    expect(window.location.search).toBe("");
  });

  it("is always the list on a phone and follows the screen width", async () => {
    serve(LATE);
    open();
    await screen.findByText("Ромашка");
    expect(timeline()).toBeNull();
    desktop = true;
    act(() => widthChanged());
    expect(timeline()).toBeInTheDocument();
  });
});

describe("tabs and the manager filter", () => {
  it("a manager has no filter", async () => {
    serve(LATE);
    open();
    await screen.findByText("Ромашка");
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it.each(["head", "admin"])("%s filters by manager and keeps it across tabs", async (role) => {
    h.role = role;
    serve();
    open();
    const filter = await screen.findByRole("combobox", { name: "Менеджер" });
    await userEvent.selectOptions(filter, "u1");
    await waitFor(() =>
      expect(h.get).toHaveBeenLastCalledWith("/projects?tab=active&manager_id=u1"),
    );
    expect(await screen.findByText("У этого менеджера нет проектов в работе")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Завершённые" }));
    await waitFor(() =>
      expect(h.get).toHaveBeenLastCalledWith("/projects?tab=finished&manager_id=u1"),
    );
    expect(window.location.search).toBe("?manager=u1&tab=finished");
    expect(await screen.findByText("У этого менеджера нет завершённых проектов")).toBeInTheDocument();
  });

  it("waits for the role and the staff list before asking for a filtered list", async () => {
    h.role = "head";
    h.meReady = h.usersReady = false;
    serve(LATE);
    const { rerender } = open("/projects?manager=u1");
    expect(screen.getByRole("status")).toHaveTextContent("Загружаем проекты…");
    h.meReady = true;
    rerender();
    expect(screen.getByRole("status")).toHaveTextContent("Загружаем проекты…");
    expect(h.get).not.toHaveBeenCalled();
    h.usersReady = true;
    rerender();
    expect(await screen.findByText("Ромашка")).toBeInTheDocument();
    expect(h.get.mock.calls).toEqual([["/projects?tab=active&manager_id=u1"]]);
  });

  it.each(["gone", "00000000-0000-0000-0000-000000000009"])(
    "drops an unknown manager from the address: %s",
    async (id) => {
      h.role = "head";
      serve(LATE);
      open(`/projects?view=list&manager=${id}`);
      expect(await screen.findByText("Ромашка")).toBeInTheDocument();
      expect(screen.getByRole("combobox")).toHaveValue("");
      expect(window.location.search).toBe("?view=list");
      expect(h.get.mock.calls).toEqual([["/projects?tab=active"]]);
    },
  );

  it("ignores the filter in a manager's address", async () => {
    h.usersReady = false;
    serve(LATE);
    open("/projects?manager=u1");
    expect(await screen.findByText("Ромашка")).toBeInTheDocument();
    expect(window.location.search).toBe("");
    expect(h.get.mock.calls).toEqual([["/projects?tab=active"]]);
  });

  it("restores everything from the address", async () => {
    h.role = "head";
    desktop = true;
    serve(project({ status: "won", finished_at: "2026-04-10T09:00:00Z" }));
    open("/projects?tab=finished&manager=u1&view=list");
    expect(await screen.findByText("Ромашка")).toBeInTheDocument();
    expect(timeline()).toBeNull();
    expect(screen.getByRole("tab", { name: "Завершённые" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("combobox")).toHaveValue("u1");
    expect(h.get).toHaveBeenCalledWith("/projects?tab=finished&manager_id=u1");
  });
});
