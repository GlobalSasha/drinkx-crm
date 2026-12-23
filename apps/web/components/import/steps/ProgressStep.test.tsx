import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ImportJobOut } from "@/lib/types";

// BUG-50: после импорта база лидов и счётчики фильтров показывали старое,
// пока не истечёт кэш.

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
const h = vi.hoisted(() => ({ job: null as unknown, apply: vi.fn() }));
vi.mock("@/lib/hooks/use-import", () => ({
  useImportJob: () => ({ data: h.job, refetch: vi.fn() }),
  useApplyImport: () => ({ mutate: h.apply, isPending: false }),
}));

import { ProgressStep } from "./ProgressStep";

function job(status: string, over: Partial<ImportJobOut> = {}): ImportJobOut {
  return {
    id: "j1",
    status,
    total_rows: 10,
    processed: status === "running" ? 3 : 10,
    succeeded: 10,
    failed: 0,
    error_summary: null,
    resumable: false,
    ...over,
  } as unknown as ImportJobOut;
}

function renderWith(status: string, over: Partial<ImportJobOut> = {}) {
  h.job = job(status, over);
  const qc = new QueryClient();
  const spy = vi.spyOn(qc, "invalidateQueries");
  render(
    <QueryClientProvider client={qc}>
      <ProgressStep jobId="j1" initialJob={job(status)} onClose={() => {}} />
    </QueryClientProvider>,
  );
  return spy.mock.calls.map(([f]) => JSON.stringify((f as { queryKey: unknown }).queryKey));
}

describe("ProgressStep", () => {
  afterEach(cleanup);

  it("пока импорт идёт — кэш не трогаем", () => {
    expect(renderWith("running")).toEqual([]);
  });

  it("импорт завершён — сбрасываются лиды, база и счётчики фильтров", () => {
    const keys = renderWith("succeeded");
    expect(keys).toEqual(
      expect.arrayContaining(['["leads"]', '["leads-pool"]', '["leads-pool-facets"]']),
    );
  });

  it("импорт прервался — «Продолжить» запускает то же задание", () => {
    renderWith("failed", { processed: 4, resumable: true });
    expect(screen.getByText("Импорт прервался")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Продолжить" }));
    expect(h.apply).toHaveBeenCalledWith("j1", expect.anything());
  });

  it("файл пройден целиком, но с ошибками — продолжать нечего", () => {
    renderWith("failed", { failed: 2 });
    expect(screen.getByText("Импорт завершён с ошибками")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Продолжить" })).toBeNull();
  });
});
