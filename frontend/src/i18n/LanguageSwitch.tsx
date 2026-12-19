import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Globe } from "lucide-react";
import { cn } from "@/components/ui/cn";
import { LANGS, useLang } from "./index";

interface Props {
  /**
   * "names" (default): English | हिन्दी | తెలుగు side by side, for guests and ushers on a phone.
   * "menu": one compact button that opens the list, for the coordinator's top bar.
   */
  variant?: "names" | "menu";
  className?: string;
}

/** The choice is remembered on this device. Every language is written in its own script, in full. */
export function LanguageSwitch({ variant = "names", className }: Props) {
  const { lang, setLang, t } = useLang();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  if (variant === "menu") {
    const current = LANGS.find((l) => l.id === lang) ?? LANGS[0];
    return (
      <div ref={box} className={cn("relative shrink-0", className)}>
        <button
          type="button" aria-haspopup="menu" aria-expanded={open} aria-label={`${t("lang.choose")}: ${current.name}`} onClick={() => setOpen((o) => !o)}
          className="flex min-h-10 items-center gap-1.5 rounded-lg px-2.5 text-sm font-semibold text-white/90 hover:bg-white/10"
        >
          <Globe className="h-4 w-4" aria-hidden />
          <span lang={current.id} className="hidden sm:inline">{current.name}</span>
          <ChevronDown className="h-4 w-4" aria-hidden />
        </button>
        {open && (
          <div role="menu" aria-label={t("lang.choose")} className="absolute right-0 z-40 mt-1 w-44 rounded-xl bg-white p-1 text-gray-900 shadow-lg ring-1 ring-black/10">
            {LANGS.map((l) => (
              <button
                key={l.id} type="button" role="menuitemradio" aria-checked={lang === l.id} lang={l.id}
                onClick={() => { setLang(l.id); setOpen(false); }}
                className="flex min-h-11 w-full items-center justify-between gap-2 rounded-lg px-3 text-left text-base hover:bg-cream"
              >
                {l.name}
                {lang === l.id && <Check className="h-4 w-4 text-maroon" aria-hidden />}
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }

  return (
    <div role="group" aria-label={t("lang.choose")} className={cn("flex w-fit max-w-full overflow-hidden rounded-full border-2 border-maroon bg-white text-base font-semibold", className)}>
      {LANGS.map((l) => (
        <button
          key={l.id} type="button" lang={l.id} aria-pressed={lang === l.id} onClick={() => setLang(l.id)}
          className={cn("min-h-11 px-4 leading-none", lang === l.id ? "bg-maroon text-white" : "text-maroon active:bg-cream")}
        >
          {l.name}
        </button>
      ))}
    </div>
  );
}

export default LanguageSwitch;
