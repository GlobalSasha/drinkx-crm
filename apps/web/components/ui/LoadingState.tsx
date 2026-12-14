import { Loader2 } from "lucide-react";

/**
 * LoadingState — индикатор загрузки страницы или блока: крутилка по центру
 * и необязательная подпись.
 *
 *   <LoadingState label="Загружаем лидов…" />
 */
export function LoadingState({ label }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col items-center justify-center gap-2 py-12"
    >
      <Loader2 size={20} className="animate-spin text-brand-muted" aria-hidden />
      {label ? <p className="type-caption text-brand-muted">{label}</p> : null}
    </div>
  );
}
