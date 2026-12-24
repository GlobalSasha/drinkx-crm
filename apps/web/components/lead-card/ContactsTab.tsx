"use client";
import { useMemo, useState } from "react";
import {
  Plus,
  Pencil,
  Phone,
  Mail,
  Linkedin,
  Send as TgSend,
  Instagram,
  Facebook,
  AlertTriangle,
  Star,
} from "lucide-react";
import { useContacts } from "@/lib/hooks/use-contacts";
import { useSetPrimaryContact } from "@/lib/hooks/use-lead";
import type { ContactOut, LeadOut } from "@/lib/types";
import { C } from "@/lib/design-system";
import { socialHref } from "@/lib/safe-url";
import { ContactEditModal } from "./ContactEditModal";
import { Badge } from "@/components/ui/Badge";

interface Props {
  lead: LeadOut;
  /** Участник лида: контакты видны, менять их может только ответственный. */
  readOnly?: boolean;
}

const AVATAR_COLORS = [
  "bg-brand-accent text-white",
  "bg-success text-white",
  "bg-warning text-white",
  "bg-rose text-white",
  "bg-brand-accent text-white",
  "bg-brand-primary text-white",
];

function initialsOf(name: string): string {
  const parts = (name || "").trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

const ROLE_LABELS: Record<string, string> = {
  economic_buyer: "ключевой",
  champion: "чемпион",
  technical_buyer: "технический",
  operational_buyer: "операционный",
};

function colorFor(seed: string): string {
  let hash = 0;
  for (let i = 0; i < seed.length; i += 1) hash = (hash * 31 + seed.charCodeAt(i)) | 0;
  const idx = Math.abs(hash) % AVATAR_COLORS.length;
  return AVATAR_COLORS[idx];
}

export function ContactsTab({ lead, readOnly = false }: Props) {
  const { data: contacts = [], isLoading } = useContacts(lead.id);
  const setPrimary = useSetPrimaryContact(lead.id);
  const [editingContact, setEditingContact] = useState<ContactOut | null>(null);
  const [addingNew, setAddingNew] = useState(false);

  const unverifiedCount = useMemo(
    () => contacts.filter((c) => c.verified_status === "to_verify").length,
    [contacts],
  );

  if (isLoading) {
    return (
      <div className={`py-8 text-center type-caption ${C.color.muted}`}>
        Загрузка контактов…
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {unverifiedCount > 0 && (
        <div className="flex items-center gap-2 bg-warning/5 border border-warning/20 rounded-xl px-3.5 py-2.5">
          <AlertTriangle size={14} className="text-warning shrink-0" />
          <p className="type-caption text-warning">
            AI · нужна проверка ({unverifiedCount})
          </p>
        </div>
      )}

      {setPrimary.isError && (
        <p role="alert" className="type-caption text-rose">
          Не удалось изменить основного ЛПР. Попробуйте ещё раз.
        </p>
      )}

      {contacts.length === 0 ? (
        <p className="type-hint text-brand-muted py-6 text-center">
          {readOnly
            ? "Контактов пока нет."
            : "Контактов пока нет. Добавьте первый — он попадёт в список ЛПР."}
        </p>
      ) : (
        <ul className="space-y-2.5">
          {contacts.map((c) => (
            <ContactRow
              key={c.id}
              contact={c}
              isPrimary={lead.primary_contact_id === c.id}
              readOnly={readOnly}
              onEdit={() => setEditingContact(c)}
              onTogglePrimary={() => {
                const next = lead.primary_contact_id === c.id ? null : c.id;
                setPrimary.mutate(next);
              }}
            />
          ))}
        </ul>
      )}

      {!readOnly && <button
        type="button"
        onClick={() => setAddingNew(true)}
        className={`inline-flex items-center gap-1.5 px-4 py-1.5 type-body font-semibold ${C.button.ghost} mt-2`}
      >
        <Plus size={13} />
        Добавить контакт
      </button>}

      {(editingContact || addingNew) && (
        <ContactEditModal
          leadId={lead.id}
          contact={editingContact}
          onClose={() => {
            setEditingContact(null);
            setAddingNew(false);
          }}
        />
      )}
    </div>
  );
}

function ContactRow({
  contact,
  isPrimary,
  readOnly,
  onEdit,
  onTogglePrimary,
}: {
  contact: ContactOut;
  isPrimary: boolean;
  readOnly: boolean;
  onEdit: () => void;
  onTogglePrimary: () => void;
}) {
  const hasName = !!(contact.name && contact.name.trim());
  const displayName = hasName ? contact.name : "Неизвестный контакт";
  const initials = hasName ? initialsOf(contact.name) : "?";
  const avatarClass = hasName
    ? colorFor(contact.name)
    : "bg-brand-panel text-brand-muted";
  const isUnverified = contact.verified_status === "to_verify";
  const roleLabel = contact.role_type ? ROLE_LABELS[contact.role_type] : null;

  return (
    <li
      className={`rounded-card border bg-white p-3.5 transition-colors ${
        readOnly ? "" : "cursor-pointer"
      } ${
        isPrimary
          ? "border-brand-accent ring-1 ring-brand-accent/30"
          : readOnly
            ? "border-brand-border"
            : "border-brand-border hover:border-brand-accent"
      }`}
      onClick={readOnly ? undefined : onEdit}
      role={readOnly ? undefined : "button"}
    >
      <div className="flex items-start gap-3">
        <span
          className={`shrink-0 w-10 h-10 rounded-full flex items-center justify-center font-semibold text-sm ${avatarClass}`}
        >
          {initials}
        </span>

        <div className="flex-1 min-w-0">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2 flex-wrap">
              {!readOnly && <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onTogglePrimary();
                }}
                aria-label={isPrimary ? "Снять с основного ЛПР" : "Назначить основным ЛПР"}
                aria-pressed={isPrimary}
                title={isPrimary ? "Основной ЛПР" : "Сделать основным ЛПР"}
                className={`shrink-0 -ml-1 p-1 rounded-full transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1 ${
                  isPrimary
                    ? "text-brand-accent"
                    : "text-brand-muted hover:text-brand-accent"
                }`}
              >
                <Star
                  size={14}
                  fill={isPrimary ? "currentColor" : "none"}
                />
              </button>}
              <p className={`type-label ${C.color.text}`}>
                {displayName}
              </p>
              {isPrimary && (
                <span className="type-label px-2 py-0.5 rounded-full bg-brand-accent text-white">
                  Основной ЛПР
                </span>
              )}
              {roleLabel && (
                <span className="type-label px-2 py-0.5 rounded-full bg-brand-accent/10 text-brand-accent">
                  {roleLabel}
                </span>
              )}
              {!hasName ? (
                <Badge variant="warning">уточнить</Badge>
              ) : (
                <VerifyBadge status={contact.verified_status} confidence={contact.confidence} />
              )}
            </div>
            {!readOnly && <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onEdit();
              }}
              className={`inline-flex items-center gap-1 px-2.5 py-1 type-label ${C.color.muted} hover:${C.color.text} bg-brand-panel rounded-full transition-colors shrink-0`}
            >
              <Pencil size={11} />
              Изменить
            </button>}
          </div>

          {contact.title && (
            <p className={`type-caption ${C.color.muted} mt-0.5`}>{contact.title}</p>
          )}

          <div className="flex flex-wrap gap-x-3 gap-y-1.5 mt-2.5">
            {contact.phone && (
              <LinkBtn href={`tel:${contact.phone}`} icon={<Phone size={11} />} label={contact.phone} />
            )}
            {contact.email && (
              <LinkBtn href={`mailto:${contact.email}`} icon={<Mail size={11} />} label={contact.email} />
            )}
            {socialHref(contact.linkedin_url, "linkedin") && (
              <LinkBtn
                href={socialHref(contact.linkedin_url, "linkedin")!}
                external
                icon={<Linkedin size={11} />}
                label="LinkedIn"
              />
            )}
            {socialHref(contact.telegram_url, "telegram") && (
              <LinkBtn
                href={socialHref(contact.telegram_url, "telegram")!}
                external
                icon={<TgSend size={11} />}
                label="Telegram"
              />
            )}
            {/* Instagram/Facebook are UI-only fields in the edit modal —
                no backend column yet, so this branch will be silent until
                the schema catches up. Kept here so future links render
                without another touch. */}
            {socialHref((contact as ContactOut & { instagram_url?: string | null }).instagram_url, "instagram") && (
              <LinkBtn
                href={socialHref((contact as ContactOut & { instagram_url?: string | null }).instagram_url, "instagram")!}
                external
                icon={<Instagram size={11} />}
                label="Instagram"
              />
            )}
            {socialHref((contact as ContactOut & { facebook_url?: string | null }).facebook_url, "facebook") && (
              <LinkBtn
                href={socialHref((contact as ContactOut & { facebook_url?: string | null }).facebook_url, "facebook")!}
                external
                icon={<Facebook size={11} />}
                label="Facebook"
              />
            )}
          </div>

          {isUnverified && contact.notes && (
            <p className="type-hint text-brand-muted mt-2">
              Источник: {contact.notes.length > 80 ? `${contact.notes.slice(0, 80)}…` : contact.notes}
            </p>
          )}
        </div>
      </div>
    </li>
  );
}

function VerifyBadge({
  status,
}: {
  status: string;
  confidence: string;
}) {
  if (status === "verified") return null;
  if (status === "invalid") {
    return (
      <Badge variant="rose">invalid</Badge>
    );
  }
  return <Badge variant="warning">уточнить</Badge>;
}

function LinkBtn({
  href,
  icon,
  label,
  external,
}: {
  href: string;
  icon: React.ReactNode;
  label: string;
  external?: boolean;
}) {
  return (
    <a
      href={href}
      target={external ? "_blank" : undefined}
      rel={external ? "noopener noreferrer" : undefined}
      onClick={(e) => e.stopPropagation()}
      className={`inline-flex items-center gap-1 type-caption ${C.color.muted} hover:${C.color.accent} transition-colors`}
    >
      {icon}
      {label}
    </a>
  );
}
