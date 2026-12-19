import type { ReactNode } from "react";
import { cn } from "./cn";

export type StatTone = "neutral" | "good" | "warn" | "bad";

const TONES: Record<StatTone, string> = {
  neutral: "text-maroon",
  good: "text-emerald-700",
  warn: "text-amber-700",
  bad: "text-red-700",
};

interface StatProps {
  label: string;
  value: ReactNode;
  /** Smaller text after the number, e.g. "/ 400". */
  suffix?: ReactNode;
  /** A line under the number, e.g. "+12 in the last 5 min". */
  delta?: ReactNode;
  tone?: StatTone;
  /** A button on the card, e.g. "Re-plan". */
  action?: ReactNode;
  className?: string;
}

/** One big number with its label. */
export function Stat({ label, value, suffix, delta, tone = "neutral", action, className }: StatProps) {
  return (
    <div className={cn("flex flex-col justify-between gap-1 rounded-2xl bg-white p-4 shadow-sm", className)}>
      <p className="text-sm font-medium text-gray-600">{label}</p>
      <p className={cn("font-display text-3xl font-bold leading-none tabular-nums", TONES[tone])}>
        {value}
        {suffix && <span className="ml-1 text-base font-medium text-gray-500">{suffix}</span>}
      </p>
      {(delta || action) && (
        <div className="flex min-h-7 items-center justify-between gap-2 text-sm text-gray-600">
          <span>{delta}</span>
          {action}
        </div>
      )}
    </div>
  );
}
