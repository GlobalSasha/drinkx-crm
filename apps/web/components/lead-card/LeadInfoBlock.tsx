"use client";

import { useState } from "react";
import { ChevronDown, ChevronUp, Loader2, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { DEAL_BRANDS, type CommercialModel, type DealBrand, type DealItem, type LeadOut, type Stage } from "@/lib/types";
import { useUpdateDealFields } from "@/lib/hooks/use-lead-v2";
import { useUpdateLead } from "@/lib/hooks/use-lead";
import { useProducts } from "@/lib/hooks/use-products";
import { useMe } from "@/lib/hooks/use-me";
import { usePipelines } from "@/lib/hooks/use-pipelines";
import { useUsers } from "@/lib/hooks/use-users";
import { activeUsers } from "@/lib/active-users";
import {
  useAddParticipant,
  useLeadParticipants,
  useRemoveParticipant,
} from "@/lib/hooks/use-lead-participants";
import { canManageLead } from "@/lib/lead-roles";
import { parseAmount } from "@/lib/parse-amount";
import { apiErrorDetail } from "@/lib/api-error";
import { UserSelect } from "@/components/ui/UserSelect";
import { Modal } from "@/components/ui/Modal";
import { Button } from "@/components/ui/Button";
import {
  COMMERCIAL_MODEL_LABELS,
  SEGMENT_OPTIONS,
  dealTypeLabel,
  DEAL_TYPE_LABELS,
} from "@/lib/i18n";
import { C } from "@/lib/design-system";
import { Badge, type BadgeProps } from "@/components/ui/Badge";
import { Card } from "@/components/ui/Card";
import { plural } from "@/lib/drive-files";
import { PipelineMoveModal } from "@/components/lead-card/PipelineMoveModal";
import { EnrichmentControl } from "./EnrichmentControl";
import { INFO_INPUT, INFO_ROW, INFO_ROW_EDITABLE, InfoRow, InputError, InfoValueButton, InlineError, useInlineEdit } from "./InfoRow";
import { equipmentNames } from "./DealItemsEditor";
import { brandOfItems, DealItemsRow, dealItemsOf, itemsHaveAmounts } from "./DealItemsRow";

interface Props {
  lead: LeadOut;
  /** Участник лида: поля не правятся, правит ответственный. */
  readOnly?: boolean;
  /** Лид перенесён в другую воронку, на этот этап. */
  onPipelineMoved?: (stage: Stage) => void;
}

const PRIORITY_OPTIONS = ["A", "B", "C", "D"] as const;

const PRIORITY_VARIANT: Record<string, BadgeProps["variant"]> = {
  A: "success",
  B: "success2",
  C: "warning",
  D: "neutral",
};

function asList(v: unknown): string[] {
  if (!v) return [];
  if (Array.isArray(v))
    return v.filter((x) => typeof x === "string" && x.trim()).map((x) => String(x));
  if (typeof v === "string" && v.trim()) return [v];
  return [];
}

function asText(v: unknown): string {
  if (!v) return "";
  if (Array.isArray(v))
    return v.filter((x) => typeof x === "string" && x.trim()).join(", ");
  if (typeof v === "string") return v;
  return "";
}

function formatRub(value: number | string | null | undefined): string | null {
  if (value == null || value === "") return null;
  const n = Number(value);
  if (!Number.isFinite(n)) return null;
  return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 }).format(n) + " ₽";
}

/**
 * Пустые поля раздела: одно показываем как есть, два и больше прячем под
 * «Ещё N полей». В типичном лиде заполнено 3 поля из 15 — без этого блок
 * состоит из «не указано».
 */
function useEmptyFields(values: unknown[]) {
  const [open, setOpen] = useState(false);
  const empty = values.filter((v) => !v).length;
  const collapsible = empty > 1;
  const Icon = open ? ChevronUp : ChevronDown;
  return {
    collapsed: collapsible && !open,
    toggle: collapsible && (
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={`-ml-1 mt-1 inline-flex items-center gap-1 rounded-md type-caption font-semibold text-brand-muted hover:text-brand-primary transition-colors coarse:min-h-11 ${C.focusRing}`}
      >
        <Icon size={14} aria-hidden />
        {open ? "Свернуть пустые" : `Ещё ${plural(empty, "поле", "поля", "полей")}`}
      </button>
    ),
  };
}

