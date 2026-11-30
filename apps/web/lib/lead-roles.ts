/**
 * Кто может менять лид целиком: админ, руководитель или ответственный.
 * Участник лида читает всё и пишет комментарии/задачи, но остальное
 * бэкенд ему не разрешает — интерфейс прячет те же кнопки.
 */
export function canManageLead(
  me: { id: string; role: string } | null | undefined,
  lead: { assigned_to: string | null } | null | undefined,
): boolean {
  if (!me || !lead) return false;
  if (me.role === "admin" || me.role === "head") return true;
  return lead.assigned_to === me.id;
}
