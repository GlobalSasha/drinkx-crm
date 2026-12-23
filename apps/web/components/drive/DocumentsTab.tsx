"use client";
import { useState } from "react";
import { MoreHorizontal, RefreshCw, Unlink } from "lucide-react";
import type { LeadDrive, LeadOut } from "@/lib/types";
import { driveError, filesCount, modifiedLabel, sharedNote } from "@/lib/drive-files";
import { useLeadDrive, useLinkDriveFolder, useUnlinkDriveFolder } from "@/lib/hooks/use-lead-drive";
import { Button } from "@/components/ui/Button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/DropdownMenu";
import { LoadingState } from "@/components/ui/LoadingState";
import { Modal } from "@/components/ui/Modal";
import { DriveFiles } from "./DriveFiles";
import { FolderPicker } from "./FolderPicker";
import { FolderLink } from "./FolderLink";
import { DriveLogo } from "./icons";

/** Вкладка «Документы»: папка клиента на Google Диске. CRM читает её и
 *  добавляет новые файлы; удалять и менять не умеет. */
export function DocumentsTab({ lead, readOnly = false }: { lead: LeadOut; readOnly?: boolean }) {
  const drive = useLeadDrive(lead.id);
  const [picking, setPicking] = useState(false);
  const [unlinking, setUnlinking] = useState(false);
  const unlink = useUnlinkDriveFolder();
  const data = drive.data;

  if (!data) {
    return (
      <Panel>
        {drive.isError ? (
          <Message title="Не удалось загрузить документы" text="Файлы на Google Диске на месте.">
            <Button variant="pill" onClick={() => drive.refetch()}>Повторить</Button>
          </Message>
        ) : (
          <LoadingState label="Загружаем документы…" />
        )}
      </Panel>
    );
  }
  if (!data.enabled) return null;
  if (!data.ready) {
    return (
      <Panel>
        <Message
          title="Список файлов ещё загружается"
          text="CRM впервые читает Google Диск. Это займёт несколько минут."
        >
          <Button variant="pill" onClick={() => drive.refetch()} disabled={drive.isFetching}>
            Проверить снова
          </Button>
        </Message>
      </Panel>
    );
  }

  const linked = data.folder !== null || data.missing;
  const menu = linked && !readOnly && (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label="Действия с папкой" className="shrink-0 coarse:h-11 coarse:w-11">
          <MoreHorizontal size={16} aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={() => setPicking(true)}>
          <RefreshCw size={14} aria-hidden /> Выбрать другую папку
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => { unlink.reset(); setUnlinking(true); }}>
          <Unlink size={14} aria-hidden /> Отвязать папку
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );

  return (
    <Panel>
      {data.stale && (
        <p className="mb-4 rounded-xl bg-brand-bg px-4 py-3 type-caption text-brand-muted-strong">
          Google Диск давно не отвечает. Список файлов — на {modifiedLabel(data.synced_at) ?? "прошлую загрузку"}.
        </p>
      )}
      {data.folder ? (
        <DriveFiles
          key={data.folder.id}
          leadId={lead.id}
          folder={data.folder}
          groups={data.groups}
          note={sharedNote(data.shared_leads)}
          menu={menu}
        />
      ) : data.missing ? (
        <div className="flex items-start justify-between gap-3">
          <Message
            title="Папка на Диске не найдена"
            text="Её удалили, перенесли или закрыли к ней доступ. Когда папка вернётся, файлы появятся здесь сами."
          >
            {!readOnly && <Button onClick={() => setPicking(true)}>Выбрать другую</Button>}
          </Message>
          {menu}
        </div>
      ) : (
        <Unlinked leadId={lead.id} data={data} readOnly={readOnly} onPick={() => setPicking(true)} />
      )}

      {picking && (
        <FolderPicker leadId={lead.id} company={lead.company_name} onClose={() => setPicking(false)} />
      )}
      <Modal open={unlinking} onClose={() => setUnlinking(false)} title="Отвязать папку">
        <p aria-hidden className="type-card-title text-brand-primary">Отвязать папку?</p>
        <p className="type-body mt-2 text-brand-muted">
          На Google Диске ничего не изменится: папка и файлы останутся на месте. Из карточки
          пропадёт только их список.
        </p>
        {unlink.isError && (
          <p role="alert" className="type-caption mt-3 text-rose">{driveError(unlink.error)}</p>
        )}
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <Button variant="ghost" onClick={() => setUnlinking(false)}>Отмена</Button>
          <Button
            disabled={unlink.isPending}
            onClick={() => unlink.mutate({ leadId: lead.id }, { onSuccess: () => setUnlinking(false) })}
          >
            Отвязать
          </Button>
        </div>
      </Modal>
    </Panel>
  );
}

function Panel({ children }: { children: React.ReactNode }) {
  return (
    <section
      aria-label="Документы на Google Диске"
      className="rounded-card border border-brand-border bg-white p-4 sm:p-6"
    >
      {children}
    </section>
  );
}

function Message({
  title,
  text,
  children,
}: {
  title: string;
  text: string;
  children?: React.ReactNode;
}) {
  return (
    <div className="min-w-0">
      <div className="flex items-center gap-3">
        <DriveLogo />
        <h3 className="type-card-title text-brand-primary">{title}</h3>
      </div>
      <p className="type-body mt-2 text-brand-muted">{text}</p>
      {children && <div className="mt-4 flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

function Unlinked({
  leadId,
  data,
  readOnly,
  onPick,
}: {
  leadId: string;
  data: LeadDrive;
  readOnly: boolean;
  onPick: () => void;
}) {
  const link = useLinkDriveFolder();
  if (readOnly) {
    return (
      <Message title="Папка не привязана" text="Привязать папку клиента может ответственный за лид." />
    );
  }
  const found = data.suggestions;
  if (found.length === 0) {
    return (
      <Message
        title="Папка не привязана"
        text="Папку с похожим названием на Google Диске не нашли. Выберите её сами."
      >
        <Button onClick={onPick}>Выбрать папку</Button>
      </Message>
    );
  }
  return (
    <div>
      <div className="flex items-center gap-3">
        <DriveLogo />
        <h3 className="type-card-title text-brand-primary">
          {found.length === 1 ? `Нашли папку «${found[0].name}»` : "Нашли похожие папки"}
        </h3>
      </div>
      <p className="type-body mt-2 text-brand-muted">
        Откройте папку и проверьте, что она этого клиента. Потом привяжите к лиду.
      </p>
      <ul className="my-4 space-y-3">
        {found.map((folder) => {
          const note = sharedNote(folder.linked_leads);
          const meta = [filesCount(folder.files_total), modifiedLabel(folder.modified_at)];
          return (
            <li
              key={folder.id}
              className="flex flex-wrap items-center gap-3 rounded-lg border border-brand-border p-4"
            >
              <FolderLink folder={folder} meta={meta.filter(Boolean).join(" · ")} note={note} />
              <Button
                className="w-full sm:w-auto coarse:h-11"
                disabled={link.isPending}
                onClick={() => link.mutate({ leadId, folderId: folder.id })}
              >
                Привязать папку
              </Button>
            </li>
          );
        })}
      </ul>
      {link.isError && (
        <p role="alert" className="type-caption mb-3 text-rose">{driveError(link.error)}</p>
      )}
      <Button variant="ghost" className="coarse:h-11" onClick={onPick}>Выбрать другую</Button>
    </div>
  );
}
