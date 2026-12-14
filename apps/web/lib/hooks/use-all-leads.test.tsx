import { renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

const { getMock } = vi.hoisted(() => ({ getMock: vi.fn() }));
vi.mock("@/lib/api-client", () => ({ api: { get: getMock }, ApiError: class extends Error {} }));
import { useAllLeads } from "./use-leads";

const lead = (id: string) => ({ id }) as never;

describe("useAllLeads — доска воронки", () => {
  it("догружает все страницы, а не первые 200", async () => {
    getMock.mockImplementation(async (url: string) => {
      const page = Number(new URLSearchParams(url.split("?")[1]).get("page"));
      const items =
        page === 1
          ? Array.from({ length: 200 }, (_, i) => lead(`a${i}`))
          : [lead("b0"), lead("a199")]; // a199 сместился на вторую страницу — без дубля
      return { items, total: 202, page, page_size: 200 };
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { result } = renderHook(() => useAllLeads({ pipeline_id: "p1" }), {
      wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>,
    });
    await waitFor(() => expect(result.current.data).toBeDefined());
    expect(getMock).toHaveBeenCalledTimes(2);
    expect(result.current.data?.items).toHaveLength(201);
    expect(result.current.data?.total).toBe(202);
  });
});

describe("useAllLeads — без лишних запросов (BUG-49)", () => {
  function wrapper() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return function Wrapper({ children }: { children: ReactNode }) {
      return <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
    };
  }

  it("выключенный запрос ничего не отправляет", async () => {
    getMock.mockReset();
    renderHook(() => useAllLeads({ pipeline_id: "p1" }, { enabled: false }), {
      wrapper: wrapper(),
    });
    await new Promise((r) => setTimeout(r, 20));
    expect(getMock).not.toHaveBeenCalled();
  });

  it("каждая страница получает сигнал отмены", async () => {
    getMock.mockReset();
    getMock.mockImplementation(async (url: string) => {
      const page = Number(new URLSearchParams(url.split("?")[1]).get("page"));
      return { items: [lead(`p${page}`)], total: 201, page, page_size: 200 };
    });
    const { result } = renderHook(() => useAllLeads({ pipeline_id: "p1" }), {
      wrapper: wrapper(),
    });
    await waitFor(() => expect(result.current.data).toBeDefined());
    expect(getMock).toHaveBeenCalledTimes(2);
    for (const [, opts] of getMock.mock.calls) {
      expect((opts as { signal?: AbortSignal }).signal).toBeInstanceOf(AbortSignal);
    }
  });
});
