"use client";

import { useState } from "react";
import {
  CalendarClock,
  CircleDollarSign,
  Bookmark,
  Tag,
  TrendingUp,
  Layers,
  MapPin,
  Flag,
  Navigation,
  Globe,
  Mail,
  Phone,
  Fingerprint,
  User,
  Loader2,
  Pencil,
  GitBranch,
  Users,
  X,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { DEAL_BRANDS, type CommercialModel, type DealBrand, type DealItem, type LeadOut } from "@/lib/types";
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
import { apiErrorDetail } from "@/lib/api-error";
import { UserSelect } from "@/components/ui/UserSelect";
import { Modal } from "@/components/ui/Modal";
import { Button } from "@/components/ui/Button";
import {
  SEGMENT_OPTIONS,
  dealTypeLabel,
  DEAL_TYPE_LABELS,
} from "@/lib/i18n";
import { C } from "@/lib/design-system";
import { Card, CardHeader, CardTitle } from "@/components/ui/Card";
import { PipelineMoveModal } from "@/components/lead-card/PipelineMoveModal";
import { EnrichmentControl } from "./EnrichmentControl";
import { brandOfItems, DealItemsRow, dealItemsOf, itemsHaveAmounts } from "./DealItemsRow";

interface Props {
  lead: LeadOut;
  /** Участник лида: поля не правятся, правит ответственный. */
  readOnly?: boolean;
}

const PRIORITY_OPTIONS = ["A", "B", "C", "D"] as const;
const COMMERCIAL_MODEL_LABELS: Record<CommercialModel, string> = {
  sale: "Продажа",
  rental: "Аренда",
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

function formatRub(value: number | string | null | undefined): string {
  if (value == null || value === "") return "Не указана";
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return "Не указана";
  return (
    new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 }).format(n) +
    " ₽"
  );
}

