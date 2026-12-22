import { useId, type ReactNode } from "react";
import { cn } from "./cn";

interface SliderProps {
  value: number;
  onChange: (value: number) => void;
  min: number;
  max: number;
  step?: number;
  label?: ReactNode;
  /** What a screen reader says for the value, e.g. "10 PM". */
  valueText?: string;
  disabled?: boolean;
  className?: string;
}

export function Slider({ value, onChange, min, max, step = 1, label, valueText, disabled, className }: SliderProps) {
  const id = useId();
  return (
    <div className={cn("space-y-1", className)}>
      {label && (
        <label htmlFor={id} className="flex justify-between text-sm font-semibold text-gray-800">
          <span>{label}</span>
          {valueText && <span className="text-maroon">{valueText}</span>}
        </label>
      )}
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        aria-valuetext={valueText}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-2 w-full cursor-pointer appearance-none rounded-full bg-cream-dark accent-maroon disabled:cursor-not-allowed"
      />
    </div>
  );
}
