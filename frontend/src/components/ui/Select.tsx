import { forwardRef, useId, type ReactNode, type SelectHTMLAttributes } from "react";
import { cn } from "./cn";
import { FIELD_CLASS } from "./Input";

export interface SelectOption {
  value: string;
  label: string;
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: ReactNode;
  /** Either pass options, or <option> children. */
  options?: SelectOption[];
}

export const Select = forwardRef<HTMLSelectElement, SelectProps>(function Select(
  { label, options, className, id, children, ...rest },
  ref,
) {
  const auto = useId();
  const fieldId = id ?? auto;
  const field = (
    <select ref={ref} id={fieldId} className={cn(FIELD_CLASS, "pr-8", className)} {...rest}>
      {options ? options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>) : children}
    </select>
  );
  if (!label) return field;
  return (
    <div className="space-y-1">
      <label htmlFor={fieldId} className="block text-sm font-semibold text-gray-800">{label}</label>
      {field}
    </div>
  );
});
