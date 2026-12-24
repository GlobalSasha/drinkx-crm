"use client";

import { Button } from "@/components/ui/Button";

/** Данные не загрузились — это не то же самое, что «пусто». */
export function LoadError({ text, onRetry }: { text: string; onRetry: () => unknown }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-3 py-6 text-center">
      <p className="type-caption text-rose">{text}</p>
      <Button type="button" variant="pill" size="sm" onClick={() => void onRetry()}>
        Повторить
      </Button>
    </div>
  );
}
