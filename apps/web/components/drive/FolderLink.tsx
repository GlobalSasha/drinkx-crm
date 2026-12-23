import { ExternalLink } from "lucide-react";
import type { DriveFolder } from "@/lib/types";
import { C } from "@/lib/design-system";
import { DriveFolderIcon } from "./icons";

/** Папка до привязки: название с путём ведёт на Диск, чтобы её проверить. */
export function FolderLink({
  folder,
  meta,
  note,
}: {
  folder: DriveFolder;
  meta?: string;
  note?: string | null;
}) {
  return (
    <a
      href={folder.url}
      target="_blank"
      rel="noopener noreferrer"
      className={`group flex min-h-11 min-w-0 flex-1 basis-56 items-center gap-3 rounded-md ${C.focusRing}`}
    >
      <DriveFolderIcon />
      <span className="min-w-0 flex-1">
        <span className="type-body font-medium text-brand-primary underline-offset-2 [overflow-wrap:anywhere] group-hover:underline">
          {folder.path.join(" / ")}{" "}
          <ExternalLink size={14} aria-hidden className="inline align-[-2px] text-brand-muted" />
          <span className="sr-only">, открыть на Google Диске в новой вкладке</span>
        </span>
        {meta && <span className="type-caption mt-1 block text-brand-muted">{meta}</span>}
        {note && <span className="type-caption mt-1 block text-warning">{note}</span>}
      </span>
    </a>
  );
}
