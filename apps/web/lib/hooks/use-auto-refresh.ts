"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

/**
 * Перезапрашивает всё, что сейчас на экране, раз в `intervalMs`.
 *
 * На скрытой вкладке не тратит запросы, а при возврате на неё обновляет
 * сразу, если с прошлого раза прошёл интервал. Возвращает время последнего
 * обновления: подпись «… · 14:39» на /today по нему и пересчитывается.
 */
export function useAutoRefresh(intervalMs: number): number {
  const qc = useQueryClient();
  const [refreshedAt, setRefreshedAt] = useState(() => Date.now());

  useEffect(() => {
    let last = Date.now();
    const refresh = () => {
      last = Date.now();
      setRefreshedAt(last);
      void qc.refetchQueries({ type: "active" });
    };
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") refresh();
    }, intervalMs);
    const onVisible = () => {
      if (document.visibilityState === "visible" && Date.now() - last >= intervalMs) refresh();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [qc, intervalMs]);

  return refreshedAt;
}
