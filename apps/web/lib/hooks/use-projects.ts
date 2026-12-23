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
    // Нет проекта или прав — повтор ничего не изменит, сразу говорим об этом.
    retry: (failures, err) => failures < 3 && !(err instanceof ApiError && err.status < 500),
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

/** Проект успели завершить, передать или удалить — перечитываем. */
function useRereadIfRefused() {
  const qc = useQueryClient();
  const refreshAround = useRefreshAround();
  return (err: ApiError, projectId?: string, ofLead?: string) => {
    if (![403, 404, 409].includes(err.status)) return;
    const leadId =
      ofLead ?? (projectId && qc.getQueryData<ProjectOut>(key(projectId))?.lead_id);
    if (projectId) qc.invalidateQueries({ queryKey: key(projectId) });
    if (leadId) refreshAround(leadId);
  };
}

/** Проект прямо с сервера, мимо кэша и уже идущих запросов. */
export function useFreshProject(projectId: string) {
  const qc = useQueryClient();
  const rereadIfRefused = useRereadIfRefused();
  return async () => {
    try {
      const project = await api.get<ProjectOut>(`/projects/${projectId}`);
      qc.setQueryData(key(projectId), project);
      return project;
    } catch (err) {
      if (err instanceof ApiError) rereadIfRefused(err, projectId);
      throw err;
    }
  };
}

function useProjectMutation<Vars>(
  send: (vars: Vars) => Promise<ProjectOut>,
  projectId?: string,
  /** Нужен там, где самого проекта в кэше ещё нет, — в карточке лида. */
  leadId?: string,
) {
  const qc = useQueryClient();
  const refreshAround = useRefreshAround();
  const rereadIfRefused = useRereadIfRefused();
  return useMutation<ProjectOut, ApiError, Vars>({
    mutationFn: send,
    onSuccess: async (project) => {
      qc.setQueryData(key(project.id), project);
      refreshAround(project.lead_id);
      // Экран узнаёт о новом проекте через setTimeout(0). Ждём его: иначе после
      // сохранения на миг вернулись бы старые значения, и форма открылась бы с ними.
      await new Promise((resolve) => setTimeout(resolve));
    },
    onError: (err) => rereadIfRefused(err, projectId, leadId),
  });
}

export function useCreateProject(leadId: string) {
  return useProjectMutation(
    (body: ProjectCreateIn) => api.post<ProjectOut>(`/leads/${leadId}/projects`, body),
    undefined,
    leadId,
  );
}

export function useUpdateProject(projectId: string) {
  return useProjectMutation((body: ProjectPatchIn) =>
    api.patch<ProjectOut>(`/projects/${projectId}`, body),
    projectId,
  );
}

export function useDeleteProject() {
  const qc = useQueryClient();
  const refreshAround = useRefreshAround();
  const rereadIfRefused = useRereadIfRefused();
  return useMutation<void, ApiError, { projectId: string; leadId: string }>({
    mutationFn: ({ projectId }) => api.delete<void>(`/projects/${projectId}`),
    onSuccess: (_data, { projectId, leadId }) => {
      qc.removeQueries({ queryKey: key(projectId) });
      refreshAround(leadId);
    },
    onError: (err, { projectId }) => rereadIfRefused(err, projectId),
  });
}

export function useAddProjectStep(projectId: string) {
  return useProjectMutation((body: ProjectStepCreateIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/steps`, body),
    projectId,
  );
}

export function useUpdateProjectStep(projectId: string) {
  return useProjectMutation(({ stepId, body }: { stepId: string; body: ProjectStepPatchIn }) =>
    api.patch<ProjectOut>(`/projects/${projectId}/steps/${stepId}`, body),
    projectId,
  );
}

export function useDeleteProjectStep(projectId: string) {
  return useProjectMutation((stepId: string) =>
    api.delete<ProjectOut>(`/projects/${projectId}/steps/${stepId}`),
    projectId,
  );
}

export function useAddProjectPoint(projectId: string) {
  return useProjectMutation((body: ProjectPointCreateIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/points`, body),
    projectId,
  );
}

export function useUpdateProjectPoint(projectId: string) {
  return useProjectMutation(({ pointId, body }: { pointId: string; body: ProjectPointPatchIn }) =>
    api.patch<ProjectOut>(`/projects/${projectId}/points/${pointId}`, body),
    projectId,
  );
}

export function useDeleteProjectPoint(projectId: string) {
  return useProjectMutation((pointId: string) =>
    api.delete<ProjectOut>(`/projects/${projectId}/points/${pointId}`),
    projectId,
  );
}

export function useLaunchProject(projectId: string) {
  return useProjectMutation((body: ProjectLaunchIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/launch`, body),
    projectId,
  );
}

/** 409 с `violations` — проверка этапа не пустила, не изменилось ничего. */
export function useConvertProject(projectId: string) {
  return useProjectMutation((body: ProjectConvertIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/convert`, body),
    projectId,
  );
}

export function useDeclineProject(projectId: string) {
  return useProjectMutation((body: ProjectDeclineIn) =>
    api.post<ProjectOut>(`/projects/${projectId}/decline`, body),
    projectId,
  );
}

export function useResumeProject(projectId: string, leadId?: string) {
  return useProjectMutation<void>(() =>
    api.post<ProjectOut>(`/projects/${projectId}/resume`),
    projectId,
    leadId,
  );
}
