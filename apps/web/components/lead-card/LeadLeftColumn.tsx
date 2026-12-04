"use client";
import type { LeadOut } from "@/lib/types";
import { C } from "@/lib/design-system";
import { Badge, type BadgeProps } from "@/components/ui/Badge";
import { LeadInfoBlock } from "./LeadInfoBlock";
import { PrimaryContactCard } from "./PrimaryContactCard";
import { SourceSection } from "./SourceSection";
import { CustomFieldsPanel } from "./CustomFieldsPanel";

// Always-visible left column of the lead card. Independent of the right
// column's active tab. Order is act-now → details: summary, deal params,
// primary contact, source, custom fields. «Что дальше» lives in the header.

function formatRub(value: number | string | null | undefined): string {
  if (value == null || value === "") return "Не указана";
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return "Не указана";
  return new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 }).format(n) + " ₽";
}

const PRIORITY_VARIANT: Record<string, BadgeProps["variant"]> = {
  A: "success",
  B: "success2",
  C: "warning",
  D: "neutral",
};

export function LeadLeftColumn({
  lead,
  onOpenTab,
  readOnly = false,
}: {
  lead: LeadOut;
  onOpenTab?: (tab: string) => void;
  readOnly?: boolean;
}) {
  return (
    <div className="space-y-4">
      {/* Summary — money + priority at a glance */}
      <div className="rounded-card border border-brand-border bg-white p-4">
        {lead.priority && (
          <Badge variant={PRIORITY_VARIANT[lead.priority] ?? "neutral"}>
            Приоритет {lead.priority}
          </Badge>
        )}
        <p className={`type-hint text-brand-muted ${lead.priority ? "mt-2.5" : ""}`}>
          Сумма сделки
        </p>
        <p className={`type-card-title ${C.color.text} tabular-nums`}>{formatRub(lead.deal_amount)}</p>
      </div>

      {/* Deal params (inline-editable) */}
      <LeadInfoBlock lead={lead} readOnly={readOnly} />

      {/* Primary contact */}
      <PrimaryContactCard
        lead={lead}
        onOpenContacts={onOpenTab ? () => onOpenTab("contacts") : undefined}
        readOnly={readOnly}
      />

      {/* Source (renders only for form-sourced leads) */}
      <SourceSection lead={lead} />

      {/* Custom fields (renders only when the workspace has any) */}
      <CustomFieldsPanel leadId={lead.id} />
    </div>
  );
}
