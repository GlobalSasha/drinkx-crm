"use client";

import { useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { ApiError } from "@/lib/api-client";
import { useMe } from "@/lib/hooks/use-me";
import { useQueryClient } from "@tanstack/react-query";
import { signOutEverywhere } from "@/lib/sign-out";

// Код отказа в доступе: нет приглашения или сотрудник отключён.
function deniedCode(error: unknown): "invite_required" | "user_deactivated" | null {
  if (!(error instanceof ApiError) || error.status !== 403) return null;
  if (!error.body || typeof error.body !== "object") return null;

  const detail = (error.body as { detail?: unknown }).detail;
  if (!detail || typeof detail !== "object" || !("code" in detail)) return null;
  const code = (detail as { code?: unknown }).code;
  return code === "invite_required" || code === "user_deactivated" ? code : null;
}

// Plan 026: a persistent 401 means the backend rejected the session (JWT
// expired/rotated while middleware still sees a cookie). Route back to
// sign-in instead of stranding the user on the retry card.
function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

export function AppAccessGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useMe();
  const deniedAs = deniedCode(me.error);
  const denied = deniedAs !== null;
  const unauthorized = isUnauthorized(me.error);

  // Очистка кэша заново запускает запрос `me`, и без этой отметки выход
  // успевал бы начаться второй раз, пока идёт переход на страницу входа.
  const signingOut = useRef(false);

  useEffect(() => {
    if (!denied && !unauthorized) return;
    if (signingOut.current) return;
    signingOut.current = true;

    const dest =
      deniedAs === "user_deactivated"
        ? "/sign-in?error=user_deactivated"
        : deniedAs === "invite_required"
          ? "/sign-in?error=invite_required"
          : "/sign-in";
    void signOutEverywhere(queryClient)
      .catch(() => {})
      .finally(() => {
        router.replace(dest);
      });
  }, [denied, deniedAs, unauthorized, router, queryClient]);

  if (me.isPending || denied || unauthorized) {
    return (
      <main className="min-h-screen flex items-center justify-center bg-brand-bg">
        <div className="flex items-center gap-3 text-sm text-brand-muted">
          <Loader2 size={20} className="animate-spin" />
          Проверяем доступ…
        </div>
      </main>
    );
  }

  if (me.isError) {
    return (
      <main className="min-h-screen flex items-center justify-center bg-brand-bg p-6">
        <div className="max-w-sm text-center">
          <h1 className="type-card-title text-brand-primary">
            Не удалось проверить доступ
          </h1>
          <p className="text-sm text-brand-muted mt-2">
            Проверьте соединение и попробуйте ещё раз.
          </p>
          <button
            type="button"
            onClick={() => void me.refetch()}
            className="mt-4 px-5 py-2.5 rounded-full bg-brand-accent text-white text-sm font-semibold"
          >
            Повторить
          </button>
        </div>
      </main>
    );
  }

  return children;
}
