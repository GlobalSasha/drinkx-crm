"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { useLaunchProject } from "@/lib/hooks/use-projects";
import { missingText, mskDate } from "@/lib/projects";
import type { ProjectOut } from "@/lib/types";
import {
  ErrorText,
  Field,
  FIELD,
  FormFields,
  MIN_DATE,
  ProjectDialog,
  TOUCH,
  useSave,
} from "./form";

/** «Пилот запущен»: фактическая дата и какие точки заработали. */
export function LaunchModal({ project, onClose }: { project: ProjectOut; onClose: () => void }) {
  const today = mskDate();
  const launch = useLaunchProject(project.id);
  const { busy, error, run } = useSave();
  const [date, setDate] = useState(today);
  const [working, setWorking] = useState<string[]>([]);
  // Дату запуска спрашиваем здесь же.
  const missing = project.missing.filter((item) => item !== "start");

  return (
    <ProjectDialog title="Пилот запущен" busy={busy} onClose={onClose}>
      <form
        className="flex flex-col gap-4"
        onSubmit={async (e) => {
          e.preventDefault();
          const ok = await run(() =>
            launch.mutateAsync({
              started_on: date,
              // Отмеченную точку могли успеть удалить.
              working_point_ids: working.filter((id) => project.points.some((p) => p.id === id)),
            }),
          );
          if (ok) onClose();
        }}
      >
        <FormFields busy={busy}>
          <div>
            <Field label="Дата запуска">
              <input
                type="date"
                required
                min={MIN_DATE}
                max={today}
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className={FIELD}
              />
            </Field>
            <p className="type-caption mt-1 text-brand-muted">
              Это первый день пилота. Можно указать прошедшую дату.
            </p>
          </div>
          {project.points.length > 0 && (
            <fieldset>
              <legend className="type-label mb-2 text-brand-muted">Какие точки заработали</legend>
              <div className="flex flex-col gap-2">
                {project.points.map((point) => (
                  <label
                    key={point.id}
                    className="type-body flex cursor-pointer items-center gap-3 text-brand-primary coarse:min-h-11"
                  >
                    <input
                      type="checkbox"
                      checked={working.includes(point.id)}
                      onChange={(e) =>
                        setWorking((ids) =>
                          e.target.checked
                            ? [...ids, point.id]
                            : ids.filter((id) => id !== point.id),
                        )
                      }
                      className="h-4 w-4 shrink-0 accent-brand-accent"
                    />
                    <span className="min-w-0 [overflow-wrap:anywhere]">{point.name}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}
          {missing.length > 0 && (
            <p className="type-body text-brand-muted">
              Не заполнено: {missingText(missing)}. Запустить можно и так, дополните позже.
            </p>
          )}
          <ErrorText>{error}</ErrorText>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" className={TOUCH} disabled={busy}>
              {busy && <Loader2 size={14} className="animate-spin" aria-hidden />}
              Пилот запущен
            </Button>
            <Button
              type="button"
              variant="ghost"
              className={TOUCH}
              onClick={onClose}
              disabled={busy}
            >
              Отмена
            </Button>
          </div>
        </FormFields>
      </form>
    </ProjectDialog>
  );
}
