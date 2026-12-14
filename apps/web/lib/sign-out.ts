import type { QueryClient } from "@tanstack/react-query";
import { disablePush } from "@/lib/push";
import { getSupabaseBrowserClient } from "@/lib/supabase/browser";

/**
 * Выход с устройства целиком, а не только из Supabase.
 *
 * Порядок важен. Сначала снимаем push-подписку: отписка — запрос с токеном,
 * после `signOut` его уже нечем подписать, и телефон продолжал бы получать
 * уведомления ушедшего человека. Затем выходим и очищаем кэш запросов —
 * иначе следующий, кто войдёт на этом же устройстве, первые минуты видел бы
 * данные предыдущего (у `useMe` кэш живёт пять минут).
 */
export async function signOutEverywhere(queryClient: QueryClient): Promise<void> {
  await disablePush().catch(() => {});
  try {
    await getSupabaseBrowserClient().auth.signOut();
  } finally {
    queryClient.clear();
  }
}
