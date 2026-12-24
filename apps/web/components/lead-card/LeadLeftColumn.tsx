"use client";
import type { LeadOut, Stage } from "@/lib/types";
import { LeadInfoBlock } from "./LeadInfoBlock";
import { PrimaryContactCard } from "./PrimaryContactCard";
import { SourceSection } from "./SourceSection";
import { DocumentsCard } from "@/components/drive/DocumentsCard";
import { CustomFieldsPanel } from "./CustomFieldsPanel";

// Always-visible left column of the lead card. Independent of the right
// column's active tab. Order is act-now → details: deal params, documents,
// primary contact, source, custom fields. «Что дальше» lives in the header.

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
  return (
    <div className="space-y-4">
      {/* Сумма, приоритет, поля сделки и компании — всё правится на месте */}
      <LeadInfoBlock lead={lead} readOnly={readOnly} onPipelineMoved={onPipelineMoved} />

      {/* Папка клиента на Google Диске */}
      <DocumentsCard
        leadId={lead.id}
        onOpen={onOpenTab ? () => onOpenTab("documents") : undefined}
      />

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
