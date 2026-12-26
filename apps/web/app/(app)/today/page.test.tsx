import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { state, refetch } = vi.hoisted(() => ({
  state: {} as Record<string, Record<string, unknown>>,
  refetch: { tasks: vi.fn(), leads: vi.fn(), pipelines: vi.fn(), notif: vi.fn() },
}));

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push: vi.fn() }),
}));
vi.mock("@/lib/supabase/browser", () => ({
  getSupabaseBrowserClient: () => ({
    auth: {
      getUser: async () => ({ data: { user: null } }),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe() {} } } }),
    },
  }),
}));
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => ({ data: { id: "u1", name: "Анна", role: "manager" }, isLoading: false }),
}));
vi.mock("@/lib/hooks/use-auto-refresh", () => ({ useAutoRefresh: () => 0 }));
vi.mock("@/lib/hooks/use-leads", () => ({ useAllLeads: () => state.leads }));
vi.mock("@/lib/hooks/use-pipelines", () => ({ usePipelines: () => state.pipelines }));
vi.mock("@/lib/hooks/use-notifications", () => ({
  useNotificationsList: () => state.notif,
  useMarkRead: () => ({ mutate: vi.fn() }),
}));
vi.mock("@/lib/hooks/use-my-tasks", () => ({
  useMyTasks: () => state.tasks,
  useCompleteMyTask: () => ({ mutate: vi.fn(), isPending: false }),
}));
vi.mock("@/components/today/RemindersWidget", () => ({ RemindersWidget: () => null }));
vi.mock("@/components/today/TeamOverview", () => ({ TeamOverview: () => null }));

import TodayPage from "./page";

const ok = { isLoading: false, isError: false, isLoadingError: false };
const failed = { data: undefined, isLoading: false, isError: true, isLoadingError: true };

const STAGES = Array.from({ length: 11 }, (_, i) => ({
  id: `s${i}`,
  name: `Этап ${i + 1}`,
  position: i,
  is_won: false,
  is_lost: false,
}));

beforeEach(() => {
  localStorage.clear();
  Object.values(refetch).forEach((f) => f.mockClear());
  state.leads = { ...ok, data: { items: [], total: 0 }, refetch: refetch.leads };
  state.pipelines = {
    ...ok,
    data: [
      { id: "p1", stages: [...STAGES, { id: "won", name: "Выиграно", position: 11, is_won: true, is_lost: false }] },
    ],
    refetch: refetch.pipelines,
  };
  state.notif = { ...ok, data: { items: [] }, refetch: refetch.notif };
  state.tasks = { ...ok, items: [], counts: undefined, hasMore: false, refetch: refetch.tasks };
});

describe("/today менеджера", () => {
  it("«Стадии воронки» показывают все открытые этапы", () => {
    render(<TodayPage />);
    for (const s of STAGES) expect(screen.getByText(s.name)).toBeInTheDocument();
    expect(screen.queryByText("Выиграно")).not.toBeInTheDocument();
  });

  it("не обещает, что уведомления только за сегодня", () => {
    render(<TodayPage />);
    expect(screen.queryByText("Что произошло сегодня")).not.toBeInTheDocument();
  });

  it("сбой загрузки назван сбоем, и его можно повторить", async () => {
    state.leads = { ...failed, refetch: refetch.leads };
    state.notif = { ...failed, refetch: refetch.notif };
    state.tasks = { ...failed, items: [], counts: undefined, hasMore: false, refetch: refetch.tasks };
    render(<TodayPage />);
    expect(screen.getByText("Не удалось загрузить задачи.")).toBeInTheDocument();
    expect(screen.getByText("Не удалось загрузить воронку.")).toBeInTheDocument();
    expect(screen.getByText("Не удалось загрузить уведомления.")).toBeInTheDocument();
    for (const b of screen.getAllByRole("button", { name: "Повторить" })) await userEvent.click(b);
    expect(refetch.tasks).toHaveBeenCalled();
    expect(refetch.leads).toHaveBeenCalled();
    expect(refetch.notif).toHaveBeenCalled();
  });

  it("неудачное обновление не прячет уже загруженное", () => {
    state.pipelines = { ...state.pipelines, isError: true };
    render(<TodayPage />);
    expect(screen.getByText("Этап 1")).toBeInTheDocument();
  });
});
