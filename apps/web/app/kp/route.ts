import { readFile } from "node:fs/promises";
import path from "node:path";
import { devAuthBypassEnabled } from "@/lib/dev-auth";
import { getSupabaseServerClient } from "@/lib/supabase/server";

// Конфигуратор КП — готовый самодостаточный HTML из репозитория
// drinkx-sales-configurator (dist/kp.html), лежит рядом как есть.
//
// Почему route handler, а не public/kp.html: middleware пропускает без входа
// любой путь с расширением, а в файле видны себестоимость и прибыль. У /kp
// расширения нет, поэтому сюда доходит только вошедший. Маршрут вне (app) —
// страница открывается без сайдбара, как app/quote/[quoteId]/print.
//
// Путь собран из литералов от process.cwd(): так сборка standalone видит
// файл и кладёт его в образ.
const KP_HTML = path.join(process.cwd(), "app/kp/kp.html");

export const dynamic = "force-dynamic";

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

/** Статус ответа `/auth/me` или null, если API недоступен. */
async function membershipStatus(accessToken: string): Promise<number | null> {
  for (const base of apiBases()) {
    try {
      const res = await fetch(`${base.replace(/\/+$/, "")}/auth/me`, {
        headers: { Authorization: `Bearer ${accessToken}` },
        cache: "no-store",
        signal: AbortSignal.timeout(ME_TIMEOUT_MS),
      });
      return res.status;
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

export async function GET() {
  // Middleware проверяет лишь то, что человек вошёл через Google. Войти так
  // может кто угодно, а приглашён ли он в CRM и не отключён ли — знает только
  // бэкенд (`/auth/me`). Экраны внутри (app) спрашивают его через
  // AppAccessGate; этот маршрут лежит снаружи и обязан спросить сам, иначе
  // себестоимость и прибыль открывались любому Google-аккаунту.
  if (!devAuthBypassEnabled()) {
    const supabase = await getSupabaseServerClient();
    const {
      data: { session },
    } = await supabase.auth.getSession();
    if (!session?.access_token) {
      // Относительный адрес: за nginx `request.url` указывает на 0.0.0.0:3000.
      return new Response(null, {
        status: 307,
        headers: { Location: "/sign-in?next=%2Fkp", "Cache-Control": "no-store" },
      });
    }
    const status = await membershipStatus(session.access_token);
    if (status === null) return plain(503, "Сервис временно недоступен");
    if (status !== 200) return plain(403, "Нет доступа");
  }

  const html = await readFile(KP_HTML, "utf8");
  return new Response(html, {
    headers: {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}
