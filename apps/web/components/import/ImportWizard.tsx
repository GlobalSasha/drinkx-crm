"use client";

import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { clsx } from "clsx";

import type { ImportJobOut } from "@/lib/types";
import { UploadStep } from "@/components/import/steps/UploadStep";
import { MappingStep } from "@/components/import/steps/MappingStep";
import { PreviewStep } from "@/components/import/steps/PreviewStep";
import { ProgressStep } from "@/components/import/steps/ProgressStep";
import { BulkUpdatePreview } from "@/components/import/steps/BulkUpdatePreview";
import { Modal } from "@/components/ui/Modal";
import { Button } from "@/components/ui/Button";

type Step = 1 | 2 | 3 | 4;

const STEP_LABELS: Record<Step, string> = {
  1: "Загрузка",
  2: "Сопоставление",
  3: "Проверка",
  4: "Импорт",
};

function isBulkUpdateJob(job: ImportJobOut | null): boolean {
  return (job?.diff_json as { type?: string } | null)?.type === "bulk_update";
}

interface Props {
  open: boolean;
  onClose: () => void;
}

export function ImportWizard({ open, onClose }: Props) {
  const [step, setStep] = useState<Step>(1);
  const [job, setJob] = useState<ImportJobOut | null>(null);
  const [confirmingClose, setConfirmingClose] = useState(false);

  // Reset wizard state every time it's reopened — fresh attempt every time.
  useEffect(() => {
    if (open) {
      setStep(1);
      setJob(null);
      setConfirmingClose(false);
    }
  }, [open]);

  if (!open) return null;

  function attemptClose() {
    // Step 4 with status === 'running' → prompt before closing; the
    // import keeps going server-side either way, but we want the manager
    // to know they're walking away from progress visibility.
    if (step === 4 && job?.status === "running") {
      setConfirmingClose(true);
      return;
    }
    onClose();
  }

  return (
    <>
      {/* Backdrop close is blocked while a job is running (step 4) — too
          easy to fat-finger. While the confirm below is open, the wizard
          itself ignores Esc so the two dialogs don't fight. */}
      <Modal
        open
        onClose={confirmingClose ? () => {} : attemptClose}
        title="Импорт лидов"
        size="max-w-3xl"
        dismissOnBackdrop={step !== 4 && !confirmingClose}
      >
        <div className="-m-6 flex flex-col">
          {/* Header */}
          <div className="px-6 py-4 border-b border-brand-border flex items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="type-label text-brand-muted">
                Импорт лидов
              </div>
              <h2 className="text-lg font-semibold tracking-tight text-brand-primary mt-0.5">
                {STEP_LABELS[step]}
              </h2>
            </div>
            <button
              onClick={attemptClose}
              className="shrink-0 p-2.5 -mr-2 rounded-lg text-brand-muted hover:bg-brand-bg hover:text-brand-primary transition-colors"
              aria-label="Закрыть"
            >
              <X size={16} />
            </button>
          </div>

          {/* Step indicator. Bulk-update flow skips «Сопоставление». */}
          <Stepper current={step} isBulkUpdate={isBulkUpdateJob(job)} />

          {/* Body — scroll its own area, not the whole modal */}
          <div className="px-6 py-5">
            {step === 1 && (
              <UploadStep
                onOpenUnfinished={(j) => {
                  setJob(j);
                  setStep(4);
                }}
                onUploaded={(j) => {
                  setJob(j);
                  // bulk_update has no column-mapping step — server
                  // already returns status='previewed' with the
                  // computed diff. Skip directly to step 3.
                  setStep(isBulkUpdateJob(j) ? 3 : 2);
                }}
              />
            )}
            {step === 2 && job && (
              <MappingStep
                job={job}
                onBack={() => setStep(1)}
                onConfirmed={(j) => {
                  setJob(j);
                  setStep(3);
                }}
              />
            )}
            {step === 3 && job && isBulkUpdateJob(job) && (
              <BulkUpdatePreview
                job={job}
                onClose={onClose}
                onApplied={(j) => {
                  setJob(j);
                  setStep(4);
                }}
              />
            )}
            {step === 3 && job && !isBulkUpdateJob(job) && (
              <PreviewStep
                job={job}
                onBack={() => setStep(2)}
                onApplied={(j) => {
                  setJob(j);
                  setStep(4);
                }}
              />
            )}
            {step === 4 && job && (
              <ProgressStep
                jobId={job.id}
                initialJob={job}
                onClose={onClose}
              />
            )}
          </div>
        </div>
      </Modal>

      <Modal
        open={confirmingClose}
        onClose={() => setConfirmingClose(false)}
        title="Закрыть окно импорта?"
        size="max-w-sm"
      >
        <h3 className="type-section-title text-brand-primary">
          Закрыть окно импорта?
        </h3>
        <p className="mt-2 type-body text-brand-muted">
          Импорт ещё идёт. Закрыть окно? Импорт продолжится на сервере, а статус
          можно будет проверить в журнале.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmingClose(false)}>
            Остаться
          </Button>
          <Button
            variant="primary"
            onClick={() => {
              setConfirmingClose(false);
              onClose();
            }}
          >
            Закрыть
          </Button>
        </div>
      </Modal>
    </>
  );
}

function Stepper({
  current,
  isBulkUpdate,
}: {
  current: Step;
  isBulkUpdate: boolean;
}) {
  const items: Step[] = isBulkUpdate ? [1, 3, 4] : [1, 2, 3, 4];
  return (
    <div className="px-6 py-3 border-b border-brand-border bg-brand-bg/40">
      <ol className="flex items-center gap-2">
        {items.map((n, i) => {
          const state =
            n < current ? "done" : n === current ? "current" : "upcoming";
          // Display the visual position (1, 2, 3, …) rather than the
          // raw step index so the bulk_update flow reads 1/2/3 instead
          // of 1/3/4 with the gap.
          const displayNumber = i + 1;
          return (
            <li key={n} className="flex items-center gap-2 flex-1 min-w-0">
              <span
                className={clsx(
                  "shrink-0 w-6 h-6 rounded-full flex items-center justify-center text-xs font-semibold tabular-nums transition-colors",
                  state === "done" && "bg-success text-white",
                  state === "current" && "bg-brand-accent text-white",
                  state === "upcoming" && "bg-brand-bg text-brand-muted border border-brand-border",
                )}
                aria-current={state === "current" ? "step" : undefined}
              >
                {displayNumber}
              </span>
              <span
                className={clsx(
                  "text-xs font-semibold truncate hidden sm:inline",
                  state === "current" ? "text-brand-primary" : "text-brand-muted",
                )}
              >
                {STEP_LABELS[n]}
              </span>
              {i < items.length - 1 && (
                <span
                  className={clsx(
                    "h-px flex-1 transition-colors",
                    n < current ? "bg-success/40" : "bg-black/10",
                  )}
                  aria-hidden
                />
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
