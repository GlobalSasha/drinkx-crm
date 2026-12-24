import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), role: "manager" }));
vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api: { get: h.get, post: h.post },
}));
vi.mock("@/lib/hooks/use-me", () => ({ useMe: () => ({ data: { id: "u1", role: h.role } }) }));
vi.mock("@/lib/hooks/use-users", () => ({
  useUsers: () => ({
    data: {
      items: [
        { id: "u1", name: "Анна", deactivated_at: null },
        { id: "u2", name: "Борис", deactivated_at: "2026-12-01T00:00:00Z" },
      ],
    },
  }),
}));

import { ApiError } from "@/lib/api-client";
import { LeadTrashSection } from "./LeadTrashSection";

type Row = { id: string; company_name: string; assigned_to: string | null; deleted_at: string };
let rows: Row[];

const row = (id: string, name: string, owner: string | null = "u1"): Row => ({
  id, company_name: name, assigned_to: owner, deleted_at: "2026-12-20T09:05:00Z",
});

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <LeadTrashSection />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  h.role = "manager";
  rows = [row("l1", "Кофейня Ромашка"), row("l2", "Сеть Василёк", "u2"), row("l3", "Пекарня", null)];
  h.get.mockReset().mockImplementation(async (path: string) => {
    const p = new URLSearchParams(path.split("?")[1]);
    const page = Number(p.get("page"));
    const size = Number(p.get("page_size"));
    const q = (p.get("q") ?? "").toLowerCase();
    const found = rows.filter((r) => r.company_name.toLowerCase().includes(q));
    return {
      items: found.slice((page - 1) * size, page * size), total: found.length, page, page_size: size,
    };
  });
  h.post.mockReset().mockImplementation(async (path: string) => {
    rows = rows.filter((r) => path !== `/leads/${r.id}/restore`);
    return {};
  });
});
afterEach(cleanup);

describe("Настройки → Корзина", () => {
  it("показывает название, ответственного и дату удаления", async () => {
    show();
    expect(await screen.findByText("Кофейня Ромашка")).toBeTruthy();
    expect(screen.getByText("Ответственный: Анна")).toBeTruthy();
    expect(screen.getByText("Ответственный: Борис (отключён)")).toBeTruthy();
    expect(screen.getByText("Ответственный: не назначен")).toBeTruthy();
    expect(screen.getAllByText(/^Удалён 20 декабря 2026/)).toHaveLength(3);
  });

  it("восстанавливает лид: строка уходит, есть ссылка на карточку", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Восстановить «Кофейня Ромашка»" }));
    const link = await screen.findByRole("link", { name: "Открыть карточку" });
    expect(link.getAttribute("href")).toBe("/leads/l1");
    expect(h.post).toHaveBeenCalledWith("/leads/l1/restore");
    await waitFor(() => expect(screen.queryByText("Кофейня Ромашка")).toBeNull());
    expect(screen.getByText("Сеть Василёк")).toBeTruthy();
  });

  it("если лид уже вернули, объясняет это и обновляет список", async () => {
    show();
    const button = await screen.findByRole("button", { name: "Восстановить «Пекарня»" });
    h.post.mockImplementationOnce(async () => {
      rows = rows.filter((r) => r.id !== "l3");
      throw new ApiError(404, { detail: "Lead not found" });
    });
    fireEvent.click(button);
    expect(await screen.findByText(/уже нет в корзине/)).toBeTruthy();
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Восстановить «Пекарня»" })).toBeNull(),
    );
  });

  it("поиск отбирает на сервере, пустой ответ объяснён", async () => {
    show();
    await screen.findByText("Кофейня Ромашка");
    const input = screen.getByRole("searchbox", { name: "Поиск в корзине" });
    fireEvent.change(input, { target: { value: " василёк " } });
    await waitFor(() => expect(screen.queryByText("Кофейня Ромашка")).toBeNull());
    expect(screen.getByText("Найдено: 1")).toBeTruthy();
    fireEvent.change(input, { target: { value: "нет такого" } });
    expect(await screen.findByText("Ничего не нашлось")).toBeTruthy();
  });

  it("длинный список догружается кнопкой", async () => {
    rows = Array.from({ length: 51 }, (_, i) => row(`n${i}`, `Клиент ${i}`));
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Показать ещё" }));
    expect(await screen.findByText("Клиент 50")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Показать ещё" })).toBeNull();
  });

  it.each([["manager", "Ваши удалённые лиды."], ["head", "Удалённые лиды всей команды."]])(
    "%s: видно, чьи это лиды, и нет безвозвратного удаления",
    async (role, text) => {
      h.role = role;
      show();
      await screen.findByText("Кофейня Ромашка");
      expect(document.body.textContent).toContain(text);
      expect(screen.queryByRole("button", { name: /удалить|навсегда|очистить/i })).toBeNull();
    },
  );
});
