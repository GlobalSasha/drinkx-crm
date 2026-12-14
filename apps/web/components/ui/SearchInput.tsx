import * as React from "react";
import { Search } from "lucide-react";
import { cn } from "@/lib/cn";

/**
 * SearchInput — поле поиска с иконкой лупы. Все пропсы, кроме `size`, как у
 * `<input>`. `size`: `default` (40px) или `sm` (32px).
 *
 *   <SearchInput value={q} onChange={(e) => setQ(e.target.value)} placeholder="Поиск" />
 */
export interface SearchInputProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "size"> {
  size?: "default" | "sm";
}

export const SearchInput = React.forwardRef<HTMLInputElement, SearchInputProps>(
  ({ size = "default", className, ...props }, ref) => (
    <div className="relative">
      <Search
        size={14}
        aria-hidden
        className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-brand-muted"
      />
      <input
        ref={ref}
        type="search"
        className={cn(
          "w-full pl-8 pr-3 rounded-full bg-white border border-brand-border type-body text-brand-primary outline-none focus:border-brand-accent focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1 focus-visible:ring-offset-brand-bg transition-colors",
          size === "sm" ? "h-8" : "h-10",
          className,
        )}
        {...props}
      />
    </div>
  ),
);
SearchInput.displayName = "SearchInput";
