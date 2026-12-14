import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { apiPatch } = vi.hoisted(() => ({ apiPatch: vi.fn() }));
vi.mock("@/lib/api-client", async () => {
  const actual = await vi.importActual<typeof import("@/lib/api-client")>("@/lib/api-client");
  return { ...actual, api: { ...actual.api, patch: apiPatch } };
});

import { NeedsReviewRow } from "./NeedsReviewRow";
import { ApiError } from "@/lib/api-client";
import { POOL_FACETS_KEY } from "@/lib/hooks/use-leads";
import type { LeadListItem } from "@/lib/types";

function lead(ai_confidence: number | null): LeadListItem {
  return {
    id: "lead-1",
    company_name: "Acme",
    needs_review: true,
    ai_confidence,
  } as unknown as LeadListItem;
}

function renderRow(item: LeadListItem) {
  const qc = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const spy = vi.spyOn(qc, "invalidateQueries");
  render(
    <QueryClientProvider client={qc}>
      <NeedsReviewRow lead={item} />
    </QueryClientProvider>,
  );
  return spy;
}

function invalidatedKeys(spy: { mock: { calls: unknown[][] } }): string[] {
  return spy.mock.calls.map(([arg]) =>
    JSON.stringify((arg as { queryKey?: unknown } | undefined)?.queryKey),
  );
}

beforeEach(() => {
  apiPatch.mockReset().mockResolvedValue({});
});

describe("NeedsReviewRow — бейдж «AI создал»", () => {
  it("показывает реальную уверенность из ai_confidence", () => {
    // Регрессия ARCH-03 DRIFT-1: бейдж читал ai_data, которого в списочном
    // ответе нет, и показывал 0% на каждой карточке.
    renderRow(lead(0.85));
    expect(screen.getByText("AI создал · 85%")).toBeInTheDocument();
  });

  it("без уверенности не выдумывает ноль", () => {
    renderRow(lead(null));
    expect(screen.getByText("AI создал")).toBeInTheDocument();
    expect(screen.queryByText(/0%/)).not.toBeInTheDocument();
  });
});

describe("NeedsReviewRow — кнопки (план 030, BUG-14)", () => {
  it("«Подтвердить» шлёт needs_review: false и обновляет список со счётчиками", async () => {
    const spy = renderRow(lead(0.85));
    fireEvent.click(screen.getByText("Подтвердить"));

    await waitFor(() =>
      expect(apiPatch).toHaveBeenCalledWith("/leads/lead-1", { needs_review: false }),
    );
    await waitFor(() => {
      const keys = invalidatedKeys(spy);
      expect(keys).toContain(JSON.stringify(["leads-pool"]));
      expect(keys).toContain(JSON.stringify([...POOL_FACETS_KEY]));
    });
  });

  it("«Не лид» тоже обновляет и список, и счётчики", async () => {
    const spy = renderRow(lead(0.85));
    fireEvent.click(screen.getByText("Не лид"));
    fireEvent.click(screen.getByText("Да, удалить"));

    await waitFor(() =>
      expect(apiPatch).toHaveBeenCalledWith("/leads/lead-1", { assignment_status: "deleted" }),
    );
    await waitFor(() => {
      const keys = invalidatedKeys(spy);
      expect(keys).toContain(JSON.stringify(["leads-pool"]));
      expect(keys).toContain(JSON.stringify([...POOL_FACETS_KEY]));
    });
  });

  it("отказ сервера виден, а не молчит", async () => {
    apiPatch.mockRejectedValue(new ApiError(404, { detail: "Lead not found" }));
    renderRow(lead(0.85));
    fireEvent.click(screen.getByText("Подтвердить"));

    expect(await screen.findByRole("alert")).toHaveTextContent("Не удалось сохранить");
  });
});
