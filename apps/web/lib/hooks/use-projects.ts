"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type {
  ProjectBrief,
  ProjectConvertIn,
  ProjectCreateIn,
  ProjectDeclineIn,
  ProjectLaunchIn,
  ProjectListOut,
  ProjectMark,
  ProjectOut,
  ProjectPatchIn,
  ProjectPerson,
  ProjectPointCreateIn,
  ProjectPointPatchIn,
  ProjectStepCreateIn,
  ProjectStepPatchIn,
} from "@/lib/types";

const key = (projectId: string) => ["project", projectId] as const;

/** Список раздела. `managerId` действует только у руководителя и админа. */
export function useProjects(tab: "active" | "finished", managerId?: string, enabled = true) {
  const params = new URLSearchParams({ tab });
  if (managerId) params.set("manager_id", managerId);
  const qs = params.toString();
  return useQuery<ProjectListOut, ApiError>({
    queryKey: ["projects", qs],
    queryFn: () => api.get<ProjectListOut>(`/projects?${qs}`),
    enabled,
  });
}

export function useProject(projectId: string) {
  return useQuery<ProjectOut, ApiError>({
    queryKey: key(projectId),
    queryFn: () => api.get<ProjectOut>(`/projects/${projectId}`),
    enabled: !!projectId,
  });
}

/** Проекты лида. В просмотре карточки из базы сервер отвечает 404 — там `enabled: false`. */
export function useLeadProjects(leadId: string, enabled: boolean) {
  return useQuery<ProjectBrief[], ApiError>({
    queryKey: ["lead-projects", leadId],
    queryFn: () => api.get<ProjectBrief[]>(`/leads/${leadId}/projects`),
    enabled: enabled && !!leadId,
  });
}

/** Метки для карточек воронки: id лида → его незавершённый проект. */
export function useProjectMarks() {
  return useQuery<Record<string, ProjectMark>, ApiError>({
    queryKey: ["project-marks"],
    queryFn: () => api.get<Record<string, ProjectMark>>("/projects/marks"),
    staleTime: 60_000,
  });
}

/** Кого уже вписывали в проекты — для подсказок. */
export function useProjectPeople() {
  return useQuery<ProjectPerson[], ApiError>({
    queryKey: ["project-people"],
    queryFn: () => api.get<ProjectPerson[]>("/projects/people"),
    staleTime: 60_000,
  });
}

/** Всё, кроме самого проекта, где видна его правка. */
function useRefreshAround() {
  const qc = useQueryClient();
  return (leadId: string) => {
    for (const queryKey of [
      ["projects"],
      ["project-marks"],
      ["project-people"],
      ["lead-projects", leadId],
      // Сделка и отказ двигают лид по этапам и пишут в ленту.
      ["lead", leadId],
      ["leads"],
      ["leads-pool"],
      ["feed", leadId],
      ["stage-durations", leadId],
    ]) {
      qc.invalidateQueries({ queryKey });
    }
  };
}

function useProjectMutation<Vars>(send: (vars: Vars) => Promise<ProjectOut>) {
  const qc = useQueryClient();
  const refreshAround = useRefreshAround();
  return useMutation<ProjectOut, ApiError, Vars>({
    mutationFn: send,
    onSuccess: (project) => {
      qc.setQueryData(key(project.id), project);
      refreshAround(project.lead_id);
    },
  });
}

export function useCreateProject(leadId: string) {
  return useProjectMutation((body: ProjectCreateIn) =>
    api.post<ProjectOut>(`/leads/${leadId}/projects`, body),
  );
}

export function useUpdateProject(projectId: string) {
  return useProjectMutation((body: ProjectPatchIn) =>
    api.patch<ProjectOut>(`/projects/${projectId}`, body),
  );
}

export function useDeleteProject() {
  const qc = useQueryClient();
  const refreshAround = useRefreshAround();
  return useMutation<void, ApiError, { projectId: string; leadId: string }>({
    mutationFn: ({ projectId }) => api.delete<void>(`/projects/${projectId}`),
    onSuccess: (_data, { projectId, leadId }) => {
      qc.removeQueries({ queryKey: key(projectId) });
      refreshAround(leadId);
    },
  });
}

export function useAddProjectStep(projectId: string) {
  return useProjectMutation((body: ProjectStepCreateIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/steps`, body),
  );
}

export function useUpdateProjectStep(projectId: string) {
  return useProjectMutation(({ stepId, body }: { stepId: string; body: ProjectStepPatchIn }) =>
    api.patch<ProjectOut>(`/projects/${projectId}/steps/${stepId}`, body),
  );
}

export function useDeleteProjectStep(projectId: string) {
  return useProjectMutation((stepId: string) =>
    api.delete<ProjectOut>(`/projects/${projectId}/steps/${stepId}`),
  );
}

export function useAddProjectPoint(projectId: string) {
  return useProjectMutation((body: ProjectPointCreateIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/points`, body),
  );
}

export function useUpdateProjectPoint(projectId: string) {
  return useProjectMutation(({ pointId, body }: { pointId: string; body: ProjectPointPatchIn }) =>
    api.patch<ProjectOut>(`/projects/${projectId}/points/${pointId}`, body),
  );
}

export function useDeleteProjectPoint(projectId: string) {
  return useProjectMutation((pointId: string) =>
    api.delete<ProjectOut>(`/projects/${projectId}/points/${pointId}`),
  );
}

export function useLaunchProject(projectId: string) {
  return useProjectMutation((body: ProjectLaunchIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/launch`, body),
  );
}

/** 409 с `violations` — проверка этапа не пустила, не изменилось ничего. */
export function useConvertProject(projectId: string) {
  return useProjectMutation((body: ProjectConvertIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/convert`, body),
  );
}

export function useDeclineProject(projectId: string) {
  return useProjectMutation((body: ProjectDeclineIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/decline`, body),
  );
}

export function useResumeProject(projectId: string) {
  return useProjectMutation<void>(() =>
    api.post<ProjectOut>(`/projects/${projectId}/resume`),
  );
}
