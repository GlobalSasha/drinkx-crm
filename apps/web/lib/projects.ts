import { plural } from "@/lib/today-summary";
import type { ProjectBrief, ProjectMark, ProjectMissing, Stage } from "@/lib/types";

/** Дата по Москве, YYYY-MM-DD. Без аргумента — сегодня. */
export function mskDate(at: Date | string = new Date()): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(new Date(at));
}

/** «8 марта 2026»; с `today` год текущего года опускается. Даты — YYYY-MM-DD. */
export function dateLabel(date: string, today?: string): string {
  const sameYear = date.slice(0, 4) === today?.slice(0, 4);
  return new Date(`${date}T00:00:00Z`)
    .toLocaleDateString("ru-RU", {
      day: "numeric",
      month: "long",
      year: sameYear ? undefined : "numeric",
      timeZone: "UTC",
    })
    .replace(/\s*г\.$/, "");
}

/** В подготовке или идёт. Такой у лида не больше одного. */
export function isUnfinished({ status }: Pick<ProjectBrief, "status">): boolean {
  return status === "preparation" || status === "running";
}

/** Этап пилота сервер узнаёт так же — по слову в названии. */
export function isPilotStage({ name, is_won, is_lost }: Stage): boolean {
  return !is_won && !is_lost && name.toLowerCase().includes("пилот");
}

export function statusLabel({ status, day }: Pick<ProjectBrief, "status" | "day">): string {
  switch (status) {
    case "preparation":
      return "Подготовка";
    case "running":
      return `Идёт · ${day}-й день`;
    case "won":
      return day === null
        ? "Успешно · без запуска"
        : `Успешно · ${day} ${plural(day, "день", "дня", "дней")}`;
    case "lost":
      return "Отказ";
  }
}

/** Просрочка словами; `null`, когда просроченных этапов нет. */
export function overdueText(count: number): string | null {
  if (count === 0) return null;
  if (count === 1) return "Просрочен этап";
  return `Просрочено ${count} ${plural(count, "этап", "этапа", "этапов")}`;
}

/** Метка на карточке воронки. Сервер отдаёт метки только незавершённых проектов. */
export function markLabel({ day }: ProjectMark): string {
  return day === null ? "Проект · подготовка" : `Проект · ${day}-й день`;
}

const MISSING_LABEL: Record<ProjectMissing, string> = {
  documents: "документы",
  locations: "локации",
  equipment: "оборудование",
  start: "дата запуска",
};

export function missingText(missing: ProjectMissing[]): string {
  return missing.map((item) => MISSING_LABEL[item]).join(", ");
}
