"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import {
  cleanDealItems,
  DealItemsEditor,
  equipmentNames,
} from "@/components/lead-card/DealItemsEditor";
import { dealItemLabel, dealItemsOf } from "@/components/lead-card/DealItemsRow";
import { Button } from "@/components/ui/Button";
import { LoadingState } from "@/components/ui/LoadingState";
import { SegmentedControl } from "@/components/ui/SegmentedControl";
import { ApiError } from "@/lib/api-client";
import { gateViolationText } from "@/lib/gate";
import { useLead } from "@/lib/hooks/use-lead";
import { usePipelines } from "@/lib/hooks/use-pipelines";
import { useProducts } from "@/lib/hooks/use-products";
import { useConvertProject } from "@/lib/hooks/use-projects";
import { COMMERCIAL_MODEL_LABELS } from "@/lib/i18n";
import {
  gateBlockDetail,
  type CommercialModel,
  type DealItem,
  type GateViolationOut,
  type LeadOut,
  type ProjectConvertIn,
  type ProjectOut,
  type Stage,
} from "@/lib/types";
import {
  ErrorText,
  Field,
  FormFields,
  ProjectDialog,
  Select,
  TEXTAREA,
  TOUCH,
  useSave,
} from "./form";
import { ProjectStatusBadge } from "./ProjectList";

interface Props {
  project: ProjectOut;
  onClose: () => void;
}

/** «Перевести в сделку»: позиции, модель и этап того же лида. */
export function ConvertModal({ project, onClose }: Props) {
  const lead = useLead(project.lead_id);
  const pipelines = usePipelines();
  const convert = useConvertProject(project.id);
  const [result, setResult] = useState<ProjectOut | null>(null);
  // Позиции подставляем один раз, поэтому ждём лид с сервера, а не из кэша.
  // Дальше форму не убираем, даже если лид не перечитался.
  const [ready, setReady] = useState(false);
  if (!ready && lead.isFetchedAfterMount && lead.isSuccess) setReady(true);
  const { refetch } = lead;
  useEffect(() => void refetch(), [refetch]);

  return (
    <ProjectDialog
      title={result ? "Проект завершён" : "Перевести в сделку"}
      busy={convert.isPending}
      onClose={onClose}
    >
      {result ? (
        <Result project={result} onClose={onClose} />
      ) : ready && lead.data && pipelines.data ? (
        <ConvertForm
          project={project}
          lead={lead.data}
          stages={pipelines.data.find((p) => p.id === lead.data.pipeline_id)?.stages ?? []}
          convert={convert.mutateAsync}
          onClose={onClose}
          onDone={setResult}
        />
      ) : lead.isError || pipelines.isError ? (
        <div role="alert">
          <p className="type-body text-brand-muted">Не удалось загрузить данные лида.</p>
          <Button
            variant="pill"
            className={`mt-3 ${TOUCH}`}
            onClick={() => {
              void lead.refetch();
              void pipelines.refetch();
            }}
          >
            Повторить
          </Button>
        </div>
      ) : (
        <LoadingState label="Загружаем данные лида…" />
      )}
    </ProjectDialog>
  );
}

/** Правило сервера (`_deal_stage_id`): с этапа договора и дальше лид не двигаем. */
function stageChoice(stages: Stage[], stageId: string | null) {
  const sorted = [...stages].sort((a, b) => a.position - b.position);
  const current = sorted.find((s) => s.id === stageId);
  const contract = sorted.find(
    (s) => !s.is_won && !s.is_lost && s.name.toLowerCase().includes("договор"),
  );
  return {
    contract,
    // Этап, на котором лид останется.
    staysOn: current && contract && current.position >= contract.position ? current : null,
    options: sorted.filter((s) => !s.is_lost && (!current || s.position >= current.position)),
  };
}

