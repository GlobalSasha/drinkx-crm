"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import { MAX_UPLOAD_MB, uploadError } from "@/lib/drive-files";
import type { DriveFile } from "@/lib/types";

export type DriveUpload = {
  id: number;
  file: File;
  /** Подпапка, открытая в момент выбора; null — сама папка клиента. */
  folder: string | null;
  status: "waiting" | "sending" | "failed";
  error?: string;
  canRetry?: boolean;
};

/** Загрузка файлов в папку клиента: по одному, ошибка — у своего файла. */
export function useDriveUpload(leadId: string) {
  const qc = useQueryClient();
  const [uploads, setUploads] = useState<DriveUpload[]>([]);
  const nextId = useRef(1);
  const queue = useRef(Promise.resolve());
  const sending = uploads.some((u) => u.status !== "failed");

  // Закрыли вкладку браузера посреди загрузки — файл не дойдёт.
  useEffect(() => {
    if (!sending) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [sending]);

  const patch = (id: number, change: Partial<DriveUpload>) =>
    setUploads((all) => all.map((u) => (u.id === id ? { ...u, ...change } : u)));
  const dismiss = (id: number) => setUploads((all) => all.filter((u) => u.id !== id));

  async function send({ id, file, folder }: DriveUpload) {
    patch(id, { status: "sending" });
    const form = new FormData();
    form.append("file", file);
    if (folder) form.append("folder", folder);
    try {
      await api.postFormData<DriveFile>(`/leads/${leadId}/drive/files`, form);
    } catch (error) {
      patch(id, { status: "failed", ...uploadError(error) });
      return;
    }
    await qc.invalidateQueries({ queryKey: ["lead-drive", leadId] });
    dismiss(id);
  }

  function enqueue(upload: DriveUpload) {
    queue.current = queue.current.then(() => send(upload));
  }

  function add(files: File[], folder: string | null) {
    const added = files.map((file): DriveUpload => {
      const base = { id: nextId.current++, file, folder };
      return file.size > MAX_UPLOAD_MB * 1024 * 1024
        ? { ...base, status: "failed", ...uploadError(null, true) }
        : { ...base, status: "waiting" };
    });
    setUploads((all) => [...all, ...added]);
    added.filter((u) => u.status === "waiting").forEach(enqueue);
  }

  function retry(upload: DriveUpload) {
    patch(upload.id, { status: "waiting", error: undefined });
    enqueue(upload);
  }

  return { uploads, add, retry, dismiss };
}
