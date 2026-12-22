// The guest's own page (Person D). Public: opened from the link or QR on the invitation.
// Mobile first, big text. English, Hindi or Telugu: Hindi first for guests whose language is Hindi.
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { MapPin } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { toast } from "sonner";
import { useAcceptOffer, useSwapReply } from "@/api/alerts";
import { ApiError } from "@/api/client";
import { useGuestView, useHoldReply, usePatchGuestSelf, type LiveGuestView, type LivePrompt } from "@/api/live";
import { Toran } from "@/components/brand/Toran";
import { SeatMap } from "@/components/live/SeatMap";
import { Button, Dialog, Skeleton, cn } from "@/components/ui";
import { translate, useLang, type Lang, type Translate } from "@/i18n";
import { LanguageSwitch } from "@/i18n/LanguageSwitch";
import { addMinutes, clock, firstName, isoClock, tableNumber } from "@/lib/format";
import { featureName, landmarkText } from "@/lib/venue";

const BANNER: Record<LivePrompt["type"], string> = {
  hold: "bg-marigold text-gray-900",
  offer: "bg-emerald-600 text-white",
  swap: "bg-blue-700 text-white",
  moved: "bg-maroon text-white",
};

function Section({ title, children, className }: { title?: string; children: ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-3xl bg-white p-5 shadow-sm", className)}>
      {title && <h2 className="mb-3 text-xl font-semibold text-maroon">{title}</h2>}
      {children}
    </section>
  );
}

// ---------- prompts: "Are you coming?", "a warm seat is free", "would you swap?", "you were moved" ----------
function Prompts({ view, token, t, lang }: { view: LiveGuestView; token: string; t: Translate; lang: Lang }) {
  const holdReply = useHoldReply(token);
  const accept = useAcceptOffer();
  const swap = useSwapReply();
  // Answered prompts disappear at once; the next refresh confirms it.
  const [done, setDone] = useState<string[]>([]);
  // "Not coming" gives up seats for the whole family: never on a single stray tap.
  const [leaving, setLeaving] = useState<LivePrompt | null>(null);
  const keyOf = (p: LivePrompt) => (p.type === "offer" ? `offer-${p.offerId}` : p.type === "swap" ? `swap-${p.swapId}` : p.type);
  const hide = (p: LivePrompt) => setDone((d) => [...d, keyOf(p)]);
  const fail = (err: unknown) => toast.error(err instanceof ApiError && err.status ? err.message : t("common.error"));
  const busy = holdReply.isPending || accept.isPending || swap.isPending;

  // A new "Are you coming?" (the second ask) must show again.
  const asking = view.prompts.some((p) => p.type === "hold");
  useEffect(() => {
    if (!asking) setDone((d) => d.filter((k) => k !== "hold"));
  }, [asking]);

  const open = view.prompts.filter((p) => !done.includes(keyOf(p)));
  if (!open.length) return null;

  const reply = (p: LivePrompt, coming: boolean, etaMin?: number) =>
    holdReply.mutate({ coming, etaMin }, {
      onSuccess: () => {
        hide(p);
        if (!coming) toast.success(t("g.thanksTold"));
      },
      onError: fail,
    });

  return (
    <div className="sticky top-0 z-20 -mx-4 space-y-2 px-4 pb-2 pt-2" aria-live="polite">
      {open.map((p) => (
        <div key={keyOf(p)} role="alert" className={cn("animate-enter rounded-3xl p-4 shadow-lg", BANNER[p.type])}>
          <p className="text-lg font-semibold leading-snug">{(lang === "hi" ? p.textHi : lang === "te" ? p.textTe : undefined) ?? p.text}</p>
          {p.type === "hold" && (
            <div className="mt-3 grid gap-2">
              <Button size="lg" disabled={busy} onClick={() => reply(p, true, 20)} className="bg-maroon text-white hover:bg-maroon-dark">{t("g.coming20")}</Button>
              <Button size="lg" disabled={busy} onClick={() => reply(p, true, 45)} className="bg-white text-maroon hover:bg-cream">{t("g.coming45")}</Button>
              <Button size="lg" variant="ghost" disabled={busy} onClick={() => setLeaving(p)} className="text-gray-900 underline hover:bg-black/10">{t("g.notComing")}</Button>
            </div>
          )}
          {p.type === "offer" && (
            <Button
              size="lg" disabled={busy} className="mt-3 w-full bg-white text-emerald-800 hover:bg-emerald-50"
              onClick={() => accept.mutate({ offerId: p.offerId, token }, {
                onSuccess: (r) => { hide(p); toast.success(t("g.offerWon", { n: tableNumber(r.tableId) })); },
                onError: (err) => { hide(p); toast.error(err instanceof ApiError && err.status === 409 ? t("g.offerTaken") : t("common.error")); },
              })}
            >
              {t("g.accept")}
            </Button>
          )}
          {p.type === "swap" && (
            <div className="mt-3 grid grid-cols-[2fr_1fr] gap-2">
              {([true, false] as const).map((yes) => (
                <Button
                  key={String(yes)} size="lg" disabled={busy}
                  className={yes ? "bg-white text-blue-800 hover:bg-blue-50" : "border border-white/60 bg-transparent text-white hover:bg-white/10"}
                  onClick={() => swap.mutate({ swapId: p.swapId, token, yes }, {
                    onSuccess: () => { hide(p); toast.success(yes ? t("g.swapDone") : t("g.swapDeclined")); },
                    onError: fail,
                  })}
                >
                  {yes ? t("g.swapYes") : t("g.swapNo")}
                </Button>
              ))}
            </div>
          )}
        </div>
      ))}
      <Dialog
        open={!!leaving} onClose={() => setLeaving(null)} title={t("g.notComingTitle")}
        footer={(
          <>
            <Button size="lg" variant="secondary" onClick={() => setLeaving(null)}>{t("g.notComingBack")}</Button>
            <Button size="lg" variant="danger" loading={holdReply.isPending} onClick={() => { if (leaving) reply(leaving, false); setLeaving(null); }}>
              {t("g.notComingYes")}
            </Button>
          </>
        )}
      >
        <p className="text-lg text-gray-800">{t("g.notComingBody")}</p>
      </Dialog>
    </div>
  );
}