export function LeadInfoBlock({ lead, readOnly = false }: Props) {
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
  const assignedLabel = assignedUser?.email
    ? assignedUser.email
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
    const num = Number(v.replace(/\s+/g, "").replace(",", "."));
    if (!Number.isFinite(num) || num < 0) return;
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
  // Станции из каталога КП и AeroMilk (просьба 15.12), без повторов.
  const equipmentSuggestions = Array.from(
    new Set([
      ...(productsQuery.data ?? [])
        .filter((p) => p.category === "station" || /aeromilk/i.test(p.name))
        .map((p) => p.name),
      "AeroMilk",
    ]),
  );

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

  const currentStage = currentPipeline?.stages.find(
    (st) => st.id === lead.stage_id,
  );
  const [pipelineMoveOpen, setPipelineMoveOpen] = useState(false);

  const dealTypeOptions = Object.keys(DEAL_TYPE_LABELS);
  const segmentOptions = [...SEGMENT_OPTIONS];

  return (
    <Card>
      <CardHeader>
        <CardTitle>Информация</CardTitle>
        {isPending && (
          <Loader2 size={12} className="animate-spin text-brand-muted" />
        )}
      </CardHeader>

      {!readOnly && <EnrichmentControl leadId={lead.id} />}

      {/* Editable company narrative — "что это за клиент" */}
      <DescriptionField
        value={description}
        subtitle={subtitle}
        onSave={onDescription}
        readOnly={readOnly}
      />

      {/* Flat property list — single surface inside the card (no nested
          border/squircle), so it reads as part of «Информация» rather than
          a block-in-a-block. */}
      <div className="mt-4 divide-y divide-brand-border/70">
        <Row
          readOnly={readOnly}
          icon={<GitBranch size={15} className={C.color.muted} />}
          label="Воронка"
          value={currentPipeline?.name ?? null}
          placeholder="Не выбрана"
          hint={currentStage ? `Этап: ${currentStage.name}` : undefined}
          onOpen={() => setPipelineMoveOpen(true)}
        />
        <Row
          readOnly={readOnly}
          icon={<Tag size={15} className={C.color.muted} />}
          label="Модель сделки"
          value={
            lead.commercial_model
              ? COMMERCIAL_MODEL_LABELS[lead.commercial_model]
              : null
          }
          placeholder="Не выбрана"
          onSave={onCommercialModel}
          rawValue={lead.commercial_model}
          inputType="select"
          options={Object.keys(COMMERCIAL_MODEL_LABELS)}
          optionLabel={(v) =>
            COMMERCIAL_MODEL_LABELS[v as CommercialModel] ?? v
          }
        />
        <Row
          icon={<CircleDollarSign size={15} className={C.color.muted} />}
          label={
            lead.commercial_model === "rental"
              ? "Аренда в месяц"
              : lead.commercial_model === "sale"
                ? "Сумма продажи"
                : "Сумма"
          }
          value={lead.deal_amount != null ? formatRub(lead.deal_amount) : null}
          placeholder="Не указана"
          readOnly={readOnly || amountFromItems}
          hint={
            amountFromItems
              ? "сумма позиций оборудования — правится в позициях"
              : lead.commercial_model === "rental"
                ? "₽ в месяц"
                : lead.commercial_model === "sale"
                  ? "полная сумма, ₽"
                  : "сначала выберите модель сделки"
          }
          onSave={onDealAmount}
          rawValue={dealAmountRaw(lead.deal_amount)}
          inputType="number"
          inputProps={{ min: 0, step: "1", placeholder: "2400000" }}
        />
        <Row
          readOnly={readOnly}
          icon={<CalendarClock size={15} className={C.color.muted} />}
          label="Ожидаемый месяц"
          value={lead.expected_close_month ? closeMonthLabel(lead.expected_close_month) : null}
          placeholder="Не указан"
          hint="когда клиент может подписать или купить"
          onSave={onCloseMonth}
          rawValue={lead.expected_close_month}
          inputType="select"
          options={monthOptions}
          optionLabel={closeMonthLabel}
        />
        <DealItemsRow
          lead={lead}
          readOnly={readOnly}
          suggestions={equipmentSuggestions}
          onSave={onDealItems}
        />
        <Row
          readOnly={readOnly || itemsBrand === "both"}
          icon={<Bookmark size={15} className={C.color.muted} />}
          label="Бренд"
          value={itemsBrand === "both" ? "AeroMilk и DrinkX" : lead.deal_brand ?? null}
          hint={itemsBrand === "both" ? "по оборудованию в позициях" : undefined}
          placeholder="Не выбран"
          onSave={onDealBrand}
          inputType="select"
          options={[...DEAL_BRANDS]}
        />
        <Row
          readOnly={readOnly}
          icon={<Tag size={15} className={C.color.muted} />}
          label="Направление сделки"
          value={lead.deal_type ? dealTypeLabel(lead.deal_type) : null}
          placeholder="Не выбран"
          onSave={onLeadField("deal_type")}
          rawValue={lead.deal_type}
          inputType="select"
          options={dealTypeOptions}
          optionLabel={(v) => DEAL_TYPE_LABELS[v] ?? v}
        />
        <Row
          readOnly={readOnly}
          icon={<TrendingUp size={15} className={C.color.muted} />}
          label="Приоритет"
          value={lead.priority ?? null}
          placeholder="Не задан"
          onSave={onLeadField("priority")}
          inputType="select"
          options={[...PRIORITY_OPTIONS]}
        />
        <Row
          readOnly={readOnly}
          icon={<Layers size={15} className={C.color.muted} />}
          label="Сегмент"
          value={lead.segment ?? null}
          placeholder="Не задан"
          rawValue={lead.segment}
          onSave={onLeadField("segment")}
          inputType="select"
          options={segmentOptions}
        />
        <Row
          readOnly={readOnly}
          icon={<Flag size={15} className={C.color.muted} />}
          label="Страна"
          value={lead.country ?? null}
          placeholder="Не указана"
          onSave={onLeadField("country")}
          inputProps={{ maxLength: 80, placeholder: "Россия" }}
        />
        <Row
          readOnly={readOnly}
          icon={<MapPin size={15} className={C.color.muted} />}
          label="Город"
          value={lead.city ?? null}
          placeholder="Не указан"
          onSave={onLeadField("city")}
          inputProps={{ maxLength: 120, placeholder: "Москва" }}
        />
        <Row
          readOnly={readOnly}
          icon={<Navigation size={15} className={C.color.muted} />}
          label="Адрес"
          value={lead.address ?? null}
          placeholder="Не указан"
          onSave={onLeadField("address")}
          inputProps={{ maxLength: 500, placeholder: "ул. Тверская, 1" }}
        />
        <Row
          readOnly={readOnly}
          icon={<Fingerprint size={15} className={C.color.muted} />}
          label="ИНН"
          value={lead.inn ?? null}
          placeholder="Не указан"
          onSave={onLeadField("inn")}
          inputProps={{ maxLength: 20, placeholder: "7707083893" }}
        />
        <Row
          readOnly={readOnly}
          icon={<Globe size={15} className={C.color.muted} />}
          label="Сайт"
          value={lead.website ?? null}
          placeholder="Не указан"
          onSave={onLeadField("website")}
          inputProps={{ maxLength: 512, placeholder: "example.ru" }}
        />
        <Row
          readOnly={readOnly}
          icon={<Mail size={15} className={C.color.muted} />}
          label="Email"
          value={lead.email ?? null}
          placeholder="Не указан"
          onSave={onLeadField("email")}
          inputType="email"
          inputProps={{ maxLength: 254, placeholder: "info@example.ru" }}
        />
        <Row
          readOnly={readOnly}
          icon={<Phone size={15} className={C.color.muted} />}
          label="Телефон"
          value={lead.phone ?? null}
          placeholder="Не указан"
          onSave={onLeadField("phone")}
          inputType="tel"
          inputProps={{ maxLength: 30, placeholder: "+7 999 111-22-33" }}
        />
        <Row
          icon={<User size={15} className={C.color.muted} />}
          label="Ответственный"
          value={assignedLabel}
          readOnly
          hint={lead.assigned_to && !readOnly ? "Изменяется через «Передать»" : undefined}
        />
        <ParticipantsRow lead={lead} />
      </div>

      {pipelineMoveOpen && (
        <PipelineMoveModal
          leadId={lead.id}
          currentPipelineId={lead.pipeline_id}
          onClose={() => setPipelineMoveOpen(false)}
        />
      )}
    </Card>
  );
}

