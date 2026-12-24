"use client";
import { useMemo, useState } from "react";
import { Check, MoreHorizontal, Pencil, Plus, Star } from "lucide-react";
import { useContacts, useVerifyContact } from "@/lib/hooks/use-contacts";
import { useSetPrimaryContact } from "@/lib/hooks/use-lead";
import type { ContactOut, LeadOut } from "@/lib/types";
import { C } from "@/lib/design-system";
import { plural } from "@/lib/today-summary";
import { ContactEditModal } from "./ContactEditModal";
import { ContactAvatar, ContactLinks, contactSubtitle, needsCheck } from "./contact-view";
import { Badge } from "@/components/ui/Badge";
import { LoadError } from "@/components/ui/LoadError";
import { Button } from "@/components/ui/Button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/DropdownMenu";

interface Props {
  lead: LeadOut;
  /** Участник лида: контакты видны, менять их может только ответственный. */
  readOnly?: boolean;
}

export function ContactsTab({ lead, readOnly = false }: Props) {
  const { data: contacts = [], isLoading, isLoadingError, refetch } = useContacts(lead.id);
  const setPrimary = useSetPrimaryContact(lead.id);
  const verify = useVerifyContact(lead.id);
  const [editingContact, setEditingContact] = useState<ContactOut | null>(null);
  const [addingNew, setAddingNew] = useState(false);

  const toCheck = useMemo(() => contacts.filter(needsCheck).length, [contacts]);
  // Основной — первым, остальные в порядке сервера.
  const ordered = useMemo(() => {
    const isPrimary = (c: ContactOut) => c.id === lead.primary_contact_id;
    return [...contacts.filter(isPrimary), ...contacts.filter((c) => !isPrimary(c))];
  }, [contacts, lead.primary_contact_id]);

  if (isLoading) {
    return (
      <div className={`py-8 text-center type-caption ${C.color.muted}`}>
        Загрузка контактов…
      </div>
    );
  }
  if (isLoadingError) {
    return <LoadError text="Не удалось загрузить контакты." onRetry={refetch} />;
  }

  return (
    <div className="space-y-3">
      {(contacts.length > 0 || !readOnly) && (
        <div className="flex items-center justify-between gap-3">
          <p className="type-caption text-brand-muted">
            {contacts.length > 0 && `${contacts.length} ${plural(contacts.length, "контакт", "контакта", "контактов")}`}
            {toCheck > 0 && ` · ${toCheck} нужно проверить`}
          </p>
          {!readOnly && (
            <Button
              variant="ghost"
              size="sm"
              className="shrink-0 bg-white text-brand-primary coarse:h-11"
              onClick={() => setAddingNew(true)}
            >
              <Plus size={14} aria-hidden />
              Добавить
            </Button>
          )}
        </div>
      )}

      {setPrimary.isError && (
        <p role="alert" className="type-caption text-rose">
          Не удалось изменить основного ЛПР. Попробуйте ещё раз.
        </p>
      )}
      {verify.isError && (
        <p role="alert" className="type-caption text-rose">
          Не удалось отметить контакт проверенным. Попробуйте ещё раз.
        </p>
      )}

      {contacts.length === 0 ? (
        <p className="type-hint text-brand-muted py-6 text-center">
          {readOnly
            ? "Контактов пока нет."
            : "Контактов пока нет. Добавьте первый — он попадёт в список ЛПР."}
        </p>
      ) : (
        <ul className="rounded-lg border border-brand-border bg-white divide-y divide-brand-panel">
          {ordered.map((c) => {
            const isPrimary = lead.primary_contact_id === c.id;
            return (
              <ContactRow
                key={c.id}
                contact={c}
                isPrimary={isPrimary}
                readOnly={readOnly}
                onEdit={() => setEditingContact(c)}
                onTogglePrimary={() => setPrimary.mutate(isPrimary ? null : c.id)}
                onVerify={() => verify.mutate(c.id)}
              />
            );
          })}
        </ul>
      )}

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
  onVerify,
}: {
  contact: ContactOut;
  isPrimary: boolean;
  readOnly: boolean;
  onEdit: () => void;
  onTogglePrimary: () => void;
  onVerify: () => void;
}) {
  const name = contact.name?.trim() || "Неизвестный контакт";
  const check = needsCheck(contact);
  const links = ContactLinks({ contact });

  return (
    <li className="flex items-start gap-3 px-4 py-3 sm:items-center">
      <ContactAvatar name={contact.name} />

      <div className="flex-1 min-w-0 flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            {readOnly ? (
              <span className="type-body font-semibold text-brand-primary break-words min-w-0">
                {name}
              </span>
            ) : (
              <button
                type="button"
                onClick={onEdit}
                title="Изменить контакт"
                className={`type-body font-semibold text-brand-primary text-left break-words min-w-0 hover:text-brand-accent-text transition-colors rounded-md ${C.focusRing}`}
              >
                {name}
              </button>
            )}
            {isPrimary && (
              <span className="inline-flex items-center gap-1 type-label text-brand-accent-text">
                <Star size={12} fill="currentColor" aria-hidden />
                Основной
              </span>
            )}
            {contact.verified_status === "invalid" && <Badge variant="rose">Неверный</Badge>}
            {check && <Badge variant="warning">Проверить</Badge>}
          </div>
          <p className="type-caption text-brand-muted break-words">
            {contactSubtitle(contact) ?? "Должность не указана"}
          </p>
          {check && contact.notes && (
            <p className="type-caption text-brand-muted line-clamp-2 break-words" title={contact.notes}>
              Источник: {contact.notes}
            </p>
          )}
        </div>

        <div className="min-w-0 sm:w-56 sm:shrink-0">
          {links ??
            (readOnly ? (
              <p className="type-caption text-brand-muted">Телефона и почты нет</p>
            ) : (
              <button
                type="button"
                onClick={onEdit}
                className={`coarse:min-h-11 type-label text-brand-accent-text text-left hover:underline rounded-md ${C.focusRing}`}
              >
                Добавить телефон или почту
              </button>
            ))}
        </div>
      </div>

      {!readOnly && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label={`Действия: ${name}`}
              className={`shrink-0 h-8 w-8 coarse:h-11 coarse:w-11 inline-flex items-center justify-center rounded-full text-brand-muted hover:text-brand-primary hover:bg-brand-bg transition-colors ${C.focusRing}`}
            >
              <MoreHorizontal size={16} aria-hidden />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onSelect={onEdit}>
              <Pencil size={14} aria-hidden />
              Изменить
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={onTogglePrimary}>
              <Star size={14} aria-hidden />
              {isPrimary ? "Снять отметку «Основной»" : "Сделать основным"}
            </DropdownMenuItem>
            {check && (
              <DropdownMenuItem onSelect={onVerify}>
                <Check size={14} aria-hidden />
                Отметить проверенным
              </DropdownMenuItem>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </li>
  );
}
