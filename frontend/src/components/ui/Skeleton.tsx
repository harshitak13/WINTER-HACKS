import type { HTMLAttributes } from "react";
import { cn } from "./cn";

/** A grey block that stands in for content while it loads. Size it with className. */
export function Skeleton({ className, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div aria-hidden className={cn("animate-pulse rounded-xl bg-black/[0.07]", className)} {...rest} />;
}
