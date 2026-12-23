"use client";
import { memo } from "react";
import { useRouter } from "next/navigation";
import { useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { Bell, ClipboardList, Globe, Star, UserPlus } from "lucide-react";
import type { LeadListItem } from "@/lib/types";
import { C } from "@/lib/design-system";
import { segmentShortLabel } from "@/lib/i18n";
import { Badge } from "@/components/ui/Badge";
import { DrinkXMark } from "@/components/layout/DrinkXLogo";
import { useMe } from "@/lib/hooks/use-me";

import { ProjectChipLink, useProjectMark } from "@/components/projects/ProjectMarks";
import { DuplicateChip, useDuplicateMark } from "./DuplicateMarks";

interface Props {
  lead: LeadListItem;
  // Карточка в колонке «Выиграно» — перед названием фирменный X.
  won?: boolean;
}

/**
 * Pipeline Kanban card — Sprint «Lead Card Redesign».
 *
 * Fixed three-row layout (~88px tall):
 *   1. Company name
 *   2. ★ Primary contact name — empty (whitespace) when no primary set
 *      so the card height stays constant across the column
 *   3. Bottom info bar — segment chip, open tasks / followups
 *      counters (only when > 0), and a date on the right
 *
 * Removed from the previous design (intentionally): priority badge,
 * score, fit_score, rotting indicators. The pipeline view is now a
 * pure «who / what / when» surface; AI and rotting metadata live in
 * the Lead Card detail view.
 */
function PipelineLeadCardImpl({ lead, won }: Props) {
  const router = useRouter();
  const { data: me } = useMe();
  // Менеджер видит здесь и лиды, где он только участник.
  const isParticipantOnly =
    me?.role === "manager" && !!lead.assigned_to && lead.assigned_to !== me.id;
  // Похожий лид в воронке или копия в общей базе — см. DuplicatesReviewModal.
  const dupMark = useDuplicateMark(lead.id);
  const projectMark = useProjectMark(lead.id);

  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: lead.id, disabled: isParticipantOnly });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  };

  function handleKey(e: React.KeyboardEvent) {
    if (e.key === "Enter") {
      e.preventDefault();
      router.push(`/leads/${lead.id}`);
    }
  }

  // Date right-aligned in the bottom row: assigned_at if known, else
  // created_at. Format DD.MM.YY. Both fields are guaranteed populated
  // for any lead the list query returns, so the fallback chain is
  // mostly defensive against future schema changes.
  const dateIso = lead.assigned_at ?? lead.created_at;
  const dateLabel = dateIso ? formatDDMMYY(dateIso) : "";
  // Метка проекта длинная, и день в ней должен читаться. Дата ей уступает
  // всегда, сегмент — если рядом есть что-то ещё, а когда соседей двое и
  // больше, «участник» и дубль остаются значками.
  const neighbours = [
    isParticipantOnly,
    !!dupMark,
    lead.open_tasks_count > 0 || lead.open_followups_count > 0,
  ].filter(Boolean).length;
  const compact = !!projectMark && neighbours > 1;
  // Рядом с меткой проекта подпись сжимается раньше неё. Число большое, чтобы
  // метка не теряла и доли пикселя: из-за них появляется многоточие.
  const yields = projectMark ? { flexShrink: 99999 } : undefined;

  return (
    <div
      ref={setNodeRef}
      style={style}
      {...attributes}
      {...listeners}
      role="link"
      tabIndex={0}
      aria-label={`Открыть лид ${lead.company_name}`}
      onClick={() => router.push(`/leads/${lead.id}`)}
      onKeyDown={handleKey}
      className={`font-sans bg-white border ${dupMark ? "border-brand-accent/50" : "border-brand-border"} rounded-md p-3 h-24 shrink-0 flex flex-col justify-between cursor-pointer select-none transition-[opacity,border-color] duration-150 hover:border-brand-accent/30 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-2 focus-visible:ring-offset-brand-bg`}
    >
      {/* Row 1 — company name (bold, single line). Sprint 3.6 G7:
          attribution Globe icon for form-sourced leads — operationally
          important during Q3 paid campaigns (paid leads need faster
          response than cold ones). One-character visual cost. */}
      <p className={`type-caption font-semibold ${C.color.text} truncate leading-snug flex items-center gap-1`}>
        {lead.source?.startsWith("form:") && (
          <span
            title={lead.source_form_name ?? "Заявка с формы"}
            className="text-brand-accent-text shrink-0 inline-flex"
            aria-label="Заявка с лендинга"
          >
            <Globe size={10} aria-hidden />
          </span>
        )}
        {won && (
          <DrinkXMark label="Выиграно" className="w-3 h-3 shrink-0 fill-brand-accent" />
        )}
        <span className="truncate">{lead.company_name}</span>
      </p>

      {/* Row 2 — primary contact name with star prefix. Always
          rendered (with placeholder) so the card height stays
          constant in the column. */}
      <p className="flex items-center gap-1 type-caption text-brand-muted-strong truncate min-h-4">
        {lead.primary_contact_name ? (
          <>
            <Star size={11} fill="currentColor" className="text-brand-accent shrink-0" />
            <span className="truncate">{lead.primary_contact_name}</span>
          </>
        ) : (
          <span className="opacity-0">—</span>
        )}
      </p>

      {/* Row 3 — bottom info bar */}
      <div className="flex items-center gap-1.5 text-xs text-brand-muted">
        {lead.segment && !(projectMark && neighbours > 0) && (
          <Badge className="min-w-0 max-w-24" style={yields} title={lead.segment}>
            <span className="truncate">{segmentShortLabel(lead.segment)}</span>
          </Badge>
        )}
        {isParticipantOnly && compact && (
          <span
            role="img"
            aria-label="Вы участник этого лида"
            title="Вы участник этого лида"
            className="inline-flex shrink-0 text-brand-accent-text"
          >
            <UserPlus size={12} aria-hidden />
          </span>
        )}
        {isParticipantOnly && !compact && (
          <Badge
            variant="accent"
            className={projectMark ? "min-w-0" : "shrink-0"}
            style={yields}
            title="Вы участник этого лида"
          >
            <span className="truncate">участник</span>
          </Badge>
        )}
        {projectMark && <ProjectChipLink mark={projectMark} />}
        {dupMark && <DuplicateChip mark={dupMark} fit={compact ? "icon" : projectMark ? "shrink" : "full"} />}
        {lead.open_tasks_count > 0 && (
          <span
            className="inline-flex shrink-0 items-center gap-0.5 tabular-nums"
            title={`Открытых задач: ${lead.open_tasks_count}`}
          >
            <ClipboardList size={10} />
            {lead.open_tasks_count}
          </span>
        )}
        {lead.open_followups_count > 0 && (
          <span
            className="inline-flex shrink-0 items-center gap-0.5 tabular-nums"
            title={`Открытых follow-up: ${lead.open_followups_count}`}
          >
            <Bell size={10} />
            {lead.open_followups_count}
          </span>
        )}
        {!projectMark && (
          <span className="ml-auto tabular-nums shrink-0">{dateLabel}</span>
        )}
      </div>
    </div>
  );
}

function formatDDMMYY(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yy = String(d.getFullYear() % 100).padStart(2, "0");
  return `${dd}.${mm}.${yy}`;
}

export const PipelineLeadCard = memo(PipelineLeadCardImpl);
