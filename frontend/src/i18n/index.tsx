// Three languages for every screen Person D owns: English, हिन्दी, తెలుగు.
//
//   const { t, lang, setLang } = useLang();
//   t("g.keptUntil", { time: "8:45 PM" })
//
// The choice is kept on the device (localStorage). To add a language: copy en.ts,
// translate it, and add it to LANGS and DICT below; the build fails if a key is missing.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { en, type Key } from "./en";
import { hi } from "./hi";
import { te } from "./te";

export type Lang = "en" | "hi" | "te";
export type { Key };
export type Vars = Record<string, string | number>;
export type Translate = (key: Key, vars?: Vars) => string;

export const LANGS: { id: Lang; short: string; name: string; locale: string }[] = [
  { id: "en", short: "EN", name: "English", locale: "en-IN" },
  { id: "hi", short: "हिं", name: "हिन्दी", locale: "hi-IN" },
  { id: "te", short: "తె", name: "తెలుగు", locale: "te-IN" },
];

const DICT: Record<Lang, Record<Key, string>> = { en, hi, te };
const STORE_KEY = "kb-lang";
const isLang = (value: unknown): value is Lang => value === "en" || value === "hi" || value === "te";

/** One string in one language. Use this outside React, or to show a second language next to the chosen one. */
export function translate(lang: Lang, key: Key, vars?: Vars): string {
  const text: string = DICT[lang][key] ?? en[key];
  return vars ? text.replace(/\{(\w+)\}/g, (whole, name: string) => (name in vars ? String(vars[name]) : whole)) : text;
}

export const localeOf = (lang: Lang) => LANGS.find((l) => l.id === lang)?.locale ?? "en-IN";

function stored(): Lang | null {
  try {
    const value = localStorage.getItem(STORE_KEY);
    return isLang(value) ? value : null;
  } catch {
    return null;
  }
}

function fromBrowser(): Lang {
  for (const tag of navigator.languages ?? [navigator.language]) {
    const base = tag.toLowerCase().split("-")[0];
    if (isLang(base)) return base;
  }
  return "en";
}

interface LangContext {
  lang: Lang;
  locale: string;
  /** The person picked this language: it is remembered on this device. */
  setLang: (lang: Lang) => void;
  /** A default that applies only until the person picks (e.g. the guest's own language). */
  suggest: (lang: Lang) => void;
  t: Translate;
}

const Ctx = createContext<LangContext | null>(null);

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [chosen, setChosen] = useState<Lang | null>(stored);
  const [suggested, setSuggested] = useState<Lang | null>(null);
  const lang = chosen ?? suggested ?? fromBrowser();

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const setLang = useCallback((next: Lang) => {
    setChosen(next);
    try {
      localStorage.setItem(STORE_KEY, next);
    } catch {
      // private browsing: the choice lasts until the tab closes
    }
  }, []);

  const value = useMemo<LangContext>(() => ({
    lang, locale: localeOf(lang), setLang, suggest: setSuggested,
    t: (key, vars) => translate(lang, key, vars),
  }), [lang, setLang]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLang(): LangContext {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useLang must be used inside <LanguageProvider>");
  return ctx;
}

/** "2 min ago" in the chosen language. */
export function agoText(t: Translate, iso: string | null | undefined, now = Date.now()): string {
  const at = Date.parse(iso ?? "");
  if (Number.isNaN(at)) return "";
  const s = Math.max(0, Math.round((now - at) / 1000));
  if (s < 45) return t("ago.now");
  if (s < 3600) return t("ago.min", { n: Math.round(s / 60) });
  return t("ago.hour", { n: Math.round(s / 3600) });
}
