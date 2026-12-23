"use client";
import { ChevronRight } from "lucide-react";
import { C } from "@/lib/design-system";
import { modifiedLabel } from "@/lib/drive-files";
import { useLeadDrive } from "@/lib/hooks/use-lead-drive";
import { DriveFolderIcon, FileTypeIcon } from "./icons";

/** Блок «Документы» в левой колонке: последний файл и вход во вкладку. */
export function DocumentsCard({ leadId, onOpen }: { leadId: string; onOpen?: () => void }) {
  const { data } = useLeadDrive(leadId);
  if (!data?.enabled) return null;

  const { folder, latest } = data;
  const hint = data.missing
    ? "Папка на Диске не найдена"
    : folder
      ? "В папке пока нет файлов"
      : data.suggestions[0]
        ? `Нашли папку «${data.suggestions[0].name}»`
        : "Папка не привязана";

  return (
    <button
      type="button"
      onClick={onOpen}
      className={`block w-full rounded-card border border-brand-border bg-white p-4 text-left transition-colors hover:border-brand-muted ${C.focusRing}`}
    >
      <span className="mb-4 flex items-center justify-between gap-2">
        <span className="type-card-title text-brand-primary">
          Документы{" "}
          {folder && (
            <span className="type-body tabular-nums text-brand-muted">{folder.files_total}</span>
          )}
        </span>
        <ChevronRight size={16} aria-hidden className="shrink-0 text-brand-muted" />
      </span>
      <span className="flex items-center gap-3">
        {latest ? (
          <>
            <FileTypeIcon kind={latest.kind} className="h-8 w-7" />
            <span className="min-w-0 flex-1">
              <span className="type-body block font-medium text-brand-primary [overflow-wrap:anywhere]">
                {latest.name}
              </span>
              <span className="type-caption mt-1 block text-brand-muted">
                {[latest.modified_by, modifiedLabel(latest.modified_at)].filter(Boolean).join(" · ")}
              </span>
            </span>
          </>
        ) : (
          <>
            <DriveFolderIcon className="h-7 w-7" />
            <span className="type-body text-brand-muted">{hint}</span>
          </>
        )}
      </span>
    </button>
  );
}
