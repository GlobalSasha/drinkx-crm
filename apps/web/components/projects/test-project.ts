import type { ProjectOut } from "@/lib/types";

/** Проект в подготовке для тестов страницы и окон. */
export function testProject(patch: Partial<ProjectOut> = {}): ProjectOut {
  return {
    id: "p1",
    lead_id: "l1",
    company_name: "Ромашка",
    manager_id: "me",
    manager_name: "Анна",
    name: "Пилот · Ромашка",
    status: "preparation",
    day: null,
    planned_start: null,
    started_on: null,
    finished_at: null,
    created_at: "2026-02-02T09:00:00Z",
    overdue_steps: 0,
    next_step: null,
    problems: [],
    no_dates: true,
    steps: [
      { id: "s1", name: "Документы", starts_on: null, ends_on: null, responsible: null, done: false, overdue: false },
    ],
    equipment: [],
    criteria: [],
    people: [],
    documents: [],
    points: [],
    missing: ["documents", "locations", "equipment", "start"],
    lost_reason: null,
    can_edit: true,
    can_manage: true,
    lead_closed: false,
    ...patch,
  };
}
