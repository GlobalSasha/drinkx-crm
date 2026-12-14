import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// BUG-50: «Расходы на AI» спрашивали админский /admin/llm-costs у любого
// пользователя (403 в консоли), а при ошибке API крутили загрузку вечно.

const h = vi.hoisted(() => ({ role: "manager", get: vi.fn() }));
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => ({ data: { id: "me", role: h.role }, isLoading: false }),
}));
vi.mock("@/lib/api-client", () => ({ api: { get: h.get } }));

import { CostsSection } from "./CostsSection";

function renderIt() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <CostsSection />
    </QueryClientProvider>,
  );
}

describe("CostsSection", () => {
  beforeEach(() => {
    h.get.mockReset();
  });
  afterEach(cleanup);

  it("не-админ: запрос расходов не уходит", async () => {
    h.role = "manager";
    renderIt();
    expect(screen.getByText(/только администратору/)).toBeTruthy();
    await new Promise((r) => setTimeout(r, 20));
    expect(h.get).not.toHaveBeenCalled();
  });

  it("ошибка API — сообщение, а не вечная загрузка", async () => {
    h.role = "admin";
    h.get.mockRejectedValue(new Error("500"));
    renderIt();
    await waitFor(() => expect(screen.getByText(/Не удалось загрузить расходы/)).toBeTruthy());
    expect(screen.queryByText("Загрузка…")).toBeNull();
  });
});
