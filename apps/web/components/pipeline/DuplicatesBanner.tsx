"use client";
import { Copy } from "lucide-react";
import { Button } from "@/components/ui/Button";

function clientsWord(n: number): string {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return "клиент";
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return "клиента";
  return "клиентов";
}

/** Плашка над доской: сколько клиентов записано дважды, и кнопка разбора. */
export function DuplicatesBanner({ clients, onReview }: { clients: number; onReview: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-3 mx-4 sm:mx-6 mt-3 px-4 py-2 rounded-lg bg-brand-soft text-sm text-brand-primary">
      <Copy size={14} className="text-brand-accent-text shrink-0" aria-hidden />
      <span className="min-w-0">
        Похоже, <b>{clients} {clientsWord(clients)}</b> записаны в CRM дважды
      </span>
      <Button type="button" size="sm" className="ml-auto" onClick={onReview}>
        Разобрать
      </Button>
    </div>
  );
}
