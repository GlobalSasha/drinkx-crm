import type { NotificationOut } from "@/lib/types";

/** Куда ведёт уведомление. `null` — вести некуда, его только читают.
 *  Пуш на телефоне выбирает так же (`app/notifications/push.py`). */
export function notificationPath(n: NotificationOut): string | null {
  if (n.project_id) return `/projects/${n.project_id}`;
  if (n.lead_id) return `/leads/${n.lead_id}`;
  // Выдали сразу несколько лидов — все они в воронке менеджера.
  return n.kind === "leads_assigned" ? "/pipeline" : null;
}
