import { plural } from "@/lib/today-summary";
import type { ProjectBrief, ProjectMark } from "@/lib/types";

/** Дата по Москве, YYYY-MM-DD. Без аргумента — сегодня. */
export function mskDate(at: Date | string = new Date()): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(new Date(at));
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
