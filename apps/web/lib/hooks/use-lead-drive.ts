"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type {
  DriveFileGroup,
  DriveListing,
  DriveMatches,
  DrivePick,
  LeadDrive,
} from "@/lib/types";

const key = (leadId: string) => ["lead-drive", leadId] as const;

function query(params: Record<string, string | null | undefined>): string {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) if (value) search.set(name, value);
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** GET /leads/{id}/drive — какая папка привязана, подсказки, последний файл. */
export function useLeadDrive(leadId: string) {
  return useQuery<LeadDrive, ApiError>({
    queryKey: key(leadId),
    queryFn: () => api.get<LeadDrive>(`/leads/${leadId}/drive`),
    enabled: !!leadId,
    staleTime: 60_000,
  });
}

/** Файлы открытой папки; с поиском или фильтром — из всей папки клиента. */
export function useDriveFiles(
  leadId: string,
  rootId: string,
  view: { folder: string | null; q: string; group: DriveFileGroup | null },
) {
  return useQuery<DriveListing, ApiError>({
    // rootId в ключе: сменили папку лида — старый список не показываем.
    queryKey: [...key(leadId), "items", rootId, view],
    queryFn: ({ signal }) =>
      api.get<DriveListing>(`/leads/${leadId}/drive/items${query(view)}`, { signal }),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

export function useDriveFolders(leadId: string, view: { parent: string | null; q: string }) {
  return useQuery<DrivePick, ApiError>({
    queryKey: [...key(leadId), "folders", view],
    queryFn: ({ signal }) =>
      api.get<DrivePick>(`/leads/${leadId}/drive/folders${query(view)}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

function useAfterLinkChange() {
  const qc = useQueryClient();
  return (leadId: string, data: LeadDrive) => {
    qc.setQueryData(key(leadId), data);
    qc.invalidateQueries({ queryKey: ["feed", leadId] });
    qc.invalidateQueries({ queryKey: ["drive-matches"] });
  };
}

/** Привязать папку к лиду. Лид передаём в вызове: в настройках их много. */
export function useLinkDriveFolder() {
  const after = useAfterLinkChange();
  return useMutation<LeadDrive, ApiError, { leadId: string; folderId: string }>({
    mutationFn: ({ leadId, folderId }) =>
      api.put<LeadDrive>(`/leads/${leadId}/drive`, { folder_id: folderId }),
    onSuccess: (data, { leadId }) => after(leadId, data),
  });
}

export function useUnlinkDriveFolder() {
  const after = useAfterLinkChange();
  return useMutation<LeadDrive, ApiError, { leadId: string }>({
    mutationFn: ({ leadId }) => api.delete<LeadDrive>(`/leads/${leadId}/drive`),
    onSuccess: (data, { leadId }) => after(leadId, data),
  });
}

/** Папки и похожие на них лиды — для руководителя. */
export function useDriveMatches(enabled: boolean) {
  return useQuery<DriveMatches, ApiError>({
    queryKey: ["drive-matches"],
    queryFn: () => api.get<DriveMatches>("/drive/matches"),
    enabled,
  });
}