// ---------- "When are you leaving?" ----------
function LeavingPicker({ view, token, t }: { view: LiveGuestView; token: string; t: Translate }) {
  const patch = usePatchGuestSelf(token);
  const current = view.guest.leaving;
  const isTime = /^\d{1,2}:\d{2}$/.test(current);
  const [picking, setPicking] = useState(isTime);
  const [time, setTime] = useState(isTime ? current : "23:00");

  const save = (leaving: string) =>
    patch.mutate({ leaving }, { onSuccess: () => toast.success(t("g.saved")), onError: (err) => toast.error(err.message || t("common.error")) });

  const options = [
    { id: "after_dinner", label: t("g.afterDinner"), hint: t("g.around", { time: clock(addMinutes(view.event.dinnerStart, 90)) }) },
    { id: "after_pheras", label: t("g.afterPheras"), hint: t("g.around", { time: clock(addMinutes(view.venue.pheraMuhurat, 60)) }) },
    { id: "all_night", label: t("g.allNight"), hint: "" },
  ];
  const hour = Number(time.split(":")[0]);
  const inRange = hour >= 21 || hour < 3 || time === "03:00";

  return (
    <Section title={t("g.leavingTitle")}>
      <p className="mb-3 text-gray-700">{t("g.leavingWhy")}</p>
      <div role="radiogroup" aria-label={t("g.leavingTitle")} className="grid gap-2">
        {options.map((o) => {
          const selected = !picking && current === o.id;
          return (
            <button
              key={o.id} type="button" role="radio" aria-checked={selected} disabled={patch.isPending}
              onClick={() => { setPicking(false); if (current !== o.id) save(o.id); }}
              className={cn(
                "flex min-h-14 items-center justify-between gap-3 rounded-2xl border-2 px-4 py-3 text-left text-lg font-semibold",
                selected ? "border-maroon bg-maroon text-white" : "border-maroon/20 bg-cream text-gray-900",
              )}
            >
              <span>{o.label}</span>
              {o.hint && <span className={cn("text-base font-normal", selected ? "text-white/85" : "text-gray-600")}>{o.hint}</span>}
            </button>
          );
        })}
        <button
          type="button" role="radio" aria-checked={picking} onClick={() => setPicking(true)}
          className={cn(
            "flex min-h-14 items-center justify-between gap-3 rounded-2xl border-2 px-4 py-3 text-left text-lg font-semibold",
            picking ? "border-maroon bg-maroon text-white" : "border-maroon/20 bg-cream text-gray-900",
          )}
        >
          <span>{t("g.pickTime")}</span>
          {isTime && <span className={cn("text-base font-normal", picking ? "text-white/85" : "text-gray-600")}>{clock(current)}</span>}
        </button>
      </div>
      {picking && (
        <div className="mt-3 space-y-2">
          <div className="flex gap-2">
            <input
              type="time" value={time} onChange={(e) => setTime(e.target.value)} aria-label={t("g.pickTime")} step={300}
              className="min-h-14 min-w-0 flex-1 rounded-2xl border-2 border-maroon/30 bg-white px-4 text-xl"
            />
            <Button size="lg" loading={patch.isPending} disabled={!time || !inRange || time === current} onClick={() => save(time)}>{t("g.saveTime")}</Button>
          </div>
          {!inRange && <p className="text-sm text-red-700">{t("g.timeRange")}</p>}
        </div>
      )}
    </Section>
  );
}