function DescriptionField({
  value,
  subtitle,
  onSave,
  readOnly = false,
}: {
  value: string;
  subtitle: string;
  onSave: (v: string | null) => Promise<unknown>;
  readOnly?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function startEdit() {
    if (readOnly) return;
    setDraft(value);
    setError(null);
    setEditing(true);
  }

  async function commit() {
    setBusy(true);
    try {
      await onSave(draft.trim() === "" ? null : draft.trim());
      setEditing(false);
    } catch (e) {
      // Не сохранилось — текст остаётся в поле, причина видна (BUG-50).
      setError(apiErrorDetail(e, "Не удалось сохранить. Попробуйте ещё раз."));
    } finally {
      setBusy(false);
    }
  }

  if (editing) {
    return (
      <div>
        <textarea
          autoFocus
          rows={3}
          value={draft}
          onChange={(e) => {
            setDraft(e.target.value);
            setError(null);
          }}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Escape") setEditing(false);
          }}
          disabled={busy}
          placeholder="Кто этот клиент, чем занимается, масштаб…"
          className="w-full type-body leading-relaxed bg-brand-bg border border-brand-accent/40 rounded-xl px-3 py-2 focus:outline-none focus:border-brand-accent resize-y"
        />
        {error && (
          <p role="alert" className="type-hint text-rose mt-1">
            {error}
          </p>
        )}
      </div>
    );
  }

  return (
    <div
      onClick={startEdit}
      className={`group rounded-xl -mx-2 px-2 py-1.5 ${readOnly ? "" : "cursor-text hover:bg-brand-bg transition-colors"}`}
    >
      <div className="flex items-start gap-2">
        <p className={`flex-1 type-body leading-relaxed break-words ${value ? C.color.text : C.color.muted}`}>
          {value || (readOnly ? "Описание не задано" : "Описание не задано — нажмите, чтобы добавить")}
        </p>
        {!readOnly && (
          <Pencil
            size={12}
            className="text-brand-muted opacity-0 coarse:opacity-100 group-hover:opacity-100 transition-opacity mt-1 shrink-0"
          />
        )}
      </div>
      {subtitle && (
        <p className={`type-hint ${C.color.muted} mt-1`}>{subtitle}</p>
      )}
    </div>
  );
}

interface RowProps {
  icon: React.ReactNode;
  label: string;
  value: string | null;
  placeholder?: string;
  hint?: string;
  readOnly?: boolean;
  rawValue?: string | null;
  onSave?: (v: string | null) => Promise<unknown>;
  inputType?: "text" | "number" | "email" | "tel" | "select";
  inputProps?: React.InputHTMLAttributes<HTMLInputElement>;
  options?: string[];
  optionLabel?: (v: string) => string;
  /** Строка не правится на месте, а открывает своё окно — как «Воронка». */
  onOpen?: () => void;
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

function Row({
  icon,
  label,
  value,
  placeholder = "—",
  hint,
  readOnly,
  rawValue,
  onSave,
  inputType = "text",
  inputProps,
  options,
  optionLabel,
  onOpen,
}: RowProps) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const editable = !readOnly && (!!onSave || !!onOpen);

