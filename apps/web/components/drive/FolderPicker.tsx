"use client";
import { useEffect, useState } from "react";
import { ChevronRight } from "lucide-react";
import { C } from "@/lib/design-system";
import { driveError, filesCount, sharedNote } from "@/lib/drive-files";
import { useDriveFolders, useLinkDriveFolder } from "@/lib/hooks/use-lead-drive";
import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/LoadingState";
import { Modal } from "@/components/ui/Modal";
import { SearchInput } from "@/components/ui/SearchInput";
import { FolderLink } from "./FolderLink";

/** Выбор папки клиента вручную. */
export function FolderPicker({
  leadId,
  company,
  onClose,
}: {
  leadId: string;
  company: string;
  onClose: () => void;
}) {
  const [parent, setParent] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const link = useLinkDriveFolder();

  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  const list = useDriveFolders(leadId, { parent: q ? null : parent, q });
  const crumbs = list.data?.breadcrumbs ?? [];

  function open(id: string | null) {
    setText("");
    setQ("");
    setParent(id);
  }

  return (
    <Modal open onClose={onClose} title={`Папка клиента: ${company}`} size="max-w-2xl">
      <p aria-hidden className="type-card-title text-brand-primary [overflow-wrap:anywhere]">
        Папка клиента: {company}
      </p>
      <div className="mt-4">
        <SearchInput
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Название папки"
          aria-label="Название папки"
          className="coarse:h-11"
        />
      </div>
      {!q && crumbs.length > 1 && (
        <nav aria-label="Путь к папке" className="mt-3 flex flex-wrap items-center gap-1 type-label">
          {crumbs.map((crumb, i) =>
            i === crumbs.length - 1 ? (
              <span key={crumb.id} aria-current="page" className="px-1 text-brand-primary">{crumb.name}</span>
            ) : (
              <span key={crumb.id} className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => open(i === 0 ? null : crumb.id)}
                  className={`rounded-md px-1 py-1 text-brand-muted hover:text-brand-accent-text coarse:py-3 ${C.focusRing}`}
                >
                  {crumb.name}
                </button>
                <ChevronRight size={12} aria-hidden className="text-brand-muted" />
              </span>
            ),
          )}
        </nav>
      )}
      {link.isError && (
        <p role="alert" className="type-caption mt-3 text-rose">{driveError(link.error)}</p>
      )}
      <div className="mt-3 max-h-[50vh] overflow-y-auto">
        {!list.data ? (
          list.isError ? (
            <p role="alert" className="type-body py-6 text-brand-muted">{driveError(list.error)}</p>
          ) : (
            <LoadingState label="Загружаем папки…" />
          )
        ) : list.data.folders.length === 0 ? (
          <p role="status" className="type-body py-6 text-brand-muted">
            {q ? "Такой папки не нашли." : "Внутри нет папок."}
          </p>
        ) : (
          <ul className="divide-y divide-brand-panel">
            {list.data.folders.map((folder) => (
              <li key={folder.id} className="flex flex-wrap items-center gap-2 px-1 py-3">
                <FolderLink
                  folder={q ? folder : { ...folder, path: [folder.name] }}
                  meta={filesCount(folder.files_total)}
                  note={sharedNote(folder.linked_leads)}
                />
                {folder.has_folders && (
                  <Button variant="ghost" size="sm" className="coarse:h-11" onClick={() => open(folder.id)}>
                    Папки внутри
                  </Button>
                )}
                {folder.linkable && (
                  <Button
                    variant="pill"
                    size="sm"
                    className="coarse:h-11"
                    disabled={link.isPending}
                    aria-label={`Привязать папку «${folder.name}»`}
                    onClick={() =>
                      link.mutate({ leadId, folderId: folder.id }, { onSuccess: onClose })
                    }
                  >
                    Привязать
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="mt-4 flex justify-end">
        <Button variant="ghost" className="coarse:h-11" onClick={onClose}>Закрыть</Button>
      </div>
    </Modal>
  );
}
