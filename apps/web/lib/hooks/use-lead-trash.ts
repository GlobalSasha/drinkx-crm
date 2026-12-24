"use client";

import { keepPreviousData, useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type { LeadListOut, LeadOut } from "@/lib/types";

const PAGE_SIZE = 50;

/**
 * Удалённые лиды (`GET /leads/trash`), свежие сверху. Менеджеру сервер
 * отдаёт только его лиды, руководителю и админу — все: ровно те, что
 * каждый из них может вернуть. Ключ начинается с "leads", поэтому любое
 * удаление лида обновляет и корзину.
 */
export function useLeadTrash(q: string) {
  const query = useInfiniteQuery<LeadListOut>({
    queryKey: ["leads", "trash", q],
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({
        page: String(pageParam),
        page_size: String(PAGE_SIZE),
      });
      if (q) params.set("q", q);
      return api.get<LeadListOut>(`/leads/trash?${params}`);
    },
    initialPageParam: 1,
    getNextPageParam: (last) =>
      last.page * last.page_size < last.total ? last.page + 1 : undefined,
    placeholderData: keepPreviousData,
  });
  const pages = query.data?.pages ?? [];
  return {
    ...query,
    items: pages.flatMap((p) => p.items),
    total: pages.at(-1)?.total ?? 0,
  };
}

/** Вернуть лид из корзины. */
export function useRestoreLead() {
  const qc = useQueryClient();
  return useMutation<LeadOut, ApiError, string>({
    mutationFn: (leadId) => api.post<LeadOut>(`/leads/${leadId}/restore`),
    // Вместе с лидом возвращаются его задачи, проект и место в сводках.
    // И после ошибки: лид мог вернуть кто-то другой — строка должна уйти.
    onSettled: () => qc.invalidateQueries(),
  });
}
