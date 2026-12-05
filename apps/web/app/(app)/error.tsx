"use client";

/**
 * Error boundary for the authenticated `(app)` route group. Catches
 * render errors on /today, /pipeline, /leads/[id], /automations,
 * /audit, /settings, /forms, /inbox, /leads-pool — anything wrapped
 * by AppShell. Per-route error.tsx files can override this for
 * page-specific recovery affordances.
 *
 * Sprint 2.7 G1: routes the error to Sentry with a route tag so
 * operators can filter "show me all errors on /pipeline today".
 */

import { useEffect } from "react";
import { usePathname } from "next/navigation";

import { Button } from "@/components/ui/Button";
import { captureClientException } from "@/lib/sentry-capture";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const pathname = usePathname();

  useEffect(() => {
    captureClientException(error, {
      route: pathname || "(app)",
      tags: { boundary: "(app)/error", digest: error.digest ?? "" },
    });
  }, [error, pathname]);

  return (
    <div className="mx-auto flex max-w-xl flex-col items-start gap-3 p-8">
      <h1 className="type-section-title">Что-то пошло не так</h1>
      <p className="type-body text-brand-muted">
        Эту ошибку уже отправили команде. Можно попробовать снова или
        перейти в другой раздел.
      </p>
      {error.digest ? (
        <p className="font-mono text-xs text-brand-muted">ID: {error.digest}</p>
      ) : null}
      <Button onClick={reset} className="mt-2">
        Попробовать снова
      </Button>
    </div>
  );
}
