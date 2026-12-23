import { ApiError } from "@/lib/api-client";
import type { DriveFile, DriveFileGroup, DriveFileKind } from "@/lib/types";

/** Тип словами: для скринридера и вместо размера у файлов Google. */
export const KIND_LABEL: Record<DriveFileKind, string> = {
  word: "Word",
  excel: "Excel",
  excel_macro: "Excel с макросами",
  powerpoint: "PowerPoint",
  pdf: "PDF",
  image: "Изображение",
  gdoc: "Google Документ",
  gsheet: "Google Таблица",
  gslides: "Google Презентация",
  other: "Файл",
};

export const GROUP_LABEL: Record<DriveFileGroup, string> = {
  documents: "Документы",
  tables: "Таблицы",
  presentations: "Презентации",
  pdf: "PDF",
  images: "Изображения",
  other: "Прочие",
};

/** «1 файл», «3 файла», «12 файлов». */
export function plural(n: number, one: string, few: string, many: string): string {
  const mod100 = n % 100;
  const mod10 = n % 10;
  const word =
    mod100 >= 11 && mod100 <= 14 ? many : mod10 === 1 ? one : mod10 >= 2 && mod10 <= 4 ? few : many;
  return `${n.toLocaleString("ru-RU")} ${word}`;
}

export const filesCount = (n: number) => plural(n, "файл", "файла", "файлов");

/** Размер или, у документов Google, их тип: размера у них нет. */
export function sizeLabel(file: Pick<DriveFile, "kind" | "size">): string | null {
  if (file.kind.startsWith("g")) return KIND_LABEL[file.kind];
  if (file.size == null) return null;
  const format = (value: number, unit: string) =>
    `${value.toLocaleString("ru-RU", { maximumFractionDigits: value < 10 ? 1 : 0 })} ${unit}`;
  if (file.size < 1024 * 1024) return `${Math.max(1, Math.round(file.size / 1024))} КБ`;
  if (file.size < 1024 ** 3) return format(file.size / 1024 ** 2, "МБ");
  return format(file.size / 1024 ** 3, "ГБ");
}

/** «Сегодня, 14:32», «Вчера, 17:05», «18 дек., 12:40», «24 нояб. 2025 г.». */
export function modifiedLabel(iso: string | null, now: Date = new Date()): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  const time = date.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const daysAgo = Math.round((day(now) - day(date)) / 86_400_000);
  if (daysAgo === 0) return `Сегодня, ${time}`;
  if (daysAgo === 1) return `Вчера, ${time}`;
  if (date.getFullYear() === now.getFullYear()) {
    return `${date.toLocaleDateString("ru-RU", { day: "numeric", month: "short" })}, ${time}`;
  }
  return date.toLocaleDateString("ru-RU", { day: "numeric", month: "short", year: "numeric" });
}

/** Предупреждение об общей папке или null. */
export function sharedNote(others: number): string | null {
  if (others <= 0) return null;
  return `Эта же папка у ${others === 1 ? "ещё одного лида" : `ещё ${others} лидов`}`;
}

/** Текст ошибки от сервера или общий. */
export function driveError(error: unknown): string {
  const detail = error instanceof ApiError ? (error.body as { detail?: unknown } | null)?.detail : null;
  return typeof detail === "string" ? detail : "Не получилось. Попробуйте ещё раз";
}

export const MAX_UPLOAD_MB = 25;

/** Что CRM принимает — тот же список, что в app/activity/files.py. */
export const UPLOAD_ACCEPT =
  ".pdf,.doc,.docx,.xls,.xlsx,.xlsm,.pptx,.csv,.txt,.md,.rtf,.png,.jpg,.jpeg,.gif,.webp,.heic,.mp3,.wav,.m4a,.ogg";

/** Почему файл не загрузился и есть ли смысл повторять. */
export function uploadError(error: unknown, tooBig = false): { error: string; canRetry: boolean } {
  const status = error instanceof ApiError ? error.status : null;
  // 413 может ответить и nginx — своей страницей, а не текстом.
  if (tooBig || status === 413) {
    return { error: `Файл больше ${MAX_UPLOAD_MB} МБ. Положите его в папку на Диске`, canRetry: false };
  }
  if (status === 400) return { error: driveError(error), canRetry: false };
  if (status === 404) return { error: "Папка недоступна. Обновите страницу", canRetry: false };
  return { error: "Не удалось загрузить", canRetry: true };
}
