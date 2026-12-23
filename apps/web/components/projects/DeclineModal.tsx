"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { LOST_REASONS, OTHER } from "@/components/lead-card/LostModal";
import { Button } from "@/components/ui/Button";
import { FilterChip } from "@/components/ui/FilterChip";
import { useDeclineProject } from "@/lib/hooks/use-projects";
import type { ProjectOut } from "@/lib/types";
import { ErrorText, FormFields, ProjectDialog, TEXTAREA, TOUCH, useSave } from "./form";

const LEAD_CHOICES = [
  { close: false, label: "Оставить лид на этапе", hint: "Продажа продолжается без пилота" },
  { close: true, label: "Закрыть лид", hint: "Лид уйдёт с доски с той же причиной" },
];

/** «Отказ»: причина в том же виде, что у закрытия лида, и судьба лида. */
export function DeclineModal({ project, onClose }: { project: ProjectOut; onClose: () => void }) {
  const decline = useDeclineProject(project.id);
  const { busy, error, run } = useSave();
  const [reason, setReason] = useState<string | null>(null);
  const [comment, setComment] = useState("");
  const [closeLead, setCloseLead] = useState(false);
  const note = comment.trim();
  const ready = reason !== null && (reason !== OTHER || note !== "");

  return (
    <ProjectDialog title="Отказ от пилота" busy={busy} onClose={onClose}>
      <form
        className="flex flex-col gap-4"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!ready) return;
          const ok = await run(() =>
            decline.mutateAsync({
              reason: note ? `${reason} — ${note}` : reason,
              close_lead: closeLead,
            }),
          );
          if (ok) onClose();
        }}
      >
        <FormFields busy={busy}>
          <fieldset>
            <legend className="type-label mb-2 text-brand-muted">Причина</legend>
            <div className="flex flex-wrap gap-2">
              {LOST_REASONS.map((r) => (
                <FilterChip
                  key={r}
                  active={reason === r}
                  onClick={() => setReason(r)}
                  className={TOUCH}
                >
                  {r}
                </FilterChip>
              ))}
            </div>
          </fieldset>
          <div>
            <label htmlFor="decline-comment" className="type-label mb-1 block text-brand-muted">
              Комментарий
              {reason !== OTHER && <span className="font-normal"> (необязательно)</span>}
            </label>
            {/* Причина с комментарием на сервере — до 500 символов. */}
            <textarea
              id="decline-comment"
              rows={2}
              maxLength={450}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder={reason === OTHER ? "Напишите, что случилось" : undefined}
              className={TEXTAREA}
            />
          </div>
          <fieldset>
            <legend className="type-label mb-2 text-brand-muted">Что сделать с лидом</legend>
            <div className="flex flex-col gap-2">
              {LEAD_CHOICES.map(({ close, label, hint }) => (
                <label
                  key={label}
                  className="flex cursor-pointer items-start gap-3 coarse:min-h-11"
                >
                  <input
                    type="radio"
                    name="decline-lead"
                    checked={closeLead === close}
                    onChange={() => setCloseLead(close)}
                    className="mt-1 h-4 w-4 shrink-0 accent-brand-accent"
                  />
                  <span>
                    <span className="type-body block text-brand-primary">{label}</span>
                    <span className="type-caption block text-brand-muted">{hint}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <ErrorText>{error}</ErrorText>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" variant="destructive" className={TOUCH} disabled={busy || !ready}>
              {busy && <Loader2 size={14} className="animate-spin" aria-hidden />}
              Завершить отказом
            </Button>
            <Button
              type="button"
              variant="ghost"
              className={TOUCH}
              onClick={onClose}
              disabled={busy}
            >
              Отмена
            </Button>
          </div>
        </FormFields>
      </form>
    </ProjectDialog>
  );
}
