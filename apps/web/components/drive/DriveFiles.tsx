"use client";
import { useEffect, useRef, useState } from "react";
import { ArrowDown, ChevronRight, ExternalLink, SlidersHorizontal, Upload } from "lucide-react";
import type { DriveFile, DriveFileGroup, DriveFolder } from "@/lib/types";
import { C } from "@/lib/design-system";
import { filesCount, GROUP_LABEL, modifiedLabel, sizeLabel, UPLOAD_ACCEPT } from "@/lib/drive-files";
import { useDriveFiles } from "@/lib/hooks/use-lead-drive";
import { useDriveUpload } from "@/lib/hooks/use-drive-upload";
import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/LoadingState";
import { SearchInput } from "@/components/ui/SearchInput";
import { DriveFolderIcon, DriveLogo, FileTypeIcon } from "./icons";
import { UploadList } from "./UploadList";

const ROW = `group -mx-2 flex min-h-16 items-start gap-3 rounded-md px-2 py-3 text-left transition-colors hover:bg-brand-bg sm:items-center ${C.focusRing}`;

/** Файлы папки клиента: подпапки, поиск, фильтр по типу. Строка открывает
 *  оригинал на Google Диске. Загруженное и брошенное мышью ложится в
 *  открытую сейчас папку. */
export function DriveFiles({
  leadId,
  folder,
  groups,
  note,
  menu,
}: {
  leadId: string;
  folder: DriveFolder;
  groups: DriveFileGroup[];
  note: string | null;
  menu?: React.ReactNode;
}) {
  const [opened, setOpened] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [group, setGroup] = useState<DriveFileGroup | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(timer);
  }, [text]);

  const list = useDriveFiles(leadId, folder.id, { folder: opened, q, group });
  const data = list.data;
  const filtered = q !== "" || group !== null;
  const crumbs = data?.breadcrumbs ?? [];

  function reset() {
    setText("");
    setQ("");
    setGroup(null);
  }

  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const { uploads, add, retry, dismiss } = useDriveUpload(leadId);

  function upload(files: File[]) {
    if (files.length === 0) return;
    // Поиск и фильтр спрятали бы новый файл.
    reset();
    add(files, opened);
  }

  return (
    <div
      className={dragging ? "rounded-xl outline-dashed outline-2 outline-offset-8 outline-brand-accent" : undefined}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        setDragging(false);
        upload([...e.dataTransfer.files]);
      }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <DriveLogo />
          <div className="min-w-0">
            <a
              href={folder.url}
              target="_blank"
              rel="noopener noreferrer"
              className={`type-card-title rounded-md text-brand-primary coarse:-my-3 coarse:inline-block coarse:py-3 [overflow-wrap:anywhere] transition-colors hover:text-brand-accent-text ${C.focusRing}`}
            >
              {folder.path.length > 1 && (
                <span className="hidden text-brand-muted sm:inline">
                  {folder.path.slice(0, -1).join(" / ")} /{" "}
                </span>
              )}
              {folder.name}{" "}
              <ExternalLink size={14} aria-hidden className="inline align-[-1px] text-brand-muted" />
              <span className="sr-only">, открыть папку на Google Диске в новой вкладке</span>
            </a>
            <p className="type-caption mt-1 text-brand-muted">{filesCount(folder.files_total)}</p>
            {note && <p className="type-caption mt-1 text-brand-muted">{note}</p>}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Button
            aria-label="Загрузить файлы"
            className="px-3 sm:px-4 coarse:h-11 coarse:min-w-11"
            onClick={() => input.current?.click()}
          >
            <Upload size={16} aria-hidden /> <span className="hidden sm:inline">Загрузить</span>
          </Button>
          {menu}
        </div>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept={UPLOAD_ACCEPT}
          aria-label="Файлы для загрузки"
          onChange={(e) => {
            upload([...(e.target.files ?? [])]);
            e.target.value = ""; // чтобы тот же файл можно было выбрать снова
          }}
        />
      </div>

      <UploadList uploads={uploads} onRetry={retry} onDismiss={dismiss} />

      {folder.files_total > 0 && (
        <div className="mt-4 flex gap-2 sm:mt-6">
          <div className="min-w-0 flex-1">
            <SearchInput
              size="sm"
              className="coarse:h-11"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Поиск по названию"
              aria-label="Поиск по названию"
            />
          </div>
          {groups.length > 1 && (
            <label className="relative shrink-0">
              <span className="sr-only">Тип файла</span>
              <SlidersHorizontal
                size={14}
                aria-hidden
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2"
              />
              <select
                value={group ?? ""}
                onChange={(e) => setGroup((e.target.value || null) as DriveFileGroup | null)}
                className={`type-label h-8 max-w-36 rounded-full border border-brand-border bg-white pl-8 pr-3 text-brand-primary coarse:h-11 ${C.focusRing}`}
              >
                <option value="">Все типы</option>
                {groups.map((g) => (
                  <option key={g} value={g}>{GROUP_LABEL[g]}</option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}

      {!filtered && crumbs.length > 1 && (
        <nav aria-label="Путь к папке" className="mt-4 flex flex-wrap items-center gap-1 type-label">
          {crumbs.map((crumb, i) =>
            i === crumbs.length - 1 ? (
              <span key={crumb.id} aria-current="page" className="px-1 text-brand-primary">
                {crumb.name}
              </span>
            ) : (
              <span key={crumb.id} className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => setOpened(i === 0 ? null : crumb.id)}
                  className={`rounded-md px-1 py-1 text-brand-muted transition-colors hover:text-brand-accent-text coarse:py-3 ${C.focusRing}`}
                >
                  {crumb.name}
                </button>
                <ChevronRight size={12} aria-hidden className="text-brand-muted" />
              </span>
            ),
          )}
        </nav>
      )}

      {!data ? (
        list.isError ? (
          <div className="mt-6">
            <p className="type-body text-brand-muted">
              {list.error.status === 404 ? "Этой папки больше нет на Диске." : "Не удалось загрузить список файлов."}
            </p>
            <Button
              variant="pill"
              className="mt-3"
              onClick={() => (opened ? setOpened(null) : list.refetch())}
            >
              {opened ? "К папке клиента" : "Повторить"}
            </Button>
          </div>
        ) : (
          <LoadingState label="Загружаем файлы…" />
        )
      ) : data.folders.length + data.files.length === 0 ? (
        <div className="mt-6" role="status">
          <p className="type-body text-brand-muted">
            {filtered
              ? "Ничего не нашли."
              : "Здесь пока пусто. Нажмите «Загрузить» или перетащите сюда файлы."}
          </p>
          {filtered && (
            <Button variant="pill" className="mt-3 coarse:h-11" onClick={reset}>Сбросить фильтры</Button>
          )}
        </div>
      ) : (
        <div aria-busy={list.isPlaceholderData} className={list.isPlaceholderData ? "opacity-60" : undefined}>
          <div aria-hidden className="mt-4 hidden justify-between border-b border-brand-border pb-2 type-label text-brand-muted sm:flex">
            <span>Название</span>
            <span className="flex items-center gap-1">Изменён <ArrowDown size={14} /></span>
          </div>
          <ul className="mt-2 divide-y divide-brand-panel sm:mt-0">
            {data.folders.map((sub) => (
              <li key={sub.id}>
                <button
                  type="button"
                  onClick={() => { reset(); setOpened(sub.id); }}
                  className={`${ROW} w-[calc(100%+1rem)]`}
                >
                  <DriveFolderIcon />
                  <span className="min-w-0 flex-1">
                    <span className="type-body block font-medium text-brand-primary [overflow-wrap:anywhere]">
                      {sub.name}
                    </span>
                    <span className="type-caption mt-1 block text-brand-muted">{filesCount(sub.files_total)}</span>
                  </span>
                  <ChevronRight size={16} aria-hidden className="shrink-0 self-center text-brand-muted" />
                </button>
              </li>
            ))}
            {data.files.map((file) => (
              <li key={file.id}><FileRow file={file} /></li>
            ))}
          </ul>
          {data.total > data.files.length && (
            <p className="type-caption mt-4 text-brand-muted">
              Показаны первые {data.files.length} из {data.total}. Остальные найдёт поиск, или{" "}
              <a href={data.url} target="_blank" rel="noopener noreferrer" className="text-brand-accent-text underline underline-offset-2">
                откройте папку на Диске
              </a>.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function FileRow({ file }: { file: DriveFile }) {
  const modified = modifiedLabel(file.modified_at);
  const meta = [file.modified_by, sizeLabel(file)].filter(Boolean).join(" · ");
  return (
    <a href={file.url} target="_blank" rel="noopener noreferrer" className={ROW}>
      <FileTypeIcon kind={file.kind} />
      <span className="min-w-0 flex-1">
        <span className="type-body block font-medium text-brand-primary underline-offset-2 [overflow-wrap:anywhere] group-hover:underline">
          {file.name}
        </span>
        <span className="type-caption mt-1 block text-brand-muted">
          {meta}
          {modified && <span className="sm:hidden">{meta && " · "}{modified}</span>}
        </span>
        {file.path.length > 1 && (
          <span className="type-caption mt-1 block text-brand-muted [overflow-wrap:anywhere]">
            {file.path.join(" / ")}
          </span>
        )}
      </span>
      {modified && (
        <time dateTime={file.modified_at ?? undefined} className="type-caption hidden whitespace-nowrap text-brand-muted sm:block">
          {modified}
        </time>
      )}
      <span className="sr-only">Откроется в новой вкладке</span>
    </a>
  );
}
