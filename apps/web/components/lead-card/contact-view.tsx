import { Facebook, Instagram, Linkedin, Mail, Phone, Send as TgSend } from "lucide-react";
import type { ContactOut } from "@/lib/types";
import { C } from "@/lib/design-system";
import { socialHref } from "@/lib/safe-url";

// Общий вид контакта: вкладка «Контакты» и «Основной контакт» слева.

const ROLE_LABELS: Record<string, string> = {
  economic_buyer: "ключевой ЛПР",
  champion: "чемпион",
  technical_buyer: "технический",
  operational_buyer: "операционный",
};

/**
 * Нужна ли проверка. Окно контакта долго ставило «to_verify» всем, кого
 * добавили вручную, поэтому ручному контакту верим, пока менеджер сам не
 * выбрал «Не проверен» (confidence = low).
 */
export function needsCheck(c: ContactOut): boolean {
  if (c.verified_status !== "to_verify") return false;
  return c.source !== "manual" || c.confidence === "low";
}

/** Должность и роль в сделке одной строкой; null — ничего не указано. */
export function contactSubtitle(c: ContactOut): string | null {
  const role = c.role_type ? ROLE_LABELS[c.role_type] : null;
  return [c.title?.trim(), role].filter(Boolean).join(" · ") || null;
}

function initialsOf(name: string | null): string {
  const parts = (name || "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

/** Кружок нейтральный: цвет от букв имени читался как сигнал. */
export function ContactAvatar({ name }: { name: string | null }) {
  return (
    <span
      aria-hidden
      className="shrink-0 w-10 h-10 rounded-full flex items-center justify-center type-label font-semibold bg-brand-panel text-brand-primary"
    >
      {initialsOf(name)}
    </span>
  );
}

/** Телефон, почта и соцсети; null, если связаться не с чем. */
export function ContactLinks({ contact }: { contact: ContactOut }) {
  // instagram_url / facebook_url бэкенд пока не отдаёт — появятся сами.
  const extra = contact as ContactOut & {
    instagram_url?: string | null;
    facebook_url?: string | null;
  };
  const links = [
    { icon: Phone, label: contact.phone, href: contact.phone && `tel:${contact.phone}` },
    { icon: Mail, label: contact.email, href: contact.email && `mailto:${contact.email}` },
    { icon: TgSend, label: "Telegram", href: socialHref(contact.telegram_url, "telegram"), external: true },
    { icon: Linkedin, label: "LinkedIn", href: socialHref(contact.linkedin_url, "linkedin"), external: true },
    { icon: Instagram, label: "Instagram", href: socialHref(extra.instagram_url, "instagram"), external: true },
    { icon: Facebook, label: "Facebook", href: socialHref(extra.facebook_url, "facebook"), external: true },
  ].filter((l) => l.href);
  if (links.length === 0) return null;

  return (
    <div className="flex flex-col items-start gap-1 coarse:gap-0 min-w-0">
      {links.map(({ icon: Icon, label, href, external }) => (
        <a
          key={href}
          href={href!}
          target={external ? "_blank" : undefined}
          rel={external ? "noopener noreferrer" : undefined}
          title={label ?? undefined}
          className={`inline-flex max-w-full items-center gap-2 coarse:min-h-11 type-body text-brand-primary hover:text-brand-accent-text transition-colors rounded-md ${C.focusRing}`}
        >
          <Icon size={14} aria-hidden className="shrink-0 text-brand-muted" />
          <span className="truncate tabular-nums">{label}</span>
        </a>
      ))}
    </div>
  );
}