  function startEdit() {
    if (!editable) return;
    if (onOpen) {
      onOpen();
      return;
    }
    setDraft(rawValue ?? value ?? "");
    setError(null);
    setEditing(true);
  }

  async function commit() {
    if (!onSave) return;
    // Ничего не меняли — ничего не шлём: щелчок по полю и уход с него не
    // должны переписывать значение.
    if (draft.trim() === (rawValue ?? value ?? "").trim()) {
      setEditing(false);
      return;
    }
    setBusy(true);
    try {
      await onSave(draft.trim() === "" ? null : draft.trim());
      setEditing(false);
    } catch (e) {
      // Не сохранилось — значение остаётся в поле, причина видна (BUG-50).
      setError(apiErrorDetail(e, "Не удалось сохранить. Попробуйте ещё раз."));
    } finally {
      setBusy(false);
    }
  }

  function changeDraft(next: string) {
    setDraft(next);
    setError(null);
  }

  return (
    <div
      onClick={editing ? undefined : startEdit}
      className={`grid grid-cols-1 sm:grid-cols-[9rem_minmax(0,1fr)] gap-1 sm:gap-3 items-start px-1 py-2 group ${
        editable && !editing
          ? "cursor-text hover:bg-brand-bg transition-colors"
          : ""
      }`}
    >
      {/* Property name — flat label, no filled cell / vertical divider */}
      <div className="flex items-center gap-2 min-w-0 pt-px">
        <span className="shrink-0">{icon}</span>
        <span className={`type-caption ${C.color.muted}`}>{label}</span>
      </div>

      {/* Value */}
      <div className="min-w-0">
      <div className="flex items-start gap-2 min-w-0">
        {editing ? (
          inputType === "select" ? (
            <select
              autoFocus
              value={draft}
              onChange={(e) => changeDraft(e.target.value)}
              onBlur={commit}
              onKeyDown={(e) => {
                if (e.key === "Escape") setEditing(false);
                if (e.key === "Enter") void commit();
              }}
              disabled={busy}
              className="w-full min-w-0 type-body bg-brand-bg border border-brand-accent/40 rounded-lg px-2 py-1 focus:outline-none focus:border-brand-accent"
            >
              <option value="">— очистить —</option>
              {(options ?? []).map((opt) => (
                <option key={opt} value={opt}>
                  {optionLabel ? optionLabel(opt) : opt}
                </option>
              ))}
            </select>
          ) : (
            <input
              autoFocus
              type={inputType}
              value={draft}
              onChange={(e) => changeDraft(e.target.value)}
              onBlur={commit}
              onKeyDown={(e) => {
                if (e.key === "Escape") setEditing(false);
                if (e.key === "Enter") void commit();
              }}
              disabled={busy}
              {...inputProps}
              className="w-full min-w-0 type-body bg-brand-bg border border-brand-accent/40 rounded-lg px-2 py-1 focus:outline-none focus:border-brand-accent"
            />
          )
        ) : (
          <>
            <div className="min-w-0 flex-1">
              <span className={`block type-body tabular-nums break-words [overflow-wrap:anywhere] ${value ? C.color.text : C.color.muted}`}>
                {value ?? placeholder}
              </span>
              {hint && (
                <span className={`block type-hint ${C.color.muted} mt-0.5`}>
                  {hint}
                </span>
              )}
            </div>
            {editable && (
              <Pencil
                size={12}
                className="text-brand-muted opacity-0 coarse:opacity-100 group-hover:opacity-100 transition-opacity shrink-0"
              />
            )}
          </>
        )}
      </div>
      {error && (
        <p role="alert" className="type-hint text-rose mt-1">
          {error}
        </p>
      )}
      </div>
    </div>
  );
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
    <div className="grid grid-cols-1 sm:grid-cols-[9rem_minmax(0,1fr)] gap-1 sm:gap-3 items-start px-1 py-2">
      <div className="flex items-center gap-2 min-w-0 pt-px">
        <span className="shrink-0">
          <Users size={15} className={C.color.muted} />
        </span>
        <span className={`type-caption ${C.color.muted}`}>Участники</span>
      </div>
      <div className="min-w-0 space-y-2">
        {list.length === 0 ? (
          <span className={`block type-body ${C.color.muted}`}>Нет</span>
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
              className={`type-caption ${C.color.accent} hover:underline`}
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
