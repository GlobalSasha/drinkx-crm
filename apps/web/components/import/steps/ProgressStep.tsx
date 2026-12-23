"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import { clsx } from "clsx";

import { Button } from "@/components/ui/Button";
import { useApplyImport, useImportJob } from "@/lib/hooks/use-import";
import { POOL_FACETS_KEY } from "@/lib/hooks/use-leads";
import type { ImportJobOut } from "@/lib/types";

interface Props {
  jobId: string;
  initialJob: ImportJobOut;
  onClose: () => void;
}

export function ProgressStep({ jobId, initialJob, onClose }: Props) {
  const router = useRouter();
  const query = useImportJob(jobId);
  const job = query.data ?? initialJob;

  const total = Math.max(job.total_rows, 1);
  const processed = Math.min(job.processed, total);
  const percent = Math.round((processed / total) * 100);

  const isRunning = job.status === "running";
  const isSucceeded = job.status === "succeeded";
  const isFailed = job.status === "failed";
  const isInterrupted = isFailed && job.resumable;

  const resume = useApplyImport();
  const [resumeError, setResumeError] = useState<string | null>(null);

  function startResume() {
    setResumeError(null);
    resume.mutate(jobId, {
      onError: (err) => {
        // 409 — импорт уже продолжили в другом окне: покажем, что с ним.
        if (err.status === 409) {
          void query.refetch();
          return;
        }
        setResumeError("Не удалось продолжить импорт. Попробуйте ещё раз через минуту.");
      },
    });
  }

  // Новые карточки легли в базу — списки и счётчики фильтров должны их
  // увидеть сразу, а не после истечения кэша (BUG-50). Импорт «с ошибками»
  // тоже успевает создать часть карточек, поэтому сбрасываем и после него.
  const finished = isSucceeded || isFailed;
  const qc = useQueryClient();
  useEffect(() => {
    if (!finished) return;
    qc.invalidateQueries({ queryKey: ["leads"] });
    qc.invalidateQueries({ queryKey: ["leads-pool"] });
    qc.invalidateQueries({ queryKey: POOL_FACETS_KEY });
  }, [finished, qc]);

  function goToPool() {
    router.push("/leads-pool");
    onClose();
  }

  return (
    <div className="space-y-5">
      <div>
        <h3 className="text-base font-semibold tracking-tight text-brand-primary">
          {isRunning && "Импорт выполняется"}
          {isSucceeded && "Импорт завершён"}
          {isInterrupted && "Импорт прервался"}
          {isFailed && !isInterrupted && "Импорт завершён с ошибками"}
        </h3>
        <p className="text-md text-brand-muted mt-1">
          {isRunning &&
            "Не закрывайте окно — мы создаём карточки одну за другой и обновляем счётчики каждые две секунды."}
          {isInterrupted &&
            "Нажмите «Продолжить» — импорт пойдёт с места остановки, готовые карточки не повторятся. Не загружайте файл заново."}
          {(isSucceeded || (isFailed && !isInterrupted)) && "Можно перейти к базе лидов."}
        </p>
      </div>

      {/* Progress bar */}
      <div className="space-y-2">
        <div className="flex items-baseline justify-between text-sm text-brand-muted">
          <span>
            <span className="font-semibold text-brand-primary tabular-nums">{processed}</span>
            <span className="text-brand-muted"> / </span>
            <span className="tabular-nums">{job.total_rows}</span>
          </span>
          <span className="text-brand-muted tabular-nums">{percent}%</span>
        </div>
        <div className="relative h-2 rounded-full bg-brand-bg overflow-hidden">
          <div
            className={clsx(
              "absolute inset-y-0 left-0 transition-[width] duration-500 ease-out",
              isFailed ? "bg-rose/100" : "bg-brand-accent",
            )}
            style={{ width: `${Math.max(percent, 2)}%` }}
            aria-hidden
          />
        </div>
      </div>

      {/* Counter row */}
      <div className="grid grid-cols-3 gap-3">
        <Counter label="Обработано" value={processed} tone="neutral" />
        <Counter label="Успешно" value={job.succeeded} tone="success" />
        <Counter label="Ошибок" value={job.failed} tone="warning" />
      </div>

      {/* Final-state banner */}
      {isSucceeded && (
        <div className="flex items-start gap-3 px-4 py-3 rounded-card bg-success/10 text-success">
          <CheckCircle2 size={16} className="mt-0.5 shrink-0" />
          <div className="text-md leading-relaxed">
            Импортировано{" "}
            <span className="font-semibold tabular-nums">{job.succeeded}</span>{" "}
            {pluralKartochek(job.succeeded)}.
            {job.failed > 0 && (
              <span className="text-warning">
                {" "}
                {job.failed} строк пропущено — детали в журнале.
              </span>
            )}
          </div>
        </div>
      )}

      {isFailed && (
        <div className="flex items-start gap-3 px-4 py-3 rounded-card bg-warning/10 text-warning">
          <AlertTriangle size={16} className="mt-0.5 shrink-0" />
          <div className="text-md leading-relaxed">
            Импортировано{" "}
            <span className="font-semibold tabular-nums">{job.succeeded}</span>,
            пропущено{" "}
            <span className="font-semibold tabular-nums">{job.failed}</span>.
            {job.error_summary && (
              <div className="mt-1 text-xs opacity-80">
                {job.error_summary}
              </div>
            )}
          </div>
        </div>
      )}

      {resumeError && <p className="text-md text-rose">{resumeError}</p>}

      <div className="flex items-center justify-end pt-1">
        {isRunning && (
          <span className="inline-flex items-center gap-2 text-sm text-brand-muted">
            <Loader2 size={14} className="animate-spin" />
            Опрашиваем сервер каждые 2 сек.
          </span>
        )}
        {isSucceeded && (
          <Button onClick={goToPool}>Перейти к базе лидов</Button>
        )}
        {isFailed && (
          <div className="flex items-center gap-2">
            <button
              onClick={goToPool}
              className="text-sm font-semibold text-brand-muted hover:text-brand-primary transition-colors"
            >
              К базе лидов
            </button>
            {isInterrupted ? (
              <Button onClick={startResume} disabled={resume.isPending}>
                {resume.isPending && <Loader2 size={14} className="animate-spin" />}
                Продолжить
              </Button>
            ) : (
              <Button onClick={onClose}>Закрыть</Button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function pluralKartochek(n: number): string {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod100 >= 11 && mod100 <= 14) return "карточек";
  if (mod10 === 1) return "карточка";
  if (mod10 >= 2 && mod10 <= 4) return "карточки";
  return "карточек";
}

function Counter({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone: "success" | "warning" | "neutral";
}) {
  const valueColor = {
    success: "text-success",
    warning: value > 0 ? "text-warning" : "text-brand-muted",
    neutral: "text-brand-primary",
  }[tone];
  return (
    <div className="rounded-xl bg-brand-bg px-3 py-2.5 flex flex-col gap-0.5">
      <span className="type-label text-brand-muted">
        {label}
      </span>
      <span className={`text-xl font-semibold tabular-nums ${valueColor}`}>
        {value}
      </span>
    </div>
  );
}
