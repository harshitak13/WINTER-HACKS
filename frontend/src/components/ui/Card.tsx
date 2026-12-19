import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "./cn";

interface CardProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title?: ReactNode;
  /** Buttons or a badge on the right of the title. */
  action?: ReactNode;
  padded?: boolean;
}

export function Card({ title, action, padded = true, className, children, ...rest }: CardProps) {
  return (
    <section className={cn("rounded-2xl bg-white shadow-sm", padded && "p-4", className)} {...rest}>
      {(title || action) && (
        <header className={cn("mb-3 flex items-center justify-between gap-3", !padded && "px-4 pt-4")}>
          {title && <h2 className="text-lg font-semibold text-maroon">{title}</h2>}
          {action}
        </header>
      )}
      {children}
    </section>
  );
}
