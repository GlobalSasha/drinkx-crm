"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type { DuplicatePair, LeadOut } from "@/lib/types";

/**
 * Likely duplicates of a lead — same corporate-email domain, phone, or
 * company (backend `GET /leads/{id}/duplicates`, Odoo dedup pattern).
 * Non-destructive: this only surfaces candidates. Gated by `enabled`
 * so we don't fire the query until the manager opens the dup modal.
 */
export function useLeadDuplicates(leadId: string, enabled: boolean) {
  return useQuery<LeadOut[]>({
    queryKey: ["lead-duplicates", leadId],
    queryFn: () => api.get<LeadOut[]>(`/leads/${leadId}/duplicates`),
    enabled: enabled && !!leadId,
    staleTime: 0,
  });
}

/**
 * Merge the chosen duplicate leads INTO this lead (the master). Human-
 * triggered only — the modal collects an explicit selection + confirm
 * before calling this (anti-pattern #4: never auto-merge).
 *
 * On success the backend re-points history, fills the master's empty
 * fields and archives the dups. We invalidate the lead, its feed (the
 * merge writes a `system` audit Activity), the dup list and every lead
 * list so the absorbed rows drop out of the pool/pipeline views.
 */
export function useMergeLeads(leadId: string) {
  const qc = useQueryClient();
  return useMutation<LeadOut, ApiError, string[]>({
    mutationFn: (duplicateIds) =>
      api.post<LeadOut>(`/leads/${leadId}/merge`, { duplicate_ids: duplicateIds }),
    onSuccess: (master) => {
      qc.setQueryData(["lead", leadId], master);
      qc.invalidateQueries({ queryKey: ["feed", leadId] });
      qc.invalidateQueries({ queryKey: ["lead-duplicates", leadId] });
      qc.invalidateQueries({ queryKey: ["leads"] });
      // Проекты дублей переехали в этот лид.
      qc.invalidateQueries({ queryKey: ["project-marks"] });
      qc.invalidateQueries({ queryKey: ["lead-projects", leadId] });
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["project"] });
    },
  });
}

/**
 * Пары похожих лидов для подсветки в воронке (`GET /leads/duplicate-pairs`).
 * Менеджеру — пары, где один лид его, а второй его или из общей базы;
 * руководству — все. Только показывает: решает человек.
 */
export function useDuplicatePairs(enabled = true) {
  return useQuery<DuplicatePair[]>({
    queryKey: ["duplicate-pairs"],
    queryFn: () => api.get<DuplicatePair[]>("/leads/duplicate-pairs"),
    enabled,
    staleTime: 60_000,
  });
}

function useInvalidateAfterPairAction() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["duplicate-pairs"] });
    qc.invalidateQueries({ queryKey: ["leads"] });
  };
}

/** Влить `duplicateId` в `masterId` из окна разбора пары. */
export function useMergePair() {
  const qc = useQueryClient();
  const invalidate = useInvalidateAfterPairAction();
  return useMutation<LeadOut, ApiError, { masterId: string; duplicateId: string }>({
    mutationFn: ({ masterId, duplicateId }) =>
      api.post<LeadOut>(`/leads/${masterId}/merge`, { duplicate_ids: [duplicateId] }),
    onSuccess: (master, { masterId, duplicateId }) => {
      qc.setQueryData(["lead", masterId], master);
      qc.invalidateQueries({ queryKey: ["feed", masterId] });
      qc.invalidateQueries({ queryKey: ["project-marks"] });
      qc.invalidateQueries({ queryKey: ["lead-projects", masterId] });
      qc.invalidateQueries({ queryKey: ["projects"] });
      qc.invalidateQueries({ queryKey: ["project"] });
      qc.removeQueries({ queryKey: ["lead", duplicateId] });
    },
    // И после ошибки: слияние могло пройти, а ответ — потеряться. Тогда
    // пара сама уйдёт из списка.
    onSettled: invalidate,
  });
}

/** Отправить лид пары в корзину (восстанавливается из корзины). */
export function useTrashPairLead() {
  const qc = useQueryClient();
  const invalidate = useInvalidateAfterPairAction();
  return useMutation<void, ApiError, string>({
    mutationFn: (leadId) => api.delete<void>(`/leads/${leadId}`),
    onSuccess: (_, leadId) => {
      qc.removeQueries({ queryKey: ["lead", leadId] });
      invalidate();
    },
  });
}

/** «Это разные клиенты» — пара больше не подсвечивается. */
export function useDismissPair() {
  const invalidate = useInvalidateAfterPairAction();
  return useMutation<void, ApiError, [string, string]>({
    mutationFn: (leadIds) =>
      api.post<void>("/leads/duplicate-pairs/dismiss", { lead_ids: leadIds }),
    onSuccess: invalidate,
  });
}
