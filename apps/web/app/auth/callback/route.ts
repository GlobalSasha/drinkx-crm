import { NextResponse, type NextRequest } from "next/server";
import { getSupabaseServerClient } from "@/lib/supabase/server";
import { safeNextPath } from "@/lib/safe-url";

const HOST_RE = /^[a-z0-9.-]+(?::\d+)?$/i;

/**
 * Адрес, на который возвращаем человека после входа.
 *
 * За nginx процесс Next слушает 0.0.0.0:3000, и `request.url` для редиректа
 * бесполезен — базу собираем из заголовков. `Host` nginx выставляет сам
 * (`proxy_set_header Host $host`), а вот пересылаемый хост он не трогает:
 * клиент мог прислать в нём любой адрес и получить редирект на чужой сайт
 * сразу после входа. Поэтому его не читаем вовсе, а `Host` и протокол
 * проверяем на форму.
 */
function redirectBase(request: NextRequest, url: URL): string {
  const configured = process.env.NEXT_PUBLIC_APP_URL;
  if (configured) {
    try {
      return new URL(configured).origin;
    } catch {
      /* настройка битая — идём по заголовкам */
    }
  }
  const host = request.headers.get("host") ?? url.host;
  if (!HOST_RE.test(host)) return url.origin;
  const forwardedProto = request.headers.get("x-forwarded-proto");
  const proto =
    forwardedProto === "https" || forwardedProto === "http"
      ? forwardedProto
      : url.protocol.replace(/:$/, "");
  if (proto !== "https" && proto !== "http") return url.origin;
  return `${proto}://${host}`;
}

export async function GET(request: NextRequest) {
  const url = new URL(request.url);
  const code = url.searchParams.get("code");
  // Guard against open redirect: only same-origin internal paths are allowed.
  const next = safeNextPath(url.searchParams.get("next"));

  const baseUrl = redirectBase(request, url);

  if (code) {
    const supabase = await getSupabaseServerClient();
    const { error } = await supabase.auth.exchangeCodeForSession(code);
    if (!error) {
      return NextResponse.redirect(new URL(next, baseUrl));
    }
  }

  // Fallback: send back to /sign-in with error flag
  const fallback = new URL("/sign-in", baseUrl);
  fallback.searchParams.set("error", "auth_callback_failed");
  return NextResponse.redirect(fallback);
}
