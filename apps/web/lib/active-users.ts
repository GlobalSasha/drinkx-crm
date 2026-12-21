import type { UserListItemOut } from "@/lib/types";

/** Без отключённых сотрудников — для списков выбора (кому передать,
 * исполнитель, участник, @-упоминание). Полный список нужен там, где
 * подписываются имена в истории. Отдельный модуль, а не use-users:
 * тесты подменяют use-users целиком. */
export function activeUsers(items: UserListItemOut[] | undefined): UserListItemOut[] {
  return (items ?? []).filter((u) => !u.deactivated_at);
}
