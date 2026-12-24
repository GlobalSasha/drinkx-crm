"use client";
import { useState } from "react";
import { Plus, Users } from "lucide-react";
import { useContacts } from "@/lib/hooks/use-contacts";
import type { LeadOut } from "@/lib/types";
import { C } from "@/lib/design-system";
import { LoadError } from "@/components/ui/LoadError";
import { ContactEditModal } from "./ContactEditModal";
import { ContactAvatar, ContactLinks, contactSubtitle } from "./contact-view";

// Always-visible primary-contact summary for the lead card's left column.
// Shows the lead's primary ЛПР (or the first contact); the full list lives in
// the «Контакты» tab, reachable via onOpenContacts. «Добавить контакт» opens
// the same modal as the tab, so a second contact can be added right here.

export function PrimaryContactCard({
  lead,
  onOpenContacts,
  readOnly = false,
}: {
  lead: LeadOut;
  onOpenContacts?: () => void;
  /** Участник лида: контакты видны, добавлять может только ответственный. */
  readOnly?: boolean;
}) {
  const { data: contacts = [], isLoading, isLoadingError, refetch } = useContacts(lead.id);
  const [adding, setAdding] = useState(false);
  if (isLoading) return null;
  if (isLoadingError) {
    return (
      <div className="rounded-card border border-brand-border bg-white p-4">
        <p className="type-caption text-brand-muted">Основной контакт</p>
        <LoadError text="Не удалось загрузить контакты." onRetry={refetch} />
      </div>
    );
  }

  const addButton = readOnly ? null : (
    <button
      type="button"
      onClick={() => setAdding(true)}
      className={`inline-flex items-center gap-1.5 type-button ${C.color.accent} hover:underline`}
    >
      <Plus size={12} />
      Добавить контакт
    </button>
  );
  const addModal = adding ? (
    <ContactEditModal leadId={lead.id} contact={null} onClose={() => setAdding(false)} />
  ) : null;

  const primary =
    contacts.find((c) => c.id === lead.primary_contact_id) ?? contacts[0] ?? null;

  if (!primary) {
    return (
      <div className="rounded-card border border-brand-border bg-white p-4">
        <p className="type-caption text-brand-muted mb-2">Основной контакт</p>
        <p className="type-caption text-brand-muted">Контакт не указан.</p>
        {addButton && <div className="mt-2">{addButton}</div>}
        {addModal}
      </div>
    );
  }

  const subtitle = contactSubtitle(primary);

  return (
    <div className="rounded-card border border-brand-border bg-white p-4">
      <p className="type-caption text-brand-muted mb-2.5">Основной контакт</p>
      <div className="flex items-start gap-3">
        <ContactAvatar name={primary.name} />
        <div className="min-w-0 flex-1 space-y-2">
          <div>
            <p className="type-body font-semibold text-brand-primary break-words">
              {primary.name?.trim() || "Без имени"}
            </p>
            {subtitle && <p className="type-caption text-brand-muted break-words">{subtitle}</p>}
          </div>
          <ContactLinks contact={primary} />
        </div>
      </div>
      {((contacts.length > 1 && onOpenContacts) || addButton) && (
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2">
          {contacts.length > 1 && onOpenContacts && (
            <button
              type="button"
              onClick={onOpenContacts}
              className={`inline-flex items-center gap-1.5 type-button ${C.color.muted} hover:${C.color.accent} transition-colors`}
            >
              <Users size={12} />
              Все контакты ({contacts.length}) →
            </button>
          )}
          {addButton}
        </div>
      )}
      {addModal}
    </div>
  );
}