export function LeadInfoBlock({ lead, readOnly = false, onPipelineMoved }: Props) {
  const updateLead = useUpdateLead(lead.id);
  const updateDeal = useUpdateDealFields(lead.id);
  const { data: me } = useMe();
  const usersQuery = useUsers();
  const isPending = updateLead.isPending || updateDeal.isPending;

  const ai = (lead.ai_data ?? {}) as Record<string, unknown>;
  const description = asText(ai.company_profile) || asText(ai.company_overview);
  const networkScale = asText(ai.network_scale ?? ai.scale_signals);
  const formats = asList(ai.formats);
  const formatsText = formats.length > 0 ? formats.join(" · ") : asText(ai.formats);
  const subtitle = [formatsText, networkScale].filter(Boolean).join(" · ");

  const assignedUser = usersQuery.data?.items.find(
    (u) => u.id === lead.assigned_to,
  );
  const assignedLabel = assignedUser
    ? assignedUser.name || assignedUser.email
    : lead.assigned_to
      ? me?.id === lead.assigned_to
        ? "Вы"
        : lead.assigned_to.slice(0, 8)
      : "Не назначен";

  const onLeadField =
    (key: string) => async (v: string | null) => {
      await updateLead.mutateAsync({ [key]: v ?? null } as Parameters<typeof updateLead.mutateAsync>[0]);
    };

  const onDealAmount = async (v: string | null) => {
    if (v == null || v.trim() === "") {
      return updateDeal.mutateAsync({ deal_amount: null });
    }
    // Не число — не сохраняем вовсе. Раньше сюда попадала отформатированная
    // строка «2 400 000 ₽», Number() давал NaN, а JSON превращал его в null:
    // сумма сделки стиралась от одного щелчка по полю (BUG-12).
    const num = parseAmount(v);
    if (num === null) throw new InputError("Введите сумму числом, например 2 400 000.");
    return updateDeal.mutateAsync({ deal_amount: num });
  };

  const onCommercialModel = async (v: string | null) =>
    updateDeal.mutateAsync({
      commercial_model: (v || null) as CommercialModel | null,
    });

  // Бренд следует за оборудованием: только AeroMilk — AeroMilk, только
  // станции — DrinkX. Если в сделке и то и другое, сохранённый бренд не
  // трогаем, а в строке «Бренд» пишем оба.
  const onDealItems = async (items: DealItem[]) => {
    const brand = brandOfItems(items);
    const deal_brand = brand && brand !== "both" && brand !== lead.deal_brand ? brand : undefined;
    return updateDeal.mutateAsync(
      deal_brand ? { deal_items: items, deal_brand } : { deal_items: items },
    );
  };

  const currentItems = dealItemsOf(lead);
  // Суммы есть у позиций — сумма сделки их сложение, руками не правится.
  const amountFromItems = itemsHaveAmounts(currentItems);
  const itemsBrand = brandOfItems(currentItems);

  const productsQuery = useProducts();
  const equipmentSuggestions = equipmentNames(productsQuery.data);

  const onCloseMonth = async (v: string | null) =>
    updateDeal.mutateAsync({ expected_close_month: v || null });

  const monthOptions = closeMonthOptions(lead.expected_close_month);

  const onDealBrand = async (v: string | null) =>
    updateDeal.mutateAsync({ deal_brand: (v || null) as DealBrand | null });

  const onDescription = async (v: string | null) =>
    updateLead.mutateAsync({ company_profile: v ?? "" });

  const pipelinesQuery = usePipelines();
  const pipelines = pipelinesQuery.data ?? [];
  const currentPipeline = pipelines.find((p) => p.id === lead.pipeline_id);

  const [pipelineMoveOpen, setPipelineMoveOpen] = useState(false);

  const dealTypeOptions = Object.keys(DEAL_TYPE_LABELS);
  const segmentOptions = [...SEGMENT_OPTIONS];

  const brandLabel = itemsBrand === "both" ? "AeroMilk и DrinkX" : lead.deal_brand ?? null;
  const location = [lead.city, lead.country].filter(Boolean).join(", ");
  const deal = useEmptyFields([lead.commercial_model, lead.deal_type, brandLabel]);
  const company = useEmptyFields([
    description || subtitle,
    lead.segment,
    location,
    lead.website,
    lead.address,
    lead.inn,
    lead.email,
    lead.phone,
  ]);

  const onLocation = (patch: { city?: string | null; country?: string | null }) =>
    updateLead.mutateAsync(patch);

  return (
    <Card role="region" aria-label="Информация">
      <div className="-mx-5 -mt-5 mb-4 flex items-start justify-between gap-3 border-b border-brand-border p-5 sm:-mx-6 sm:-mt-6 sm:p-6">
        <AmountField
          label={lead.commercial_model === "rental" ? "Аренда в месяц" : "Сумма сделки"}
          value={formatRub(lead.deal_amount)}
          suffix={lead.commercial_model === "rental" ? "/мес" : ""}
          rawValue={dealAmountRaw(lead.deal_amount)}
          onSave={onDealAmount}
          readOnly={readOnly || amountFromItems}
          note={amountFromItems ? "Складывается из позиций оборудования" : undefined}
          pending={isPending}
        />
        <PriorityField value={lead.priority ?? null} onSave={onLeadField("priority")} readOnly={readOnly} />
      </div>

      <section aria-label="Сделка">
        <h3 className="type-label mb-1 text-brand-primary">Сделка</h3>
        <InfoRow
          label="Воронка"
          value={currentPipeline?.name ?? null}
          readOnly={readOnly}
          onOpen={() => setPipelineMoveOpen(true)}
        />
        <InfoRow
          label="Модель"
          value={lead.commercial_model ? COMMERCIAL_MODEL_LABELS[lead.commercial_model] : null}
          collapsed={deal.collapsed}
          readOnly={readOnly}
          onSave={onCommercialModel}
          rawValue={lead.commercial_model}
          inputType="select"
          options={Object.keys(COMMERCIAL_MODEL_LABELS)}
          optionLabel={(v) => COMMERCIAL_MODEL_LABELS[v as CommercialModel] ?? v}
        />
        <DealItemsRow
          lead={lead}
          readOnly={readOnly}
          suggestions={equipmentSuggestions}
          onSave={onDealItems}
        />
        <InfoRow
          label="Направление"
          value={lead.deal_type ? dealTypeLabel(lead.deal_type) : null}
          collapsed={deal.collapsed}
          readOnly={readOnly}
          onSave={onLeadField("deal_type")}
          rawValue={lead.deal_type}
          inputType="select"
          options={dealTypeOptions}
          optionLabel={(v) => DEAL_TYPE_LABELS[v] ?? v}
        />
        <InfoRow
          label="Ожидаемый месяц"
          value={lead.expected_close_month ? closeMonthLabel(lead.expected_close_month) : null}
          hint="Когда клиент может подписать или купить"
          readOnly={readOnly}
          onSave={onCloseMonth}
          rawValue={lead.expected_close_month}
          inputType="select"
          options={monthOptions}
          optionLabel={closeMonthLabel}
        />
        <InfoRow
          label="Бренд"
          value={brandLabel}
          collapsed={deal.collapsed}
          readOnly={readOnly || itemsBrand === "both"}
          onSave={onDealBrand}
          inputType="select"
          options={[...DEAL_BRANDS]}
        />
        {deal.toggle}
      </section>

      <section aria-label="Компания" className="mt-4">
        {readOnly ? (
          <h3 className="type-label mb-1 text-brand-primary">Компания</h3>
        ) : (
          <EnrichmentControl leadId={lead.id} title="Компания" />
        )}
        <DescriptionField
          value={description}
          subtitle={subtitle}
          collapsed={company.collapsed}
          onSave={onDescription}
          readOnly={readOnly}
        />
        <InfoRow
          label="Сегмент"
          value={lead.segment ?? null}
          collapsed={company.collapsed}
          readOnly={readOnly}
          onSave={onLeadField("segment")}
          inputType="select"
          options={segmentOptions}
        />
        <LocationRow
          city={lead.city ?? ""}
          country={lead.country ?? ""}
          collapsed={company.collapsed}
          readOnly={readOnly}
          onSave={onLocation}
        />
        <InfoRow
          label="Сайт"
          value={lead.website ?? null}
          collapsed={company.collapsed}
          readOnly={readOnly}
          onSave={onLeadField("website")}
          inputProps={{ maxLength: 512, placeholder: "example.ru" }}
        />
        <InfoRow
          label="Адрес"
          value={lead.address ?? null}
          collapsed={company.collapsed}
          readOnly={readOnly}
          onSave={onLeadField("address")}
          inputProps={{ maxLength: 500, placeholder: "ул. Тверская, 1" }}
        />
        <InfoRow
          label="ИНН"
          value={lead.inn ?? null}
          collapsed={company.collapsed}
          readOnly={readOnly}
          onSave={onLeadField("inn")}
          inputProps={{ maxLength: 20, placeholder: "7707083893" }}
        />
        <InfoRow
          label="Email"
          value={lead.email ?? null}
          collapsed={company.collapsed}
          readOnly={readOnly}
          onSave={onLeadField("email")}
          inputType="email"
          inputProps={{ maxLength: 254, placeholder: "info@example.ru" }}
        />
        <InfoRow
          label="Телефон"
          value={lead.phone ?? null}
          collapsed={company.collapsed}
          readOnly={readOnly}
          onSave={onLeadField("phone")}
          inputType="tel"
          inputProps={{ maxLength: 30, placeholder: "+7 999 111-22-33" }}
        />
        {company.toggle}
      </section>

      <section aria-label="Команда" className="mt-4">
        <h3 className="type-label mb-1 text-brand-primary">Команда</h3>
        <InfoRow label="Ответственный" value={assignedLabel} readOnly />
        <ParticipantsRow lead={lead} />
      </section>

      {pipelineMoveOpen && (
        <PipelineMoveModal
          leadId={lead.id}
          currentPipelineId={lead.pipeline_id}
          onClose={() => setPipelineMoveOpen(false)}
          onSuccess={onPipelineMoved}
        />
      )}
    </Card>
  );
}

