"use client";

import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/cn";

/**
 * Button primitive. Wraps the existing C.button.* token strings from
 * lib/design-system.ts into CVA variants so callers don't repeat 80+
 * character className literals.
 *
 *   <Button>Сохранить</Button>                       // primary, default size
 *   <Button variant="ghost" size="sm">Отмена</Button>
 *   <Button variant="destructive">Удалить</Button>
 *   <Button asChild><Link href="/x">Открыть</Link></Button>
 *
 * `asChild` lets you compose with Next.js Link or other components that
 * own their root element.
 *
 * NOTE: Every variant string below is an EXACT copy of the corresponding
 * C.button.* entry from lib/design-system.ts. The focus rings and font-semibold
 * are already embedded in those strings — the shared chrome intentionally
 * omits them to avoid Tailwind class conflicts.
 */
const buttonVariants = cva(
  // Shared chrome: layout only. Each variant carries its own `transition`
  // (covers colors + the active:scale press), focus ring and font weight so
  // it stays byte-identical to the C.button.* tokens it mirrors.
  "inline-flex items-center justify-center gap-2 disabled:opacity-40 disabled:pointer-events-none",
  {
    variants: {
      variant: {
        // Exact mirrors of C.button.* from lib/design-system.ts
        primary:
          "bg-brand-accent text-white rounded-full font-semibold transition hover:bg-brand-accent/90 active:scale-[0.96] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-2 focus-visible:ring-offset-brand-bg",
        ghost:
          "bg-transparent text-brand-muted border border-brand-border rounded-full font-semibold transition hover:bg-brand-panel active:scale-[0.96] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-2 focus-visible:ring-offset-brand-bg",
        pill:
          "bg-brand-panel text-brand-muted-strong border border-brand-border rounded-full font-semibold transition hover:bg-brand-border active:scale-[0.96] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-2 focus-visible:ring-offset-brand-bg",
        nav:
          "bg-brand-panel text-brand-primary rounded-full font-semibold transition hover:bg-brand-border active:scale-[0.96] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-2 focus-visible:ring-offset-brand-bg",
        // New variants (no matching C.button.* token — explicitly documented)
        destructive:
          "text-rose bg-rose/10 transition hover:bg-rose/15 active:scale-[0.96] rounded-full font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-2 focus-visible:ring-offset-brand-bg",
        link:
          "text-brand-accent underline-offset-2 transition hover:underline rounded-md font-semibold focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-accent focus-visible:ring-offset-1",
      },
      size: {
        default: "h-10 px-4 type-button",
        sm: "h-8 px-3 type-button",
        lg: "h-12 px-6 type-button",
        icon: "h-10 w-10 p-0",
        "icon-sm": "h-8 w-8 p-0",
      },
    },
    defaultVariants: { variant: "primary", size: "default" },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp
        ref={ref}
        className={cn(buttonVariants({ variant, size, className }))}
        {...props}
      />
    );
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
