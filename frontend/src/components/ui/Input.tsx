import { forwardRef, useId, type InputHTMLAttributes, type ReactNode } from "react";
import { cn } from "./cn";

export const FIELD_CLASS =
  "w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-base placeholder:text-gray-400 disabled:bg-gray-50 disabled:text-gray-500";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: ReactNode;
  /** Shown in red under the field. */
  error?: string;
  hint?: ReactNode;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { label, error, hint, className, id, ...rest },
  ref,
) {
  const auto = useId();
  const fieldId = id ?? auto;
  const field = (
    <input
      ref={ref}
      id={fieldId}
      aria-invalid={error ? true : undefined}
      aria-describedby={error || hint ? `${fieldId}-note` : undefined}
      className={cn(FIELD_CLASS, error && "border-red-500", className)}
      {...rest}
    />
  );
  if (!label && !error && !hint) return field;
  return (
    <div className="space-y-1">
      {label && <label htmlFor={fieldId} className="block text-sm font-semibold text-gray-800">{label}</label>}
      {field}
      {(error || hint) && (
        <p id={`${fieldId}-note`} className={cn("text-sm", error ? "text-red-700" : "text-gray-600")}>{error ?? hint}</p>
      )}
    </div>
  );
});
