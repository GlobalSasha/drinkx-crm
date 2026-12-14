"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { UtmSourceStat } from "@/lib/types";

/**
 * «Каналы привлечения» — leads grouped by UTM source with won-deal count
 * and revenue (`GET /leads/utm-stats`). Powers the channel table on the
 * forecast page.
 */
/** Только руководителю и админу: менеджеру сервер отвечает 403. */
export function useUtmStats(options: { enabled?: boolean } = {}) {
  return useQuery<UtmSourceStat[]>({
    queryKey: ["utm-stats"],
    enabled: options.enabled ?? true,
    queryFn: () => api.get<UtmSourceStat[]>("/leads/utm-stats"),
    staleTime: 60_000,
  });
}
