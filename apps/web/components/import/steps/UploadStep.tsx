"use client";

import { useCallback, useRef, useState } from "react";
import { AlertCircle, FileText, Loader2, Upload } from "lucide-react";
import { clsx } from "clsx";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { useUnfinishedImport, useUploadImport } from "@/lib/hooks/use-import";
import { ApiError } from "@/lib/api-client";
import type { ImportJobOut } from "@/lib/types";

const ACCEPTED_EXT = [".xlsx", ".csv", ".json", ".yaml", ".yml"] as const;
const ACCEPT_ATTR = ACCEPTED_EXT.join(",");
const MAX_MB = 10;

interface Props {
  onOpenUnfinished: (job: ImportJobOut) => void;
  onUploaded: (job: ImportJobOut) => void;
}

function fmtSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} МБ`;
}

export function UploadStep({ onOpenUnfinished, onUploaded }: Props) {
  const [picked, setPicked] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const upload = useUploadImport();
  const { data: unfinished } = useUnfinishedImport();

  const handlePick = useCallback((file: File) => {
    setError(null);
    if (file.size > MAX_MB * 1024 * 1024) {
      setError(`Файл слишком большой: ${fmtSize(file.size)}. Лимит: ${MAX_MB} МБ.`);
      return;
    }
    setPicked(file);
  }, []);

  function onInputChange(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (f) handlePick(f);
    // reset value so picking the same file twice still fires onChange
    e.target.value = "";
  }

  function onDrop(e: React.DragEvent) {
    e.preventDefault();
    setDragOver(false);
    const f = e.dataTransfer.files?.[0];
    if (f) handlePick(f);
  }

  function onDragOver(e: React.DragEvent) {
    e.preventDefault();
    if (!dragOver) setDragOver(true);
  }

  function onDragLeave(e: React.DragEvent) {
    e.preventDefault();
    setDragOver(false);
  }

  function startUpload() {
    if (!picked) return;
    setError(null);
    upload.mutate(picked, {
      onSuccess: onUploaded,
      onError: (err) => {
        const message =
          err instanceof ApiError
            ? typeof err.body === "object" && err.body && "detail" in err.body
              ? String((err.body as { detail?: unknown }).detail)
              : `Ошибка ${err.status}`
            : "Не удалось загрузить файл";
        setError(message);
        setPicked(null);
      },
    });
  }

  const busy = upload.isPending;

  return (
    <div className="space-y-4">
      {unfinished && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 px-4 py-3 rounded-card bg-warning/10">
          <p className="text-md text-brand-primary min-w-0 break-words">
            {unfinished.status === "running"
              ? `Импорт файла «${unfinished.source_filename}» ещё идёт`
              : `Импорт файла «${unfinished.source_filename}» прервался`}
            : обработано {unfinished.processed} из {unfinished.total_rows}. Не
            загружайте этот файл заново — появятся дубли.
          </p>
          <Button className="shrink-0" onClick={() => onOpenUnfinished(unfinished)}>
            Открыть
          </Button>
        </div>
      )}
      <div>
        <h3 className="text-base font-semibold tracking-tight text-brand-primary">
          Загрузите файл
        </h3>
        <p className="text-md text-brand-muted mt-1">
          Поддерживаются Excel, CSV, JSON, YAML — до {MAX_MB} МБ.
        </p>
      </div>

      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        onDrop={onDrop}
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        disabled={busy}
        className={clsx(
          "w-full rounded-card border-2 border-dashed transition duration-200 px-6 py-12 text-center flex flex-col items-center justify-center gap-3 outline-none",
          dragOver
            ? "border-brand-accent bg-brand-soft"
            : picked
              ? "border-success/40 bg-success/10"
              : "border-brand-border hover:border-brand-accent/60 hover:bg-brand-bg/60",
          busy && "opacity-60 cursor-wait",
        )}
      >
        {picked ? (
          <>
            <div className="w-12 h-12 rounded-card bg-success/10 text-success flex items-center justify-center">
              <FileText size={22} />
            </div>
            <div>
              <div className="text-sm font-semibold text-brand-primary">{picked.name}</div>
              <div className="text-xs tabular-nums text-brand-muted mt-0.5">
                {fmtSize(picked.size)}
              </div>
            </div>
            <div className="text-xs text-brand-muted">
              Нажмите чтобы выбрать другой файл
            </div>
          </>
        ) : (
          <>
            <div
              className={clsx(
                "w-12 h-12 rounded-card flex items-center justify-center transition-colors",
                dragOver
                  ? "bg-brand-accent text-white"
                  : "bg-brand-bg text-brand-muted",
              )}
            >
              <Upload size={22} />
            </div>
            <div>
              <div className="text-sm font-semibold text-brand-primary">
                Перетащите файл сюда
              </div>
              <div className="text-sm text-brand-muted mt-0.5">
                или нажмите чтобы выбрать
              </div>
            </div>
            <div className="flex flex-wrap gap-1 justify-center mt-1">
              {ACCEPTED_EXT.filter((e) => e !== ".yml").map((ext) => (
                <Badge key={ext}>{ext}</Badge>
              ))}
            </div>
          </>
        )}
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT_ATTR}
          className="sr-only"
          onChange={onInputChange}
          disabled={busy}
        />
      </button>

      {error && (
        <div className="flex items-start gap-2 text-md text-rose bg-rose/10 rounded-xl px-3 py-2.5">
          <AlertCircle size={14} className="shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      <div className="flex justify-end pt-2">
        <Button onClick={startUpload} disabled={!picked || busy}>
          {busy && <Loader2 size={14} className="animate-spin" />}
          {busy ? "Загружаем и анализируем…" : "Продолжить"}
        </Button>
      </div>
    </div>
  );
}