function RideCard({ view, t, lang }: { view: LiveGuestView; t: Translate; lang: Lang }) {
  const ride = view.ride;
  if (!ride) return <Section title={t("g.ride")}><p className="text-lg text-gray-700">{t("g.rideLater")}</p></Section>;
  const gate = view.venue.features.find((f) => f.id === ride.gateId);
  return (
    <Section title={t("g.ride")}>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-lg">
        <dt className="text-gray-600">{t("g.leaveAt")}</dt>
        <dd className="font-display text-2xl font-bold text-maroon">{clock(ride.leaveAt)}</dd>
        <dt className="text-gray-600">{t("g.gate")}</dt>
        <dd className="font-semibold">{lang === "en" ? gate?.label ?? ride.gateId : gate ? featureName(gate, t) : ride.gateId}</dd>
        {!!ride.companions?.length && (
          <>
            <dt className="text-gray-600">{t("g.with")}</dt>
            <dd>{ride.companions.join(", ")}</dd>
          </>
        )}
      </dl>
      <p className="mt-3 text-lg">{ride.driverName ? `🚗 ${t("g.driver", { name: ride.driverName })}` : `🚕 ${t("g.cab")}`}</p>
      {ride.fogAdvice && <p className="mt-3 rounded-2xl bg-amber-100 p-3 font-semibold text-amber-900">🌫️ {ride.fogAdvice}</p>}
    </Section>
  );
}