function ConvertForm({
  project,
  lead,
  stages,
  convert,
  onClose,
  onDone,
}: Props & {
  lead: LeadOut;
  stages: Stage[];
  convert: (body: ProjectConvertIn) => Promise<ProjectOut>;
  onDone: (project: ProjectOut) => void;
}) {
  const { data: products } = useProducts();
  const { busy, error, setError, run } = useSave();
  const [initial] = useState<DealItem[]>(() => {
    const items = dealItemsOf(lead);
    return items.length > 0 ? items : [{ equipment: null, quantity: 1 }];
  });
  const [items, setItems] = useState(() => cleanDealItems(initial));
  // Пока не выбрали сами, показываем подставленное.
  const [chosenModel, setModel] = useState<CommercialModel | null>(null);
  const [chosenStage, setStage] = useState<string | null>(null);
  const [violations, setViolations] = useState<GateViolationOut[]>([]);
  const [skipReason, setSkipReason] = useState("");

  const { contract, staysOn, options } = stageChoice(stages, lead.stage_id);
  const model = chosenModel ?? lead.commercial_model;
  const stageId = chosenStage ?? contract?.id ?? "";
  const canSkip = violations.length > 0 && !violations.some((v) => v.hard);
  const changed = JSON.stringify(items) !== JSON.stringify(cleanDealItems(initial));

  async function submit() {
    if (changed && items.some((it) => !it.equipment)) {
      return setError("Укажите оборудование в каждой позиции или уберите пустую");
    }
    if (!model) return setError("Выберите: продажа или аренда");
    if (!staysOn && !stageId) return setError("Выберите этап");
    if (canSkip && !skipReason.trim()) return setError("Напишите, почему продолжаем без этого");
    await run(async () => {
      try {
        onDone(
          await convert({
            // Пустой список сервер не записывает: позиции и сумма лида
            // остаются как есть, даже если сумму вводили руками.
            deal_items: changed ? items : [],
            commercial_model: model,
            ...(!staysOn && { stage_id: stageId }),
            ...(canSkip && { gate_skipped: true, skip_reason: skipReason.trim() }),
          }),
        );
      } catch (err) {
        const blocked =
          err instanceof ApiError && err.status === 409
            ? gateBlockDetail(err.body)?.violations
            : undefined;
        // Сбой сети проверку не отменяет: причина и пропуск остаются.
        if (!blocked) throw err;
        setViolations(blocked);
      }
    });
  }

  return (
    <form
      className="flex flex-col gap-6"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
    >
      <FormFields busy={busy}>
        <fieldset className="min-w-0">
          <legend className="type-label text-brand-muted">Что покупает клиент</legend>
          {project.equipment.length > 0 && (
            <p className="type-caption mt-1 text-brand-muted [overflow-wrap:anywhere]">
              На пилоте: {project.equipment.map(dealItemLabel).join(", ")}
            </p>
          )}
          <div
            className="mt-2 flex flex-col gap-3 coarse:[&_button]:min-h-11 coarse:[&_button]:min-w-11 coarse:[&_input]:min-h-11"
            // Enter в позиции не должен переводить лид в сделку.
            onKeyDown={(e) => {
              if (e.key === "Enter" && e.target instanceof HTMLInputElement) e.preventDefault();
            }}
          >
            <DealItemsEditor
              items={initial}
              suggestions={equipmentNames(products)}
              onChange={(next) => {
                setItems(next);
                setError(null);
              }}
              disabled={busy}
            />
          </div>
          {items.length === 0 && (
            <p className="type-caption mt-2 text-brand-muted">
              Позиций нет — сделка в карточке лида останется прежней
            </p>
          )}
        </fieldset>

        <div className="flex flex-col items-start gap-1 coarse:[&_button]:h-11">
          <span aria-hidden className="type-label text-brand-muted">
            Модель сделки
          </span>
          <SegmentedControl
            ariaLabel="Модель сделки"
            options={Object.entries(COMMERCIAL_MODEL_LABELS).map(([value, label]) => ({
              value,
              label,
            }))}
            value={model ?? ""}
            onChange={(value) => {
              setModel(value as CommercialModel);
              setError(null);
            }}
          />
        </div>

        {staysOn ? (
          <p className="type-body text-brand-muted">
            Лид уже на этапе «{staysOn.name}», этап не изменится
          </p>
        ) : (
          <Field label="Этап воронки">
            <Select
              value={stageId}
              onChange={(e) => {
                setStage(e.target.value);
                // Проверка была для другого этапа.
                setViolations([]);
                setError(null);
              }}
            >
              {!stageId && <option value="">Выберите этап</option>}
              {options.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
        )}

        {violations.length > 0 && (
          <div className="flex flex-col gap-3 rounded-lg border border-rose/20 bg-rose/5 p-4">
            <div role="alert">
              <p className="type-label text-rose">Лид не проходит проверку этапа:</p>
              <ul>
                {violations.map((v) => (
                  <li key={v.code} className="type-body text-rose [overflow-wrap:anywhere]">
                    {gateViolationText(v)}
                  </li>
                ))}
              </ul>
            </div>
            {canSkip && (
              <Field label="Почему продолжаем без этого">
                <textarea
                  rows={2}
                  maxLength={500}
                  value={skipReason}
                  onChange={(e) => {
                    setSkipReason(e.target.value);
                    setError(null);
                  }}
                  className={TEXTAREA}
                />
              </Field>
            )}
          </div>
        )}

        <ErrorText>{error}</ErrorText>
        <div className="flex flex-wrap gap-2">
          <Button type="submit" className={TOUCH} disabled={busy}>
            {busy && <Loader2 size={14} className="animate-spin" aria-hidden />}
            {canSkip ? "Перевести без проверки" : "Перевести в сделку"}
          </Button>
          <Button type="button" variant="ghost" className={TOUCH} onClick={onClose} disabled={busy}>
            Отмена
          </Button>
        </div>
      </FormFields>
    </form>
  );
}

/** Итог — тот, что вернул сервер: автоматизация могла закрыть лид отказом. */
function Result({ project, onClose }: Props) {
  return (
    <div role="status" className="flex flex-col items-start gap-4">
      <ProjectStatusBadge project={project} />
      <p className="type-body text-brand-primary">
        {project.status === "lost"
          ? "Лид закрыт как отказ: так сработала автоматизация воронки. Проверьте карточку лида."
          : "Сделка дальше идёт в карточке лида."}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button asChild className={TOUCH}>
          <Link href={`/leads/${project.lead_id}`}>Открыть лид</Link>
        </Button>
        <Button variant="ghost" className={TOUCH} onClick={onClose}>
          Закрыть
        </Button>
      </div>
    </div>
  );
}
