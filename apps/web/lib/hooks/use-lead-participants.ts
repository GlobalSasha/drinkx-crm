"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type { LeadParticipantOut } from "@/lib/types";

const key = (leadId: string) => ["lead-participants", leadId] as const;

/** GET /leads/{id}/participants — участники без ответственного. */
export function useLeadParticipants(leadId: string) {
  return useQuery<LeadParticipantOut[]>({
    queryKey: key(leadId),
    queryFn: () => api.get<LeadParticipantOut[]>(`/leads/${leadId}/participants`),
    enabled: !!leadId,
    staleTime: 30_000,
  });
}

function useRefresh(leadId: string) {
  const qc = useQueryClient();
  return (list: LeadParticipantOut[]) => {
    qc.setQueryData(key(leadId), list);
    qc.invalidateQueries({ queryKey: ["leads"] });
    qc.invalidateQueries({ queryKey: ["feed", leadId] });
  };
}

export function useAddParticipant(leadId: string) {
  const refresh = useRefresh(leadId);
  return useMutation<LeadParticipantOut[], ApiError, { user_id: string }>({
    mutationFn: ({ user_id }) =>
      api.post<LeadParticipantOut[]>(`/leads/${leadId}/participants`, { user_id }),
    onSuccess: refresh,
  });
}

export function useRemoveParticipant(leadId: string) {
  const refresh = useRefresh(leadId);
  return useMutation<LeadParticipantOut[], ApiError, { user_id: string }>({
    mutationFn: ({ user_id }) =>
      api.delete<LeadParticipantOut[]>(`/leads/${leadId}/participants/${user_id}`),
    onSuccess: refresh,
  });
}
