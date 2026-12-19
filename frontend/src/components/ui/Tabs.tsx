import { useRef, type KeyboardEvent, type ReactNode } from "react";
import { cn } from "./cn";

export interface TabItem<T extends string> {
  id: T;
  label: ReactNode;
  /** A small count next to the label, e.g. open alerts. Hidden when 0 or undefined. */
  count?: number;
}

interface TabsProps<T extends string> {
  tabs: TabItem<T>[];
  value: T;
  onChange: (id: T) => void;
  "aria-label": string;
  className?: string;
}

/** A row of tabs; arrow keys move between them. Render the selected panel yourself below it. */
export function Tabs<T extends string>({ tabs, value, onChange, className, ...rest }: TabsProps<T>) {
  const list = useRef<HTMLDivElement>(null);
  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = tabs[(tabs.findIndex((t) => t.id === value) + step + tabs.length) % tabs.length];
    onChange(next.id);
    list.current?.querySelector<HTMLButtonElement>(`[data-tab="${next.id}"]`)?.focus();
  };
  return (
    <div
      ref={list}
      role="tablist"
      aria-label={rest["aria-label"]}
      onKeyDown={onKeyDown}
      className={cn("flex flex-wrap gap-1 rounded-xl bg-gray-100 p-1", className)}
    >
      {tabs.map((t) => {
        const selected = t.id === value;
        return (
          <button
            key={t.id}
            type="button"
            role="tab"
            data-tab={t.id}
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(t.id)}
            className={cn(
              "flex flex-1 items-center justify-center gap-1 whitespace-nowrap rounded-lg px-2 py-2 text-sm font-semibold",
              selected ? "bg-white text-maroon shadow-sm" : "text-gray-700 hover:text-gray-900",
            )}
          >
            {t.label}
            {!!t.count && (
              <span className={cn("rounded-full px-1.5 text-xs", selected ? "bg-maroon text-white" : "bg-gray-300 text-gray-800")}>{t.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
