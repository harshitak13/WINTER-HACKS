// The page behind the QR card on every table (Person D). Public.
// Three huge buttons; the coordinator gets an alert when enough guests at a table tap the same one.
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { useGuestView, useSendFeedback } from "@/api/live";
import { cn } from "@/components/ui";
import { translate, useLang, type Key } from "@/i18n";
import { LanguageSwitch } from "@/i18n/LanguageSwitch";
import { tableNumber } from "@/lib/format";
import type { Feedback } from "@/types";

const OPTIONS: { type: Feedback["type"]; icon: string; label: Key; tone: string }[] = [
  { type: "cold", icon: "🥶", label: "tp.cold", tone: "bg-blue-600 active:bg-blue-700" },
  { type: "loud", icon: "🔊", label: "tp.loud", tone: "bg-amber-600 active:bg-amber-700" },
  { type: "access", icon: "♿", label: "tp.access", tone: "bg-maroon active:bg-maroon-dark" },
];

const COOL_DOWN_S = 60;

export default function TablePage() {
  const { eventId = "", tableId = "" } = useParams();
  const [search] = useSearchParams();
  const token = search.get("token") ?? "";
  // Only a guest who came from their own page has a token; it also tells us the wedding's name.
  const { data: view } = useGuestView(token);
  const send = useSendFeedback();
  const { t, lang } = useLang();
  // A table is shared: under the chosen language every line is repeated in a second one,
  // so a neighbour who reads another script can still follow.
  const second = lang === "en" ? "hi" : "en";
  const [sent, setSent] = useState<{ type: Feedback["type"]; already: boolean } | null>(null);
  const [wait, setWait] = useState(0);

  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  useEffect(() => {
    document.title = `${t("common.tableN", { n: tableNumber(tableId) })} | Shaadi Sorted`;
  }, [tableId, t]);

  const report = (type: Feedback["type"]) =>
    send.mutate({ eventId, tableId, type, token: token || undefined }, {
      onSuccess: () => {
        setSent({ type, already: false });
        setWait(COOL_DOWN_S);
        navigator.vibrate?.(80);
      },
      onError: (err) => {
        if (err instanceof ApiError && err.status === 429) {
          setSent({ type, already: true });
          setWait(COOL_DOWN_S);
        } else if (err instanceof ApiError && err.status === 404) {
          toast.error(t("tp.badTable"));
        } else {
          toast.error(t("tp.sendFailed"));
        }
      },
    });

  const locked = wait > 0 || send.isPending;
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col gap-4 px-4 pb-8 pt-6">
      <header className="flex flex-col items-center text-center">
        <LanguageSwitch className="mb-4" />
        <p className="font-display text-lg font-semibold text-maroon"><span aria-hidden>🪔</span> {view?.event.name ?? "Shaadi Sorted"}</p>
        <h1 className="font-display text-5xl font-bold text-gray-900">{t("common.tableN", { n: tableNumber(tableId) })}</h1>
        <p className="mt-2 text-xl text-gray-700">{t("tp.ask")}</p>
        <p lang={second} className="text-gray-600">{translate(second, "tp.ask")}</p>
      </header>

      <div aria-live="polite">
        {sent && (
          <div role="status" className={cn("animate-pop rounded-3xl p-5 text-center", sent.already ? "bg-amber-100 text-amber-900" : "bg-emerald-100 text-emerald-900")}>
            <p className="text-2xl font-bold">🙏 {t(sent.already ? "tp.already" : "tp.sent")}</p>
            <p lang={second} className="mt-1 text-lg">{translate(second, sent.already ? "tp.already" : "tp.sent")}</p>
          </div>
        )}
      </div>

      <div className="grid flex-1 content-start gap-4">
        {OPTIONS.map((o) => (
          <button
            key={o.type} type="button" disabled={locked} onClick={() => report(o.type)}
            className={cn(
              "flex min-h-[120px] w-full items-center gap-4 rounded-3xl px-5 py-4 text-left text-white shadow-md transition-opacity",
              o.tone, locked && "opacity-40",
            )}
          >
            <span aria-hidden className="text-6xl leading-none">{o.icon}</span>
            <span>
              <span className="block text-2xl font-bold leading-tight">{t(o.label)}</span>
              <span lang={second} className="block text-lg text-white/90">{translate(second, o.label)}</span>
            </span>
          </button>
        ))}
      </div>

      {wait > 0 && <p className="text-center text-gray-600">{t("tp.again", { n: wait })}</p>}
      {token && (
        <p className="text-center">
          <Link to={`/g/${encodeURIComponent(token)}`} className="inline-flex min-h-12 items-center font-semibold text-maroon underline">{t("tp.back")}</Link>
        </p>
      )}
    </main>
  );
}
