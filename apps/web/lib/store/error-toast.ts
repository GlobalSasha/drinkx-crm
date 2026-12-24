import { create } from "zustand";
import { ApiError } from "@/lib/api-client";
import { apiErrorDetail } from "@/lib/api-error";

/** Одно сообщение об отказе на всё приложение, рисует его <ErrorToast />. */
interface ErrorToastState {
  message: string | null;
  /** Растёт с каждым показом: тот же текст второй раз тоже держится полный срок. */
  shown: number;
  show: (message: string) => void;
  hide: () => void;
}

export const useErrorToast = create<ErrorToastState>((set) => ({
  message: null,
  shown: 0,
  show: (message) => set((s) => ({ message, shown: s.shown + 1 })),
  hide: () => set({ message: null }),
}));

/** «Не удалось …» и причина. Причину с сервера берём, только если она
 *  по-русски: английские тексты там для разработчиков. */
export function showActionError(message: string, error: unknown) {
  const detail = apiErrorDetail(error, "").trim();
  let reason = "Попробуйте ещё раз.";
  if (/[а-яё]/i.test(detail)) reason = detail[0]!.toUpperCase() + detail.slice(1);
  else if (error instanceof ApiError && error.status === 413) reason = "Файл слишком большой.";
  useErrorToast.getState().show(`${message}. ${reason}`);
}
