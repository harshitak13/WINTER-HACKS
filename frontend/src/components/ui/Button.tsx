import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "lg" | "xl";

const VARIANTS: Record<ButtonVariant, string> = {
  primary: "bg-maroon text-white hover:bg-maroon-dark active:bg-maroon-dark",
  secondary: "border border-maroon/25 bg-white text-maroon hover:bg-cream active:bg-cream-dark",
  ghost: "text-maroon hover:bg-maroon/10 active:bg-maroon/15",
  danger: "bg-red-600 text-white hover:bg-red-700 active:bg-red-800",
};

// lg and xl are for phones at the venue: at least 48 px tall.
const SIZES: Record<ButtonSize, string> = {
  sm: "min-h-8 rounded-lg px-3 py-1 text-sm",
  md: "min-h-10 rounded-lg px-4 py-2",
  lg: "min-h-12 rounded-xl px-5 py-3 text-lg",
  xl: "min-h-16 rounded-2xl px-6 py-4 text-xl",
};

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Shows a spinner and blocks clicks while something is being saved. */
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", loading = false, disabled, className, children, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cn(
        "inline-flex select-none items-center justify-center gap-2 font-semibold transition-colors",
        "disabled:cursor-not-allowed disabled:opacity-50",
        VARIANTS[variant],
        SIZES[size],
        className,
      )}
      {...rest}
    >
      {loading && (
        <span aria-hidden className="h-4 w-4 animate-spin rounded-full border-2 border-current border-r-transparent" />
      )}
      {children}
    </button>
  );
});
