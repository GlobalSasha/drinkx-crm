"use client";
import type { LeadOut, Stage } from "@/lib/types";
import { C } from "@/lib/design-system";
import { Badge, type BadgeProps } from "@/components/ui/Badge";
import { LeadInfoBlock } from "./LeadInfoBlock";
import { PrimaryContactCard } from "./PrimaryContactCard";
import { SourceSection } from "./SourceSection";
import { DocumentsCard } from "@/components/drive/DocumentsCard";
import { CustomFieldsPanel } from "./CustomFieldsPanel";

// Always-visible left column of the lead card. Independent of the right
// column's active tab. Order is act-now → details: summary, deal params,
// primary contact, source, custom fields. «Что дальше» lives in the header.

const NO_AMOUNT = "Не указана";

function formatRub(value: number | string | null | undefined): string {
  if (value == null || value === "") return NO_AMOUNT;
  const n = typeof value === "string" ? Number(value) : value;
  if (!Number.isFinite(n)) return NO_AMOUNT;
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
  onPipelineMoved,
}: {
  lead: LeadOut;
  onOpenTab?: (tab: string) => void;
  readOnly?: boolean;
  onPipelineMoved?: (stage: Stage) => void;
}) {
  // У аренды deal_amount — плата в месяц, а не сумма сделки (как в LeadInfoBlock).
  const rental = lead.commercial_model === "rental";
  const amount = formatRub(lead.deal_amount);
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
          {rental ? "Аренда в месяц" : "Сумма сделки"}
        </p>
        <p className={`type-card-title ${C.color.text} tabular-nums`}>
          {rental && amount !== NO_AMOUNT ? `${amount}/мес` : amount}
        </p>
      </div>

      {/* Папка клиента на Google Диске */}
      <DocumentsCard
        leadId={lead.id}
        onOpen={onOpenTab ? () => onOpenTab("documents") : undefined}
      />

      {/* Deal params (inline-editable) */}
      <LeadInfoBlock lead={lead} readOnly={readOnly} onPipelineMoved={onPipelineMoved} />

      {/* Primary contact */}
      <PrimaryContactCard
        lead={lead}
        onOpenContacts={onOpenTab ? () => onOpenTab("contacts") : undefined}
        readOnly={readOnly}
      />

      {/* Source (renders only for form-sourced leads) */}
      <SourceSection lead={lead} />

      {/* Custom fields (renders only when the workspace has any) */}
      <CustomFieldsPanel leadId={lead.id} readOnly={readOnly} />
    </div>
  );
}
