"use client";

import { useEffect, useState } from "react";
import { ChevronLeft, ExternalLink } from "lucide-react";
import { DriveFolderIcon, FileTypeIcon } from "@/components/drive/icons";
import { Button } from "@/components/ui/Button";
import { SearchInput } from "@/components/ui/SearchInput";
import { C } from "@/lib/design-system";
import { useDriveFiles, useLeadDrive } from "@/lib/hooks/use-lead-drive";
import { useUpdateProject } from "@/lib/hooks/use-projects";
import { safeHref } from "@/lib/safe-url";
import type { DriveFile, ProjectOut } from "@/lib/types";
import { EditableListCard } from "./EditableListCard";
import { Field, FIELD, TOUCH } from "./form";

/** Ссылки на договор и допсоглашение: вставленные или из папки лида. */
export function DocumentsLinksCard({ project }: { project: ProjectOut }) {
  const update = useUpdateProject(project.id);
  return (
    <EditableListCard
      title="Документы"
      what="документы"
      addLabel="Ещё ссылка"
      empty="Ссылок на договор и допсоглашение пока нет"
      items={project.documents}
      canEdit={project.can_edit}
      blank={{ title: "", url: "" }}
      renderItem={(d) => (
        <a
          href={safeHref(d.url)}
          target="_blank"
          rel="noopener noreferrer"
          className={`rounded-md underline underline-offset-4 coarse:inline-flex coarse:min-h-11 coarse:items-center ${C.focusRing}`}
        >
          <span>
            {d.title || d.url}{" "}
            <ExternalLink size={14} aria-hidden className="inline text-brand-muted" />
            <span className="sr-only">, откроется в новой вкладке</span>
          </span>
        </a>
      )}
      renderFields={({ draft, update: set, autoFocus }) => (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Ссылка">
            <input
              autoFocus={autoFocus}
              inputMode="url"
              maxLength={2000}
              placeholder="https://"
              value={draft.url ?? ""}
              onChange={(e) => set({ url: e.target.value })}
              className={FIELD}
            />
          </Field>
          <Field label="Название" optional>
            <input
              maxLength={200}
              placeholder="Договор"
              value={draft.title ?? ""}
              onChange={(e) => set({ title: e.target.value })}
              className={FIELD}
            />
          </Field>
        </div>
      )}
      extra={(append) => (
        <DriveChoice
          leadId={project.lead_id}
          onPick={(file) => append({ title: file.name.slice(0, 200), url: file.url })}
        />
      )}
      onSave={(documents) => update.mutateAsync({ documents })}
    />
  );
}

function DriveChoice({ leadId, onPick }: { leadId: string; onPick: (file: DriveFile) => void }) {
  const { data: drive } = useLeadDrive(leadId);
  const [open, setOpen] = useState(false);
  if (!drive?.enabled) return null;
  if (!drive.folder || drive.missing) {
    return (
      <p className="type-caption text-brand-muted">
        Чтобы выбирать файлы с Google Диска, привяжите папку в карточке лида
      </p>
    );
  }
  if (!open) {
    return (
      <Button
        type="button"
        variant="link"
        className={`h-auto px-0 ${TOUCH}`}
        onClick={() => setOpen(true)}
      >
        Выбрать файл из папки лида
      </Button>
    );
  }
  return (
    <DrivePicker
      leadId={leadId}
      rootId={drive.folder.id}
      onPick={(file) => {
        onPick(file);
        setOpen(false);
      }}
      onClose={() => setOpen(false)}
    />
  );
}

const ROW = `flex min-h-11 w-full items-center gap-3 rounded-md px-3 py-2 text-left type-body text-brand-primary transition-colors hover:bg-brand-panel [overflow-wrap:anywhere] ${C.focusRing}`;

function DrivePicker({
  leadId,
  rootId,
  onPick,
  onClose,
}: {
  leadId: string;
  rootId: string;
  onPick: (file: DriveFile) => void;
  onClose: () => void;
}) {
  // Путь от папки лида; последний — открытая папка.
  const [path, setPath] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  const { data, isError } = useDriveFiles(leadId, rootId, {
    folder: path.at(-1) ?? null,
    q,
    group: null,
  });
  const nothing = data && data.files.length === 0 && data.folders.length === 0;

  return (
    <div className="flex w-full flex-col gap-2 rounded-lg bg-brand-bg p-3">
      <SearchInput
        size="sm"
        className="coarse:h-11"
        value={text}
        onChange={(e) => setText(e.target.value)}
        // Enter в поиске не должен сохранять всю карточку.
        onKeyDown={(e) => {
          if (e.key === "Enter") e.preventDefault();
        }}
        placeholder="Поиск по названию"
        aria-label="Поиск файла в папке лида"
      />
      <ul className="max-h-64 overflow-y-auto">
        {path.length > 0 && !q && (
          <li>
            <button type="button" className={ROW} onClick={() => setPath(path.slice(0, -1))}>
              <ChevronLeft size={16} aria-hidden /> Назад
            </button>
          </li>
        )}
        {data?.folders.map((folder) => (
          <li key={folder.id}>
            <button
              type="button"
              className={ROW}
              onClick={() => {
                setText("");
                setQ("");
                setPath([...path, folder.id]);
              }}
            >
              <DriveFolderIcon className="h-6 w-6" /> {folder.name}
            </button>
          </li>
        ))}
        {data?.files.map((file) => (
          <li key={file.id}>
            <button type="button" className={ROW} onClick={() => onPick(file)}>
              <FileTypeIcon kind={file.kind} className="h-6 w-6" /> {file.name}
            </button>
          </li>
        ))}
      </ul>
      {!data && (
        <p className="type-caption text-brand-muted">
          {isError ? "Не удалось загрузить файлы" : "Загружаем файлы…"}
        </p>
      )}
      {nothing && (
        <p className="type-caption text-brand-muted">
          {q ? "Ничего не нашли" : "В папке пока нет файлов"}
        </p>
      )}
      <Button type="button" variant="ghost" size="sm" className={`self-start ${TOUCH}`} onClick={onClose}>
        Закрыть
      </Button>
    </div>
  );
}
