"use client";

import { useState } from "react";
import { useContacts } from "@/lib/hooks/use-contacts";
import { useProjectPeople, useUpdateProject } from "@/lib/hooks/use-projects";
import { C } from "@/lib/design-system";
import type { ProjectOut, ProjectPerson } from "@/lib/types";
import { EditableListCard } from "./EditableListCard";
import { Field, FIELD } from "./form";

const MAX_SUGGESTIONS = 5;

/** Ответственные: контакты клиента — из лида, наши люди — свой список. */
export function PeopleCard({ project }: { project: ProjectOut }) {
  const update = useUpdateProject(project.id);
  return (
    <EditableListCard
      title="Ответственные"
      what="ответственного"
      addLabel="Ещё человек"
      empty="Кто ещё участвует — инженер, логист — пока не указано"
      items={project.people}
      canEdit={project.can_edit}
      blank={{ name: "", role: "", phone: "" }}
      renderItem={(person) => <Person name={person.name} role={person.role} phone={person.phone} />}
      renderFields={({ draft, update: set, number, autoFocus }) => (
        <PersonFields draft={draft} update={set} number={number} autoFocus={autoFocus} />
      )}
      onSave={(people) => update.mutateAsync({ people })}
    >
      <Clients leadId={project.lead_id} />
      <h4 className="type-label mb-2 text-brand-muted">С нашей стороны</h4>
      {project.manager_name && (
        <div className="type-body mb-3 text-brand-primary">
          <Person name={project.manager_name} role="Менеджер" />
        </div>
      )}
    </EditableListCard>
  );
}

function Person({
  name,
  role,
  phone,
  email,
}: {
  name: string | null;
  role?: string | null;
  phone?: string | null;
  email?: string | null;
}) {
  const link = `rounded-md underline underline-offset-4 coarse:inline-flex coarse:min-h-11 coarse:items-center ${C.focusRing}`;
  return (
    <span className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
      <span className="font-medium">{name}</span>
      {role && <span className="text-brand-muted">{role}</span>}
      {phone && (
        <a href={`tel:${phone}`} className={link}>
          {phone}
        </a>
      )}
      {email && (
        <a href={`mailto:${email}`} className={link}>
          {email}
        </a>
      )}
    </span>
  );
}

function Clients({ leadId }: { leadId: string }) {
  const { data: contacts, isError } = useContacts(leadId);
  return (
    <div className="mb-4">
      <h4 className="type-label mb-2 text-brand-muted">Со стороны клиента</h4>
      {contacts?.length ? (
        <ul className="type-body flex flex-col gap-3 text-brand-primary [overflow-wrap:anywhere]">
          {contacts.map((c) => (
            <li key={c.id}>
              <Person name={c.name || "Без имени"} role={c.title} phone={c.phone} email={c.email} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="type-body text-brand-muted">
          {isError
            ? "Не удалось загрузить контакты лида"
            : contacts
              ? "Контактов нет — добавьте их в карточке лида"
              : "Загружаем контакты…"}
        </p>
      )}
    </div>
  );
}

/** Подсказки — строками под полем, а не datalist: у тёзок разные роли. */
function PersonFields({
  draft,
  update,
  number,
  autoFocus,
}: {
  draft: ProjectPerson;
  update: (patch: Partial<ProjectPerson>) => void;
  number: number;
  autoFocus: boolean;
}) {
  const { data: people = [] } = useProjectPeople();
  const [typing, setTyping] = useState(false);
  const typed = (draft.name ?? "").trim().toLowerCase();
  const matches =
    typing && typed
      ? people.filter((p) => p.name?.toLowerCase().includes(typed)).slice(0, MAX_SUGGESTIONS)
      : [];

  return (
    <div className="grid gap-3 sm:grid-cols-3">
      <Field label="Имя">
        <input
          aria-label={`Имя, строка ${number}`}
          autoFocus={autoFocus}
          autoComplete="off"
          maxLength={200}
          value={draft.name ?? ""}
          onChange={(e) => {
            setTyping(true);
            update({ name: e.target.value });
          }}
          className={FIELD}
        />
      </Field>
      {matches.length > 0 && (
        <ul
          aria-label="Уже были в проектах"
          className="rounded-md bg-brand-bg p-1 sm:order-last sm:col-span-3"
        >
          {matches.map((p, i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => {
                  update({ name: p.name, role: p.role ?? "", phone: p.phone ?? "" });
                  setTyping(false);
                }}
                className={`type-body w-full rounded-md px-3 py-2 text-left text-brand-primary transition-colors hover:bg-brand-panel coarse:min-h-11 [overflow-wrap:anywhere] ${C.focusRing}`}
              >
                {[p.name, p.role, p.phone].filter(Boolean).join(" · ")}
              </button>
            </li>
          ))}
        </ul>
      )}
      <Field label="Роль" optional>
        <input
          maxLength={200}
          value={draft.role ?? ""}
          onChange={(e) => update({ role: e.target.value })}
          className={FIELD}
        />
      </Field>
      <Field label="Телефон" optional>
        <input
          type="tel"
          maxLength={200}
          value={draft.phone ?? ""}
          onChange={(e) => update({ phone: e.target.value })}
          className={FIELD}
        />
      </Field>
    </div>
  );
}
