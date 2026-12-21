import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useAutoRefresh } from "./use-auto-refresh";

const FIVE_MIN = 5 * 60_000;

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
}

function setup() {
  const qc = new QueryClient();
  const refetch = vi.spyOn(qc, "refetchQueries").mockResolvedValue(undefined);
  const hook = renderHook(() => useAutoRefresh(FIVE_MIN), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    ),
  });
  return { refetch, hook };
}

describe("Автообновление /today", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    setVisibility("visible");
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("раз в 5 минут перезапрашивает всё, что на экране, и обновляет время", () => {
    const { refetch, hook } = setup();
    const before = hook.result.current;
    act(() => { vi.advanceTimersByTime(FIVE_MIN - 1); });
    expect(refetch).not.toHaveBeenCalled();
    act(() => { vi.advanceTimersByTime(1); });
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(refetch).toHaveBeenCalledWith({ type: "active" });
    expect(hook.result.current).toBeGreaterThan(before);
  });

  it("пока вкладка скрыта, не обновляет", () => {
    const { refetch } = setup();
    setVisibility("hidden");
    act(() => { vi.advanceTimersByTime(3 * FIVE_MIN); });
    expect(refetch).not.toHaveBeenCalled();
  });

  it("при возврате на вкладку обновляет сразу, если прошло 5 минут", () => {
    const { refetch } = setup();
    setVisibility("hidden");
    act(() => { vi.advanceTimersByTime(FIVE_MIN + 1000); });
    act(() => { setVisibility("visible"); });
    expect(refetch).toHaveBeenCalledTimes(1);
  });

  it("при быстром возврате на вкладку не обновляет лишний раз", () => {
    const { refetch } = setup();
    setVisibility("hidden");
    act(() => { vi.advanceTimersByTime(60_000); });
    act(() => { setVisibility("visible"); });
    expect(refetch).not.toHaveBeenCalled();
  });

  it("после ухода со страницы таймер не работает", () => {
    const { refetch, hook } = setup();
    hook.unmount();
    act(() => { vi.advanceTimersByTime(3 * FIVE_MIN); });
    expect(refetch).not.toHaveBeenCalled();
  });
});
