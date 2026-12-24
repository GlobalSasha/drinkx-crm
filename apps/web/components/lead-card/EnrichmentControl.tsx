"use client";

import { Loader2, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ApiError } from "@/lib/api-client";
import { useLatestEnrichment, useTriggerEnrichment } from "@/lib/hooks/use-enrichment";

function triggerError(error: ApiError): string {
  const detail = (error.body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (error.status === 409) return "Обогащение уже запущено. Обновите статус.";
  return "Не удалось запустить AI. Повторите попытку позже.";
}

/** Заголовок раздела с кнопкой справа; сообщения — под ним. */
export function EnrichmentControl({ leadId, title }: { leadId: string; title: string }) {
  const latest = useLatestEnrichment(leadId);
  const trigger = useTriggerEnrichment(leadId);
  const running = trigger.isPending || latest.data?.status === "running";

  return (
    <div className="mb-1">
      <div className="flex flex-wrap items-center justify-between gap-x-2">
        <h3 className="type-label text-brand-primary">{title}</h3>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="border-transparent bg-transparent px-0 hover:bg-transparent coarse:h-11"
          title="Дополнит описание и контакты, сохранив заполненные сведения"
          disabled={running || latest.isPending || latest.isError}
          onClick={() => trigger.mutate("append")}
        >
          {running ? <Loader2 size={16} className="shrink-0 animate-spin" /> : <Sparkles size={16} className="shrink-0" />}
          {running ? "AI ищет сведения…" : "Дополнить через AI"}
        </Button>
      </div>
      <p className="type-caption text-brand-muted" role="status" aria-live="polite">
        {running
          ? "Можно продолжать работу — карточка обновится автоматически."
          : trigger.isSuccess && latest.data?.status === "succeeded"
            ? "Готово. Заполненные сведения сохранены."
            : null}
      </p>
      {trigger.error && <p role="alert" className="text-xs text-rose">{triggerError(trigger.error)}</p>}
      {!running && latest.data?.status === "failed" && (
        <p role="alert" className="text-xs text-rose">
          {latest.data.error?.includes("Не нашлось сведений о компании")
            ? "AI не нашёл о компании ничего: ни в поиске, ни на сайте. Справку он не писал, прежние сведения сохранены. Впишите сайт компании и запустите снова."
            : "AI не смог дополнить карточку. Прежние сведения сохранены; можно повторить запуск."}
        </p>
      )}
      {latest.isError && (
        <p role="alert" className="text-xs text-rose">
          Не удалось проверить статус AI.{" "}
          <button type="button" className="underline" onClick={() => void latest.refetch()}>Обновить статус</button>
        </p>
      )}
    </div>
  );
}
