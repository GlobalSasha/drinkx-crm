"use client";

import { useState } from "react";
import { Sparkles } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { api } from "@/lib/api-client";
import { POOL_FACETS_KEY } from "@/lib/hooks/use-leads";
import type { LeadListItem } from "@/lib/types";

interface Props {
  lead: LeadListItem;
}

/**
 * Sprint 3.7 G4 — pill + two-button tray surfaced on leads with
 * `needs_review=true`. «Подтвердить» clears the flag; «Не лид» soft-deletes
 * the lead by setting assignment_status to "deleted".
 */
export function NeedsReviewRow({ lead }: Props) {
  const qc = useQueryClient();
  const [confirmingDismiss, setConfirmingDismiss] = useState(false);
  // Уверенность приходит отдельным полем списка (`ai_confidence`). Раньше
  // здесь читался `ai_data.auto_create_confidence`, которого в списочном
  // ответе нет вовсе, и бейдж показывал 0% на каждой карточке.
  const percent =
    lead.ai_confidence == null ? null : Math.round(lead.ai_confidence * 100);

  // Счётчики фильтров пула считаются отдельным запросом: без их сброса
  // «Требуют проверки: 3» висело и после того, как лид подтвердили.
  const refreshPool = () => {
    qc.invalidateQueries({ queryKey: ["leads-pool"] });
    qc.invalidateQueries({ queryKey: POOL_FACETS_KEY });
  };

  const confirm = useMutation({
    mutationFn: () =>
      api.patch(`/leads/${lead.id}`, { needs_review: false }),
    onSuccess: refreshPool,
  });

  const dismiss = useMutation({
    mutationFn: () =>
      api.patch(`/leads/${lead.id}`, { assignment_status: "deleted" }),
    onSuccess: refreshPool,
  });

  // Cross-guard: either mutation in flight disables both action buttons,
  // preventing a race between «Подтвердить» (clear needs_review) and «Не лид»
  // (soft-delete) on the same lead — security-auditor finding LOW.
  const busy = confirm.isPending || dismiss.isPending;

  return (
    <div className="mt-1 flex items-center gap-2 flex-wrap">
      <Badge
        variant="warning"
        className="border border-warning/20"
        title="AI создал этого лида автоматически из входящего письма"
      >
        <Sparkles size={10} aria-hidden />
        {percent == null ? "AI создал" : `AI создал · ${percent}%`}
      </Badge>
      <Button
        type="button"
        size="sm"
        onClick={(e) => {
          e.stopPropagation();
          confirm.mutate();
        }}
        disabled={busy}
      >
        Подтвердить
      </Button>
      {confirmingDismiss ? (
        <span className="inline-flex items-center gap-1.5 text-xs">
          <span className="text-brand-muted">Точно не лид?</span>
          <Button
            type="button"
            variant="destructive"
            size="sm"
            onClick={(e) => {
              e.stopPropagation();
              dismiss.mutate();
            }}
            disabled={busy}
          >
            Да, удалить
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={(e) => {
              e.stopPropagation();
              setConfirmingDismiss(false);
            }}
            disabled={busy}
          >
            Отмена
          </Button>
        </span>
      ) : (
        <Button
          type="button"
          variant="destructive"
          size="sm"
          onClick={(e) => {
            e.stopPropagation();
            setConfirmingDismiss(true);
          }}
          disabled={busy}
        >
          Не лид
        </Button>
      )}
      {(confirm.isError || dismiss.isError) && (
        <span role="alert" className="text-xs text-rose">
          Не удалось сохранить. Попробуйте ещё раз.
        </span>
      )}
    </div>
  );
}
