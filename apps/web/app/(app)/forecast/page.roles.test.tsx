/**
 * BUG-50: менеджеру «Прогноз» слал два запроса руководителя
 * (/leads/utm-stats, /leads/stage-dwell) и получал 403 в консоль.
 */
import { cleanup, render, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const h = vi.hoisted(() => ({ get: vi.fn(), role: "manager" }));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, get: h.get } };
});
vi.mock("@/lib/hooks/use-me", () => ({
  useMe: () => ({ data: { id: "me", role: h.role }, isLoading: false }),
}));

import ForecastPage from "./page";

function renderIt() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <ForecastPage />
    </QueryClientProvider>,
  );
}

function urls() {
  return h.get.mock.calls.map((c) => String(c[0]));
}

describe("/forecast — запросы по роли", () => {
  beforeEach(() => {
    h.get.mockReset();
    h.get.mockResolvedValue([]);
  });
  afterEach(cleanup);

  it("менеджер: только прогноз, без таблиц руководителя", async () => {
    h.role = "manager";
    renderIt();
    await waitFor(() => expect(urls().some((u) => u.includes("forecast"))).toBe(true));
    expect(urls().some((u) => u.includes("utm-stats"))).toBe(false);
    expect(urls().some((u) => u.includes("stage-dwell"))).toBe(false);
  });

  it("руководитель: обе таблицы запрашиваются", async () => {
    h.role = "head";
    renderIt();
    await waitFor(() => expect(urls().some((u) => u.includes("utm-stats"))).toBe(true));
    expect(urls().some((u) => u.includes("stage-dwell"))).toBe(true);
  });
});