/** Сумма сделки — главное число блока, правится щелчком. */
function AmountField({
  label,
  value,
  suffix,
  rawValue,
  onSave,
  readOnly,
  note,
  pending,
}: {
  label: string;
  value: string | null;
  suffix: string;
  rawValue: string;
  onSave: (v: string | null) => Promise<unknown>;
  readOnly: boolean;
  note?: string;
  pending: boolean;
}) {
  const edit = useInlineEdit(rawValue, onSave);
  const text = value ? `${value}${suffix}` : readOnly ? "Не указана" : "Указать сумму";
  return (
    <div className="min-w-0 flex-1">
      <p className="flex items-center gap-2 type-caption text-brand-muted">
        {label}
        {pending && <Loader2 size={12} className="animate-spin" />}
      </p>
      {edit.editing ? (
        <input
          {...edit.field}
          // Не type="number": Safari и Firefox отдают из него пустую строку,
          // если набрать «2 400 000», и сумма стиралась.
          type="text"
          inputMode="decimal"
          placeholder="2 400 000"
          aria-label={label}
          className={`${INFO_INPUT} mt-1`}
        />
      ) : readOnly ? (
        <p className={`type-card-title tabular-nums ${value ? C.color.text : C.color.muted}`}>{text}</p>
      ) : (
        <button
          type="button"
          onClick={edit.start}
          title={value ? "Изменить сумму" : undefined}
          className={`block max-w-full rounded-md text-left type-card-title tabular-nums hover:underline coarse:min-h-11 ${
            value ? C.color.text : "text-brand-accent-text"
          } ${C.focusRing}`}
        >
          {text}
        </button>
      )}
      {note && <p className="type-hint text-brand-muted mt-1">{note}</p>}
      <InlineError>{edit.error}</InlineError>
    </div>
  );
}

