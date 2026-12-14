"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { LlmCosts } from "@/lib/types";

export type CostPeriod = "this_month" | "last_month" | "all";

/** Только для админа: остальным сервер отвечает 403 — не спрашиваем. */
export function useLlmCosts(period: CostPeriod, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: ["llm-costs", period],
    enabled: options.enabled ?? true,
    queryFn: () => api.get<LlmCosts>(`/admin/llm-costs?period=${period}`),
    staleTime: 60_000,
  });
}
