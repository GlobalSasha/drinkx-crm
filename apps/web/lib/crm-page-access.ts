import { devAuthBypassEnabled } from "@/lib/dev-auth";
import { getSupabaseServerClient } from "@/lib/supabase/server";

// Доступ к самодостаточным HTML-страницам, которые отдаёт route handler вне
// группы (app): конфигуратор КП (/kp) и дилерская матрица (/dealer-matrix).
//
// Middleware проверяет лишь то, что человек вошёл через Google. Войти так
// может кто угодно, а приглашён ли он в CRM, не отключён ли и какая у него
// роль — знает только бэкенд (`/auth/me`). Экраны внутри (app) спрашивают его
// через AppAccessGate; эти маршруты лежат снаружи и обязаны спросить сами.
//
// Файл страницы маршрут читает сам, путём из литералов: так сборка
// standalone видит файл и кладёт его в образ.

// Адрес API внутри docker-сети production-стека: сервисы `web` и `api` живут
// в одном compose-проекте (infra/production/docker-compose.yml).
const DOCKER_API_URL = "http://api:8000";
const ME_TIMEOUT_MS = 4000;

/** Куда идти за `/auth/me`, по порядку. Следующий адрес пробуем, только
 *  если предыдущий не ответил вовсе: полученный отказ — это уже ответ. */
function apiBases(): string[] {
  const internal = process.env.INTERNAL_API_URL;
  if (internal) return [internal];
  const bases: string[] = [];
  // Имя `api` разрешается только внутри docker-сети; на машине разработчика
  // его не пробуем, чтобы токен не ушёл на случайный хост с таким именем.
  if (process.env.NODE_ENV === "production") bases.push(DOCKER_API_URL);
  bases.push(process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000");
  return bases;
}

/** Ответ `/auth/me` или null, если API недоступен. */
async function fetchMe(accessToken: string): Promise<Response | null> {
  for (const base of apiBases()) {
    try {
      return await fetch(`${base.replace(/\/+$/, "")}/auth/me`, {
        headers: { Authorization: `Bearer ${accessToken}` },
        cache: "no-store",
        signal: AbortSignal.timeout(ME_TIMEOUT_MS),
      });
    } catch {
      /* этот адрес не ответил — пробуем следующий */
    }
  }
  return null;
}

function plain(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: {
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

/** Отдаёт HTML страницы без кеша. */
export function htmlResponse(html: string): Response {
  return new Response(html, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

/**
 * Проверяет, можно ли открыть страницу. null — можно; иначе готовый ответ:
 * без входа — на `/sign-in` с возвратом на `path`, не приглашён или роль
 * не подходит — 403, API недоступен — 503.
 * `roles` — кому из участников CRM можно; не задано — всем.
 */
export async function denyUnlessCrmMember(
  path: string,
  roles?: readonly string[],
): Promise<Response | null> {
  if (devAuthBypassEnabled()) return null;

  const supabase = await getSupabaseServerClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session?.access_token) {
    // Относительный адрес: за nginx `request.url` указывает на 0.0.0.0:3000.
    return new Response(null, {
      status: 307,
      headers: {
        Location: `/sign-in?next=${encodeURIComponent(path)}`,
        "Cache-Control": "no-store",
      },
    });
  }

  const res = await fetchMe(session.access_token);
  if (res === null) return plain(503, "Сервис временно недоступен");
  if (res.status !== 200) return plain(403, "Нет доступа");
  if (roles) {
    let role: unknown;
    try {
      role = ((await res.json()) as { role?: unknown }).role;
    } catch {
      return plain(403, "Нет доступа");
    }
    if (typeof role !== "string" || !roles.includes(role)) return plain(403, "Нет доступа");
  }
  return null;
}
