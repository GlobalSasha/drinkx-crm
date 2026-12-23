"use client";

import { useSyncExternalStore } from "react";

// Граница `md` из Tailwind: с неё появляется боковое меню.
const query = () => window.matchMedia?.("(min-width: 768px)");

function subscribe(onChange: () => void) {
  const media = query();
  media?.addEventListener("change", onChange);
  return () => media?.removeEventListener("change", onChange);
}

/** Широкий ли экран — когда лишнюю разметку нельзя просто спрятать через CSS. */
export function useDesktop(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => query()?.matches ?? false,
    () => false,
  );
}