export default function GuestPage() {
  const { token = "" } = useParams();
  const { data: view, error, isPending, isError, refetch } = useGuestView(token);
  const { t, lang, locale, suggest } = useLang();
  // Until the guest picks a language themselves, open in the one on their invitation.
  const invited = view?.guest.lang;
  useEffect(() => {
    if (invited === "hi") suggest("hi");
  }, [invited, suggest]);
  const pageUrl = useMemo(() => `${window.location.origin}/g/${token}`, [token]);

  useEffect(() => {
    if (view) document.title = `${view.event.name} | Shaadi Sorted`;
  }, [view]);

  if (isPending) {
    return (
      <main className="mx-auto max-w-md space-y-4 p-4" role="status" aria-label={t("g.loading")}>
        <Skeleton className="h-16" />
        <Skeleton className="h-72 rounded-3xl" />
        <Skeleton className="h-40 rounded-3xl" />
      </main>
    );
  }
  if (!view) {
    const missing = error instanceof ApiError && error.status === 404;
    // Nobody has chosen a language yet on a broken link: say it in all three.
    const others = (["en", "hi", "te"] as const).filter((l) => l !== lang);
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center gap-3 p-6 text-center">
        <LanguageSwitch />
        <p aria-hidden className="text-5xl">🪔</p>
        <h1 className="text-2xl font-bold text-maroon">{missing ? t("g.notFound") : t("common.error")}</h1>
        {others.map((l) => <p key={l} lang={l} className="text-lg text-gray-800">{translate(l, missing ? "g.notFound" : "common.error")}</p>)}
        <p className="text-gray-700">{missing ? t("g.notFoundHint") : error?.message}</p>
        {!missing && <Button size="lg" onClick={() => void refetch()}>{t("common.tryAgain")}</Button>}
      </main>
    );
  }

  const { guest, event, table, hold } = view;
  const name = lang === "hi" ? firstName(guest.nameHi || guest.name) : firstName(guest.name);
  const date = new Date(`${event.date}T00:00:00`).toLocaleDateString(locale, { day: "numeric", month: "long", year: "numeric" });

  return (
    <main lang={lang} className="mx-auto max-w-md space-y-5 px-4 pb-10 text-lg">
      <div>
        <Toran className="-mx-4 w-[calc(100%+2rem)] max-w-none" />
        <LanguageSwitch className="mx-auto mt-1" />
      </div>
      <Prompts view={view} token={token} t={t} lang={lang} />

      <header>
        <h1 className="text-3xl font-bold leading-tight text-maroon">{t("g.namaste", { name })}</h1>
        <p className="mt-1 text-gray-700">{event.name}</p>
        <p className="text-base text-gray-600">{date}, {event.venueName}</p>
        <a
          href={`https://www.google.com/maps/search/?api=1&query=${view.venue.location.lat},${view.venue.location.lng}`} target="_blank" rel="noreferrer"
          className="mt-1 inline-flex min-h-11 items-center gap-1.5 text-base font-semibold text-maroon underline"
        >
          <MapPin className="h-4 w-4" aria-hidden /> {t("g.openMaps")}
        </a>
      </header>

      {isError && <p className="rounded-2xl bg-amber-100 p-3 text-base text-amber-900">{t("g.offline")}</p>}
      {guest.status === "arrived" && <p className="rounded-2xl bg-emerald-100 p-3 font-semibold text-emerald-900">✅ {t("g.arrived")}</p>}
      {hold?.state === "waiting_eta" && hold.until && guest.status !== "arrived" && (
        <p className="rounded-2xl bg-marigold-light p-3 font-semibold text-gray-900">
          {t("g.keptUntil", { time: isoClock(hold.until) })}
          {hold.fogExtended && <span className="block font-normal">🌫️ {t("g.fog")}</span>}
        </p>
      )}

      {/* The one thing most guests came for. */}
      <section className="overflow-hidden rounded-[2rem] bg-maroon text-white shadow-lg shadow-maroon/20">
        {/* A thin marigold frame, like the border printed on a wedding card. */}
        <div className="m-2 rounded-[1.6rem] border border-marigold/60 px-5 pb-5 pt-4 text-center">
          <h2 className="text-lg font-medium text-marigold-light">{t("g.yourTable")}</h2>
          {table ? (
            <>
              <p className="font-display text-[7rem] font-bold leading-[1.05] tabular-nums" aria-label={t("common.tableN", { n: tableNumber(table.id) })}>
                {tableNumber(table.id)}
              </p>
              <p className="mt-1 inline-flex items-start gap-1.5 text-left text-xl text-white/95">
                <MapPin className="mt-1 h-5 w-5 shrink-0 text-marigold" aria-hidden />
                {lang === "en" ? table.landmark : landmarkText(table, view.venue, t, table.landmark)}
              </p>
            </>
          ) : (
            <p className="mt-2 text-left text-xl">{guest.status === "released" ? t("g.released") : t("g.noTable")}</p>
          )}
        </div>
        {table && (
          <div className="bg-white px-1 pt-2">
            <SeatMap venue={view.venue} tableId={table.id} />
          </div>
        )}
      </section>

      {/* A fact, not a choice: a line, not another card. */}
      <div className="flex items-baseline justify-between gap-3 border-l-4 border-marigold py-1 pl-4">
        <h2 className="text-xl font-semibold text-maroon">{t("g.dinner")}</h2>
        <p className="text-xl font-semibold">{t("g.dinnerFrom", { time: clock(event.dinnerStart) })}</p>
      </div>

      <LeavingPicker view={view} token={token} t={t} />
      <RideCard view={view} t={t} lang={lang} />

      {/* The entry pass: a ticket with a tear line, because the usher scans it at the gate. */}
      <section className="relative overflow-hidden rounded-3xl bg-white text-center shadow-sm">
        <div className="bg-maroon px-5 py-3 text-white">
          <h2 className="text-xl font-semibold">{t("g.qr")}</h2>
          <p className="text-base text-marigold-light">{t("g.qrHint")}</p>
        </div>
        <div className="px-5 pb-5 pt-6">
          <div className="mx-auto w-fit rounded-2xl bg-white p-2 ring-1 ring-maroon/15">
            <QRCodeSVG value={pageUrl} size={216} level="M" fgColor="#3F0F21" title={t("g.qrTitle", { name: guest.name })} />
          </div>
        </div>
        <div className="relative border-t-2 border-dashed border-maroon/25 px-5 py-3">
          <span aria-hidden className="absolute -left-3 -top-3 h-6 w-6 rounded-full bg-cream" />
          <span aria-hidden className="absolute -right-3 -top-3 h-6 w-6 rounded-full bg-cream" />
          <p className="font-display text-xl font-semibold text-gray-900">{guest.name}</p>
          <p className="text-base text-gray-600">{event.name}{table ? `, ${t("common.tableN", { n: tableNumber(table.id) })}` : ""}</p>
        </div>
      </section>

      {table && (
        <p className="text-center">
          <Link to={`/t/${event.id}/${table.id}?token=${encodeURIComponent(token)}`} className="inline-flex min-h-12 items-center font-semibold text-maroon underline">
            {t("g.uncomfortable")}
          </Link>
        </p>
      )}
    </main>
  );
}
