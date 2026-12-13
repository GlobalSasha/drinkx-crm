import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type {
  CompanyBrands,
  CompanyBudget,
  CompanyCitiesProducts,
  CompanyDigest,
  CompanySummary,
  CompanyInflow,
  CompanyManagerSpeed,
  CompanyVoice,
  CompanyManagers,
  ManagerPeriod,
} from "@/lib/types";

/** Company overview — incoming-lead pulse + sources + daily. Admin/head only. */
export function useCompanySummary(period: "week" | "month" = "week") {
  return useQuery({
    queryKey: ["company-summary", period],
    queryFn: () => api.get<CompanySummary>(`/company/summary?period=${period}`),
    staleTime: 60 * 1000,
  });
}

/** New leads by local day and month, per source. Admin/head only. */
export function useCompanyInflow() {
  return useQuery({
    queryKey: ["company-inflow"],
    queryFn: () => api.get<CompanyInflow>("/company/inflow"),
    staleTime: 60 * 1000,
  });
}

/** Handling speed per manager, today and this week. Admin/head only. */
export function useCompanyManagerSpeed() {
  return useQuery({
    queryKey: ["company-manager-speed"],
    queryFn: () => api.get<CompanyManagerSpeed>("/company/manager-speed"),
    staleTime: 60 * 1000,
  });
}

/** «Голос клиентов»: what clients say, from AI tags on comments. Admin/head only. */
/** «Сводка за 5 дней»: the AI digest of comments + new leads. Admin/head only. */
export function useCompanyBudget() {
  return useQuery({
    queryKey: ["company-budget"],
    queryFn: () => api.get<CompanyBudget>("/company/budget"),
    staleTime: 5 * 60 * 1000,
  });
}

/** Принять или скрыть подсказку ИИ к бюджету. Принятая пишет в лид только пустые поля. */
export function useDecideBudgetSuggestion() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: "accept" | "dismiss" }) =>
      api.post<{ status: string }>(`/company/budget/suggestions/${id}/${decision}`, {}),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["company-budget"] });
      qc.invalidateQueries({ queryKey: ["leads"] });
    },
  });
}

export function useCompanyDigest() {
  return useQuery({
    queryKey: ["company-digest"],
    queryFn: () => api.get<CompanyDigest>("/company/digest"),
    staleTime: 5 * 60 * 1000,
  });
}

export function useCompanyVoice(period: "week" | "month") {
  return useQuery({
    queryKey: ["company-voice", period],
    queryFn: () => api.get<CompanyVoice>(`/company/voice?period=${period}`),
    staleTime: 5 * 60 * 1000,
  });
}

/** Active leads per brand across the workspace. Admin/head only. */
export function useCompanyBrands() {
  return useQuery({
    queryKey: ["company-brands"],
    queryFn: () => api.get<CompanyBrands>("/company/brands"),
    staleTime: 60 * 1000,
  });
}

/** The whole lead base by city and by product. Admin/head only. */
export function useCompanyCitiesProducts() {
  return useQuery({
    queryKey: ["company-cities-products"],
    queryFn: () => api.get<CompanyCitiesProducts>("/company/cities-products"),
    // Три месяца лидов с данными форм — тяжёлый подсчёт, а картина за минуту
    // не меняется: держим 10 минут.
    staleTime: 10 * 60 * 1000,
  });
}

/** Per-manager work + result metrics for the CEO /today. Admin/head only. */
export function useCompanyManagers(period: ManagerPeriod = "week") {
  return useQuery({
    queryKey: ["company-managers", period],
    queryFn: () => api.get<CompanyManagers>(`/company/managers?period=${period}`),
    staleTime: 60 * 1000,
    // При смене периода таблица и плашки остаются на месте, пока грузится новый.
    placeholderData: keepPreviousData,
  });
}
