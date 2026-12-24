"use client";
import { useEffect } from "react";
import { useErrorToast } from "@/lib/store/error-toast";
import { Toast } from "./Toast";

const VISIBLE_MS = 6000;

export function ErrorToast() {
  const { message, shown, hide } = useErrorToast();

  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(hide, VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [message, shown, hide]);

  return (
    <div
      role="alert"
      // z-[60]: выше окон (z-50). На телефоне — под шапкой: внизу там меню и
      // напоминания с кнопками.
      className="fixed inset-x-4 top-20 md:top-auto md:bottom-6 z-[60] flex justify-center pointer-events-none"
    >
      {message && <Toast key={shown} message={message} type="error" />}
    </div>
  );
}
