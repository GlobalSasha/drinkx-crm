"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, api } from "@/lib/api-client";
import type {
  FormAnalytics,
  FormStatsOut,
  WebFormCreateIn,
  WebFormOut,
  WebFormPageOut,
  WebFormUpdateIn,
} from "@/lib/types";

/** List forms in the current workspace. */
export function useForms(enabled = true) {
  return useQuery<WebFormPageOut>({
    enabled,
    queryKey: ["forms", "list"],
    queryFn: () => api.get<WebFormPageOut>("/api/forms?page=1&page_size=100"),
  });
}

/** One form by id — used by the FormEditor when editing existing. */
export function useForm(id: string | null) {
  return useQuery<WebFormOut>({
    queryKey: ["form", id],
    queryFn: () => api.get<WebFormOut>(`/api/forms/${id}`),
    enabled: !!id,
  });
}

export function useCreateForm() {
  const qc = useQueryClient();
  return useMutation<WebFormOut, ApiError, WebFormCreateIn>({
    mutationFn: (body) => api.post<WebFormOut>("/api/forms", body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["forms"] });
    },
  });
}

export function useUpdateForm() {
  const qc = useQueryClient();
  return useMutation<
    WebFormOut,
    ApiError,
    { id: string; body: WebFormUpdateIn }
  >({
    mutationFn: ({ id, body }) =>
      api.patch<WebFormOut>(`/api/forms/${id}`, body),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["forms"] });
      qc.setQueryData(["form", data.id], data);
    },
  });
}

export function useDeleteForm() {
  const qc = useQueryClient();
  return useMutation<WebFormOut, ApiError, string>({
    meta: { errorMessage: "Не удалось удалить форму" },
    mutationFn: (id) => api.delete<WebFormOut>(`/api/forms/${id}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["forms"] });
    },
  });
}

/** Inline-toggle in the list — no modal. PATCH with just `is_active`. */
export function useToggleFormActive() {
  const qc = useQueryClient();
  return useMutation<
    WebFormOut,
    ApiError,
    { id: string; is_active: boolean }
  >({
    meta: { errorMessage: "Не удалось включить или выключить форму" },
    mutationFn: ({ id, is_active }) =>
      api.patch<WebFormOut>(`/api/forms/${id}`, { is_active }),
    onMutate: async ({ id, is_active }) => {
      // Optimistic flip in the list cache so the toggle feels instant.
      await qc.cancelQueries({ queryKey: ["forms", "list"] });
      const prev = qc.getQueryData<WebFormPageOut>(["forms", "list"]);
      if (prev) {
        qc.setQueryData<WebFormPageOut>(["forms", "list"], {
          ...prev,
          items: prev.items.map((f) =>
            f.id === id ? { ...f, is_active } : f,
          ),
        });
      }
      return { prev };
    },
    onError: (_err, _vars, context) => {
      const prev = (context as { prev?: WebFormPageOut } | undefined)?.prev;
      if (prev) qc.setQueryData(["forms", "list"], prev);
    },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ["forms"] });
    },
  });
}

/** Rotate the S2S ingest token for a form. POST /api/forms/{id}/rotate-key */
export function useRotateFormKey() {
  const qc = useQueryClient();
  return useMutation<WebFormOut, ApiError, string>({
    meta: { errorMessage: "Не удалось сменить ключ формы" },
    mutationFn: (id) => api.post<WebFormOut>(`/api/forms/${id}/rotate-key`),
    onSuccess: (data) => {
      qc.invalidateQueries({ queryKey: ["forms"] });
      qc.setQueryData(["form", data.id], data);
    },
  });
}

/** Sprint 3.6 G4 — per-form stats. Consumed by FormStatsCard (Task 8). */
export function useFormStats(formId: string | undefined) {
  return useQuery<FormStatsOut, ApiError>({
    queryKey: ["form-stats", formId],
    queryFn: () => api.get<FormStatsOut>(`/api/forms/${formId}/stats`),
    enabled: !!formId,
    staleTime: 60_000,
  });
}

/** Channel analytics table on /forms page. */
export function useFormAnalytics() {
  return useQuery<FormAnalytics, ApiError>({
    queryKey: ["forms", "analytics"],
    queryFn: () => api.get<FormAnalytics>("/api/forms/analytics"),
  });
}
