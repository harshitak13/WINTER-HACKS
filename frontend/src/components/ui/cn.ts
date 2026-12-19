import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Join class names; later Tailwind classes win over earlier ones ("px-4" then "px-2" -> "px-2"). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