function PriorityField({
  value,
  onSave,
  readOnly,
}: {
  value: string | null;
  onSave: (v: string | null) => Promise<unknown>;
  readOnly: boolean;
}) {
  const edit = useInlineEdit(value ?? "", onSave);
  if (readOnly && !value) return null;
  const badge = <Badge variant={(value && PRIORITY_VARIANT[value]) || "neutral"}>{value ? `Приоритет ${value}` : "+ Приоритет"}</Badge>;
  return (
    <div className="shrink-0">
      {edit.editing ? (
        <select {...edit.field} aria-label="Приоритет" className={INFO_INPUT}>
          <option value="">— очистить —</option>
          {PRIORITY_OPTIONS.map((p) => (
            <option key={p} value={p}>{p}</option>
          ))}
        </select>
      ) : readOnly ? (
        badge
      ) : (
        <button
          type="button"
          onClick={edit.start}
          aria-label={value ? `Приоритет ${value}: изменить` : "Указать приоритет"}
          title={value ? "Изменить приоритет" : "Указать приоритет"}
          className={`flex items-center rounded-full transition-opacity hover:opacity-80 coarse:min-h-11 ${C.focusRing}`}
        >
          {badge}
        </button>
      )}
      <InlineError>{edit.error}</InlineError>
    </div>
  );
}

