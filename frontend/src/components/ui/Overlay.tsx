import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { useLang } from "@/i18n";
import { cn } from "./cn";

interface OverlayProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
  /** Buttons at the bottom. */
  footer?: ReactNode;
  className?: string;
}

/** Shared by Dialog and Drawer: backdrop, Escape to close, focus moved in and given back. */
function Overlay({ open, onClose, title, children, footer, className, side }: OverlayProps & { side: boolean }) {
  const titleId = useId();
  const { t } = useLang();
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    if (!open) return;
    const before = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close.current();
    };
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      before?.focus();
    };
  }, [open]);

  if (!open) return null;
  return createPortal(
    <div className={cn("fixed inset-0 z-50 flex", side ? "justify-end" : "items-end justify-center p-0 sm:items-center sm:p-4")}>
      <div className="print-hidden absolute inset-0 bg-black/45" onClick={onClose} aria-hidden />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className={cn(
          "relative flex max-h-full flex-col bg-white shadow-xl outline-none",
          side ? "h-full w-full max-w-md" : "w-full max-w-lg rounded-t-2xl sm:rounded-2xl",
          className,
        )}
      >
        <header className="print-hidden flex items-center justify-between gap-3 border-b border-cream-dark px-5 py-3">
          <h2 id={titleId} className="text-lg font-semibold text-maroon">{title}</h2>
          <button type="button" onClick={onClose} aria-label={t("common.close")} className="rounded-lg p-2 text-gray-600 hover:bg-gray-100">
            <X className="h-5 w-5" aria-hidden />
          </button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="print-hidden flex flex-wrap justify-end gap-2 border-t border-cream-dark px-5 py-3">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

/** A centred box (a bottom sheet on phones). */
export function Dialog(props: OverlayProps) {
  return <Overlay {...props} side={false} />;
}

/** A panel on the right side. */
export function Drawer(props: OverlayProps) {
  return <Overlay {...props} side />;
}
