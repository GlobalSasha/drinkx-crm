import * as React from "react";
import { cn } from "@/lib/cn";
import { C } from "@/lib/design-system";

/**
 * SegmentedControl — переключатель из нескольких вариантов (один выбран).
 * Без состояния: `value` и `onChange` приходят снаружи.
 *
 *   <SegmentedControl
 *     ariaLabel="Период"
 *     options={[{ value: "week", label: "Неделя" }, { value: "month", label: "Месяц" }]}
 *     value={period}
 *     onChange={setPeriod}
 *   />
 */
export interface SegmentedOption {
  value: string;
  label: React.ReactNode;
}

export interface SegmentedControlProps {
  options: SegmentedOption[];
  value: string;
  onChange: (value: string) => void;
  ariaLabel: string;
}

export function SegmentedControl({ options, value, onChange, ariaLabel }: SegmentedControlProps) {
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className="inline-flex bg-brand-panel rounded-full p-1 gap-1"
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(opt.value)}
            className={cn(
              "h-8 px-3 rounded-full type-button transition-colors",
              C.focusRing,
              active
                ? "bg-white text-brand-primary"
                : "text-brand-muted hover:text-brand-primary",
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
