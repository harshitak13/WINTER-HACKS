import type { ReactNode } from "react";
import { cn } from "./cn";

interface EmptyStateProps {
  /** An emoji or icon. */
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  /** The next thing to do. */
  action?: ReactNode;
  className?: string;
}

export function EmptyState({ icon, title, children, action, className }: EmptyStateProps) {
  return (
    <div className={cn("flex flex-col items-center gap-2 px-4 py-8 text-center", className)}>
      {icon && <div aria-hidden className="text-4xl">{icon}</div>}
      <p className="font-display text-lg font-semibold text-gray-900">{title}</p>
      {children && <div className="max-w-sm text-sm text-gray-600">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
