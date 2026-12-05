import * as React from "react";
import { cn } from "@/lib/cn";
import { C } from "@/lib/design-system";

/**
 * FilterChip — чип-фильтр (включён / выключен). Без состояния: `active` и
 * `onClick` приходят снаружи.
 *
 *   <FilterChip active={on} onClick={toggle}>Горячие</FilterChip>
 */
export interface FilterChipProps {
  active?: boolean;
  onClick?: () => void;
  children: React.ReactNode;
  className?: string;
}

export function FilterChip({ active = false, onClick, children, className }: FilterChipProps) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-2 h-8 px-3 rounded-full type-button transition-colors",
        C.focusRing,
        active
          ? "bg-brand-accent text-white"
          : "bg-brand-panel text-brand-muted-strong hover:bg-brand-border",
        className,
      )}
    >
      {children}
    </button>
  );
}
