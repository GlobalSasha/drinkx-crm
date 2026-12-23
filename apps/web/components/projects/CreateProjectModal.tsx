"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { gateViolations } from "@/lib/gate";
import { useMoveStage } from "@/lib/hooks/use-leads";
import { usePipelines } from "@/lib/hooks/use-pipelines";
import { useCreateProject } from "@/lib/hooks/use-projects";
import { isPilotStage } from "@/lib/projects";
import type { GateViolationOut, LeadOut, Stage } from "@/lib/types";
import {
  ErrorText,
  Field,
  FIELD,
  FormFields,
  GateRefusal,
  MAX_DATE,
  MIN_DATE,
  ProjectDialog,
  TOUCH,
  useSave,
} from "./form";

interface Props {
  lead: Pick<LeadOut, "id" | "company_name" | "pipeline_id" | "stage_id">;
  /** Окно открыла CRM после перехода на этап пилота, а не человек: в карточке
   *  лида или на доске. */
  offer?: "lead" | "board";
  onClose: () => void;
}

/** Правило сервера (`_pilot_stage`): лид переводим, только если он до пилота
 *  ещё не дошёл. */
function pilotAhead(stages: Stage[], stageId: string | null): Stage | null {
  const current = stages.find((s) => s.id === stageId);
  const pilot = [...stages].sort((a, b) => a.position - b.position).find(isPilotStage);
  return pilot && (!current || current.position < pilot.position) ? pilot : null;
}

/** «Создать проект»: название, плановая дата и перевод лида на этап пилота. */
export function CreateProjectModal({ lead, offer, onClose }: Props) {
  const router = useRouter();
  const { data: pipelines } = usePipelines();
  const create = useCreateProject(lead.id);
  const moveStage = useMoveStage();
  const { busy, error, setError, run } = useSave();
  const [name, setName] = useState(() => `Пилот · ${lead.company_name}`.slice(0, 200));
  const [plannedStart, setPlannedStart] = useState("");
  const [move, setMove] = useState(true);
  const [violations, setViolations] = useState<GateViolationOut[]>([]);
  const [skipReason, setSkipReason] = useState("");
  // Лид уже перевели, а проект создать не вышло.
  const [movedTo, setMovedTo] = useState<string | null>(null);

  const stages = pipelines?.find((p) => p.id === lead.pipeline_id)?.stages ?? [];
  const pilot = movedTo ? null : pilotAhead(stages, lead.stage_id);
  // Переводить больше некуда — отказ уже не в силе (ответ на переход потерялся,
  // а лид перечитался на новом этапе).
  const refused = pilot !== null && violations.length > 0;
  const canSkip = refused && !violations.some((v) => v.hard);

  async function submit(moveLead: boolean) {
    const skip = moveLead && canSkip && pilot;
    if (skip && !skipReason.trim()) return setError("Напишите, почему продолжаем без этого");
    await run(async () => {
      try {
        if (skip) {
          // Создание проекта пропускать проверку не умеет, это делает обычный
          // переход. Он идёт первым: повтор после сбоя тогда безопасен.
          await moveStage.mutateAsync({
            leadId: lead.id,
            body: { stage_id: pilot.id, gate_skipped: true, skip_reason: skipReason.trim() },
          });
          setMovedTo(pilot.name);
          setViolations([]);
        }
        const project = await create.mutateAsync({
          name,
          planned_start: plannedStart || null,
          move_to_pilot: moveLead && !skip,
        });
        onClose();
        router.push(`/projects/${project.id}`);
      } catch (err) {
        const blocked = gateViolations(err);
        if (!blocked) throw err;
        setViolations(blocked);
      }
    });
  }

  return (
    <ProjectDialog title="Создать проект" busy={busy} onClose={onClose}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void submit(pilot !== null && move && (!refused || canSkip));
        }}
      >
        <FormFields busy={busy}>
          <p className="type-body text-brand-muted">
            {offer && "Лид на этапе пилота. "}
            В проекте видны сроки, точки и оборудование пилота.
          </p>
          {/* Доска знает только о незавершённых проектах. */}
          {offer === "board" && (
            <p className="type-body text-brand-muted">
              Если у лида уже был проект, его можно вернуть в работу в карточке лида.
            </p>
          )}
          <Field label="Название">
            <input
              required
              maxLength={200}
              value={name}
              onChange={(e) => setName(e.target.value)}
              className={FIELD}
            />
          </Field>
          <Field label="Плановая дата запуска" optional>
            <input
              type="date"
              min={MIN_DATE}
              max={MAX_DATE}
              value={plannedStart}
              onChange={(e) => setPlannedStart(e.target.value)}
              className={FIELD}
            />
          </Field>
          {pilot && !refused && (
            <label className="type-body flex cursor-pointer items-center gap-3 text-brand-primary coarse:min-h-11">
              <input
                type="checkbox"
                checked={move}
                onChange={(e) => setMove(e.target.checked)}
                className="h-4 w-4 shrink-0 accent-brand-accent"
              />
              <span className="min-w-0 [overflow-wrap:anywhere]">
                Перевести лид на этап «{pilot.name}»
              </span>
            </label>
          )}
          <GateRefusal
            violations={refused ? violations : []}
            reason={skipReason}
            onReason={(value) => {
              setSkipReason(value);
              setError(null);
            }}
          />
          {movedTo && (
            <p className="type-body text-brand-muted">Лид уже на этапе «{movedTo}»</p>
          )}
          <ErrorText>{error}</ErrorText>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" className={TOUCH} disabled={busy}>
              {busy && <Loader2 size={14} className="animate-spin" aria-hidden />}
              {canSkip
                ? "Перевести и создать"
                : refused
                  ? "Создать, не переводя лид"
                  : "Создать проект"}
            </Button>
            {canSkip && (
              <Button
                type="button"
                variant="pill"
                className={TOUCH}
                disabled={busy}
                onClick={() => void submit(false)}
              >
                Создать, не переводя лид
              </Button>
            )}
            <Button type="button" variant="ghost" className={TOUCH} onClick={onClose} disabled={busy}>
              {offer ? "Не сейчас" : "Отмена"}
            </Button>
          </div>
        </FormFields>
      </form>
    </ProjectDialog>
  );
}