/** «Москва, Россия» одной строкой; на правке — два поля, сохраняются вместе. */
function LocationRow({
  city,
  country,
  collapsed,
  readOnly,
  onSave,
}: {
  city: string;
  country: string;
  collapsed: boolean;
  readOnly: boolean;
  onSave: (patch: { city?: string | null; country?: string | null }) => Promise<unknown>;
}) {
  const [draft, setDraft] = useState<{ city: string; country: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const value = [city, country].filter(Boolean).join(", ");
  if (collapsed && !value && !draft) return null;

  async function commit() {
    if (!draft || busy) return;
    const patch: { city?: string | null; country?: string | null } = {};
    if (draft.city.trim() !== city.trim()) patch.city = draft.city.trim() || null;
    if (draft.country.trim() !== country.trim()) patch.country = draft.country.trim() || null;
    if (Object.keys(patch).length === 0) {
      setDraft(null);
      return;
    }
    setBusy(true);
    try {
      await onSave(patch);
      setDraft(null);
    } catch (e) {
      setError(apiErrorDetail(e, "Не удалось сохранить. Попробуйте ещё раз."));
    } finally {
      setBusy(false);
    }
  }

  function start() {
    setError(null);
    setDraft({ city, country });
  }

  const editable = !readOnly && !draft;
  const text = (
    <span className={`block break-words ${value ? `type-body ${C.color.text}` : `type-caption text-brand-muted`}`}>
      {value || (readOnly ? "Не указано" : "Указать")}
    </span>
  );
  return (
    <div onClick={editable ? start : undefined} className={`${INFO_ROW} ${editable ? INFO_ROW_EDITABLE : ""}`}>
      <span className={`type-caption text-brand-muted`}>Город</span>
      <div className="min-w-0">
        {draft ? (
          <div
            className="space-y-2"
            onBlur={(e) => {
              // Переход из города в страну — ещё не уход с поля.
              if (!e.currentTarget.contains(e.relatedTarget)) void commit();
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") setDraft(null);
              if (e.key === "Enter") void commit();
            }}
          >
            {([["city", "Город", "Москва", 120], ["country", "Страна", "Россия", 80]] as const).map(
              ([key, label, placeholder, maxLength]) => (
                <input
                  key={key}
                  autoFocus={key === "city"}
                  aria-label={label}
                  placeholder={placeholder}
                  maxLength={maxLength}
                  value={draft[key]}
                  readOnly={busy}
                  onChange={(e) => {
                    setDraft({ ...draft, [key]: e.target.value });
                    setError(null);
                  }}
                  className={INFO_INPUT}
                />
              ),
            )}
          </div>
        ) : readOnly ? (
          text
        ) : (
          <InfoValueButton label="Город" empty={!value}>{text}</InfoValueButton>
        )}
        <InlineError>{error}</InlineError>
      </div>
    </div>
  );
}

/** Справка о компании бывает длинной — в блоке первые три строки. */
const LONG_DESCRIPTION = 130;

function DescriptionField({
  value,
  subtitle,
  collapsed,
  onSave,
  readOnly,
}: {
  value: string;
  subtitle: string;
  collapsed: boolean;
  onSave: (v: string | null) => Promise<unknown>;
  readOnly: boolean;
}) {
  const edit = useInlineEdit(value, onSave);
  const [full, setFull] = useState(false);

  if (edit.editing) {
    return (
      <div className="py-1">
        <textarea
          {...edit.field}
          rows={6}
          aria-label="Описание"
          placeholder="Кто этот клиент, чем занимается, масштаб…"
          className="w-full type-body leading-relaxed bg-brand-bg border border-brand-accent/40 rounded-lg px-3 py-2 focus:outline-none focus:border-brand-accent resize-y"
        />
        <InlineError>{edit.error}</InlineError>
      </div>
    );
  }

  const hint = subtitle && <p className={`type-caption text-brand-muted mt-1`}>{subtitle}</p>;
  if (!value) {
    if (collapsed && !subtitle) return null;
    return (
      <div onClick={readOnly ? undefined : edit.start} className={`${INFO_ROW} ${readOnly ? "" : INFO_ROW_EDITABLE}`}>
        <span className={`type-caption text-brand-muted`}>Описание</span>
        <div className="min-w-0">
          {readOnly ? (
            <span className={`type-caption text-brand-muted`}>Не указано</span>
          ) : (
            <InfoValueButton label="Описание" empty>
              <span className={`type-caption text-brand-muted`}>Указать</span>
            </InfoValueButton>
          )}
          {hint}
        </div>
      </div>
    );
  }

  const long = value.length > LONG_DESCRIPTION;
  return (
    <div className="mb-1">
      <div
        onClick={readOnly ? undefined : edit.start}
        className={`-mx-2 rounded-md px-2 py-1 ${readOnly ? "" : INFO_ROW_EDITABLE}`}
      >
        {readOnly ? (
          <p className={`type-body break-words ${long && !full ? "line-clamp-3" : ""} ${C.color.text}`}>{value}</p>
        ) : (
          <InfoValueButton label="Описание">
            <span className={`type-body break-words ${long && !full ? "line-clamp-3" : "block"} ${C.color.text}`}>
              {value}
            </span>
          </InfoValueButton>
        )}
        {hint}
      </div>
      {long && (
        <button
          type="button"
          aria-expanded={full}
          onClick={() => setFull(!full)}
          className={`rounded-md type-caption font-semibold text-brand-muted hover:text-brand-primary transition-colors coarse:min-h-11 ${C.focusRing}`}
        >
          {full ? "Свернуть описание" : "Показать полностью"}
        </button>
      )}
    </div>
  );
}

/** Сумма сделки для поля ввода: голое число без пробелов и знака рубля.
 *  API отдаёт её то числом, то строкой вида «2400000.00». */
export function dealAmountRaw(amount: number | string | null | undefined): string {
  if (amount == null || amount === "") return "";
  const num = Number(amount);
  return Number.isFinite(num) ? String(num) : "";
}

/** «март 2027» for a YYYY-MM-01 date. */
export function closeMonthLabel(iso: string): string {
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  return d.toLocaleDateString("ru-RU", { month: "long", year: "numeric" }).replace(" г.", "");
}

/** This month and the next 12 as YYYY-MM-01; a past saved month stays selectable. */
export function closeMonthOptions(current: string | null, now = new Date()): string[] {
  const out: string[] = [];
  for (let i = 0; i < 13; i++) {
    const d = new Date(now.getFullYear(), now.getMonth() + i, 1);
    out.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-01`);
  }
  if (current && !out.includes(current.slice(0, 10))) out.unshift(current.slice(0, 10));
  return out;
}

/**
 * Участники лида: список имён, «Добавить» и (×) для ответственного,
 * руководителя и админа; «Выйти из лида» для самого участника.
 */
function ParticipantsRow({ lead }: { lead: LeadOut }) {
  const router = useRouter();
  const { data: me } = useMe();
  const usersQuery = useUsers();
  const participants = useLeadParticipants(lead.id);
  const add = useAddParticipant(lead.id);
  const remove = useRemoveParticipant(lead.id);
  const [picking, setPicking] = useState(false);
  const [confirmingLeave, setConfirmingLeave] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const list = participants.data ?? [];
  const canManage = canManageLead(me, lead);
  const isParticipant = !!me && lead.assigned_to !== me.id && list.some((p) => p.user_id === me.id);
  const taken = new Set([lead.assigned_to, ...list.map((p) => p.user_id)]);
  const options = activeUsers(usersQuery.data?.items).filter((u) => !taken.has(u.id));

  function onAdd(userId: string | null) {
    if (!userId) return;
    setError(null);
    add.mutate(
      { user_id: userId },
      {
        onSuccess: () => setPicking(false),
        onError: (e) => setError(apiErrorDetail(e, "Не удалось добавить участника")),
      },
    );
  }

  function onRemove(userId: string) {
    setError(null);
    remove.mutate(
      { user_id: userId },
      { onError: (e) => setError(apiErrorDetail(e, "Не удалось убрать участника")) },
    );
  }

  function onLeave() {
    if (!me) return;
    setConfirmingLeave(false);
    remove.mutate(
      { user_id: me.id },
      {
        onSuccess: () => router.push("/pipeline"),
        onError: (e) => setError(apiErrorDetail(e, "Не удалось выйти из лида")),
      },
    );
  }

  return (
    <div className={INFO_ROW}>
      <span className={`type-caption text-brand-muted`}>Участники</span>
      <div className="min-w-0 space-y-2">
        {list.length === 0 ? (
          !canManage && <span className={`block type-caption text-brand-muted`}>Нет</span>
        ) : (
          <ul className="flex flex-wrap gap-2">
            {list.map((p) => (
              <li
                key={p.user_id}
                className="inline-flex items-center gap-1 max-w-full rounded-full bg-brand-panel px-3 py-1 type-caption text-brand-primary"
              >
                <span className="truncate">{p.name ?? p.user_id.slice(0, 8)}</span>
                {canManage && (
                  <button
                    type="button"
                    onClick={() => onRemove(p.user_id)}
                    disabled={remove.isPending}
                    aria-label={`Убрать участника ${p.name ?? ""}`.trim()}
                    className="shrink-0 text-brand-muted hover:text-rose transition-colors"
                  >
                    <X size={12} />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}

        {canManage &&
          (picking ? (
            <div className="flex items-center gap-2">
              <UserSelect
                value={null}
                onChange={onAdd}
                users={options}
                meId={me?.id}
                allowEmpty
                emptyLabel="Выберите сотрудника"
                disabled={add.isPending}
                aria-label="Добавить участника"
                className="min-w-0 flex-1"
              />
              <button
                type="button"
                onClick={() => setPicking(false)}
                aria-label="Отмена"
                className="shrink-0 text-brand-muted hover:text-brand-primary"
              >
                <X size={14} />
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setPicking(true)}
              className={`rounded-md type-caption text-brand-muted hover:text-brand-primary hover:underline coarse:-my-3 coarse:min-h-11 ${C.focusRing}`}
            >
              Добавить
            </button>
          ))}

        {isParticipant && (
          <button
            type="button"
            onClick={() => setConfirmingLeave(true)}
            disabled={remove.isPending}
            className="type-caption text-rose hover:underline disabled:opacity-50"
          >
            Выйти из лида
          </button>
        )}

        {error && <p className="type-hint text-rose">{error}</p>}
      </div>

      <Modal
        open={confirmingLeave}
        onClose={() => setConfirmingLeave(false)}
        title="Выйти из лида?"
        size="max-w-sm"
      >
        <h3 className="type-section-title text-brand-primary">Выйти из лида?</h3>
        <p className="mt-2 type-body text-brand-muted">
          Карточка пропадёт из вашего списка.
        </p>
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirmingLeave(false)}>
            Отмена
          </Button>
          <Button variant="destructive" onClick={onLeave}>
            Выйти
          </Button>
        </div>
      </Modal>
    </div>
  );
}
