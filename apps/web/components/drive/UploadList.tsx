import { X } from "lucide-react";
import type { DriveUpload } from "@/lib/hooks/use-drive-upload";
import { Button } from "@/components/ui/Button";

const STATUS = { waiting: "В очереди", sending: "Загружаем…" } as const;

/** Файлы, которые ещё не попали на Диск. Загруженный отсюда исчезает и
 *  появляется в списке. */
export function UploadList({
  uploads,
  onRetry,
  onDismiss,
}: {
  uploads: DriveUpload[];
  onRetry: (upload: DriveUpload) => void;
  onDismiss: (id: number) => void;
}) {
  return (
    <ul aria-label="Загрузка на Диск" aria-live="polite" className={uploads.length ? "mt-4 space-y-2" : undefined}>
      {uploads.map((upload) => (
        <li key={upload.id} className="flex flex-wrap items-center gap-3 rounded-xl bg-brand-bg px-4 py-3">
          <span className="min-w-0 flex-1">
            <span className="type-body block font-medium text-brand-primary [overflow-wrap:anywhere]">
              {upload.file.name}
            </span>
            <span className={`type-caption mt-1 block ${upload.status === "failed" ? "text-rose" : "text-brand-muted-strong"}`}>
              {upload.status === "failed" ? upload.error : STATUS[upload.status]}
            </span>
          </span>
          {upload.status === "failed" && (
            <span className="flex shrink-0 items-center gap-2">
              {upload.canRetry && (
                <Button variant="pill" size="sm" className="coarse:h-11" onClick={() => onRetry(upload)}>
                  Повторить
                </Button>
              )}
              <Button
                variant="ghost"
                size="icon-sm"
                className="coarse:h-11 coarse:w-11"
                aria-label={`Убрать из списка: ${upload.file.name}`}
                onClick={() => onDismiss(upload.id)}
              >
                <X size={14} aria-hidden />
              </Button>
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}
