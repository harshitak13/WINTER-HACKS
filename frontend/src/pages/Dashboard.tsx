// The coordinator's live screen for the wedding night (Person D).
// Everything on it refreshes by itself every few seconds.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Bell, BellOff, ExternalLink, MessageCircle, QrCode } from "lucide-react";
import { toast } from "sonner";
import { useAlerts, useApplyFix } from "@/api/alerts";
import { USE_MOCKS } from "@/api/client";
import { useGuests } from "@/api/guests";
import { useCheckNow, useCheckins, useHolds, useSimulateArrivals, type LiveHold } from "@/api/live";
import { isSolving, usePlan, useReplan } from "@/api/plan";
import { useEvent, useRides, useScores } from "@/api/venue";
import { FloorPlanCanvas } from "@/components/floorplan/FloorPlanCanvas";
import { GuestLayer } from "@/components/floorplan/GuestLayer";
import { LIVE_COLOURS, LiveLayer, type TableMarks } from "@/components/live/LiveLayer";
import { QrCardsDialog } from "@/components/live/QrCardsDialog";
import { Badge, Button, Card, EmptyState, Skeleton, Stat, Tabs, cn, type BadgeTone } from "@/components/ui";
import { agoText, translate, useLang, type Key, type Lang, type Translate } from "@/i18n";
import { clock, currentScoreHour, firstName, isoClock, tableNumber } from "@/lib/format";
import type { Alert, Fix, Guest, Offer, Plan, Ride, Scores } from "@/types";

type TabId = "alerts" | "late" | "arrivals" | "rides" | "warnings";

const EMPTY_PLAN: Plan = {
  version: 0, status: "done", mode: "full", relaxed: false, assign: {}, moved: [],
  metrics: { knowsNobody: 0, warmSeatsToPriorityPct: 0, feudsSeparated: 0, solveSeconds: 0, objective: 0 },
  reasons: {}, explanations: {}, createdAt: "",
};

const HOLD_OPEN = new Set(["asking", "waiting_eta"]);

/** "22:20" -> 22.33, "01:30" -> 25.5 (the night runs 18..26). */
function nightHour(hhmm: string): number {
  const [h, m] = hhmm.split(":").map(Number);
  return (h < 12 ? h + 24 : h) + m / 60;
}

function nowNightHour(): number {
  const now = new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" });
  return nightHour(now);
}

const isOpenOffer = (o: Offer) => !o.acceptedBy && Date.parse(o.expiresAt) > Date.now();

// ---------- arrivals ring ----------
function ArrivedCard({ arrived, expected, label, note }: { arrived: number | undefined; expected: number | undefined; label: string; note?: string }) {
  const share = arrived !== undefined && expected ? Math.min(1, arrived / expected) : 0;
  const r = 30;
  const around = 2 * Math.PI * r;
  return (
    <div className="col-span-2 flex items-center gap-4 rounded-2xl bg-white p-4 shadow-sm lg:col-span-1">
      <svg width="76" height="76" viewBox="0 0 76 76" role="img" aria-label={`${Math.round(share * 100)}%`} className="shrink-0">
        <circle cx="38" cy="38" r={r} fill="none" stroke="#F6EAD6" strokeWidth="9" />
        <circle
          cx="38" cy="38" r={r} fill="none" stroke="#047857" strokeWidth="9" strokeLinecap="round"
          strokeDasharray={`${around * share} ${around}`} transform="rotate(-90 38 38)" style={{ transition: "stroke-dasharray 600ms ease" }}
        />
        <text x="38" y="43" textAnchor="middle" className="fill-gray-900 font-display text-[15px] font-bold">{Math.round(share * 100)}%</text>
      </svg>
      <div className="min-w-0">
        <p className="text-sm font-medium text-gray-600">{label}</p>
        <p className="font-display text-3xl font-bold leading-none text-emerald-700 tabular-nums">
          {arrived ?? "–"}<span className="ml-1 text-base font-medium text-gray-500">/ {expected ?? "–"}</span>
        </p>
        {note && <p className="mt-1 text-sm text-gray-600">{note}</p>}
      </div>
    </div>
  );
}

// ---------- alerts ----------
/**
 * A fix in the coordinator's language. C's backend writes English and Hindi; for any other
 * language (or a missing Hindi line) the sentence is built here from the fix's own numbers.
 */
function fixText(fix: Fix, tableId: string, lang: Lang, t: Translate, names: Map<string, string>): string {
  if (lang === "en") return fix.text;
  if (lang === "hi" && fix.textHi) return fix.textHi;
  const p = fix.params as Record<string, string | number | boolean | undefined>;
  const table = tableNumber(tableId);
  const who = (id: unknown) => (typeof id === "string" ? names.get(id) ?? id : "");
  switch (fix.kind) {
    case "shawls":
      return t("fix.shawls", { n: Number(p.count ?? 1), t: table });
    case "heater_move": {
      const [dx, dy] = [Number(p.dx ?? 0), Number(p.dy ?? 0)];
      const way = [dx && t(dx > 0 ? "fix.right" : "fix.left", { n: Math.abs(dx) }), dy && t(dy > 0 ? "fix.down" : "fix.up", { n: Math.abs(dy) })]
        .filter(Boolean).join(t("fix.and"));
      return t("fix.heaterMove", { id: String(p.featureId ?? ""), way, t: table, gain: Number(p.gainC ?? 0) });
    }
    case "swap":
      return t("fix.swap", { a: who(p.a), b: who(p.b), to: tableNumber(String(p.toTable ?? "")) });
    case "chair":
      return t("fix.chair", { n: Number(p.count ?? 1), t: table });
    case "wheelchair_space":
      return t("fix.wheelchairSpace", { t: table });
    case "replan_guest":
      return t(p.wheelchair ? "fix.replanWheelchair" : "fix.replanGuest", { name: who(p.guestId) });
    default:
      return fix.text;
  }
}

function EffortDots({ effort }: { effort: Fix["effort"] }) {
  const { t } = useLang();
  return (
    <span className="whitespace-nowrap text-xs text-gray-600" title={t("d.effortHint")}>
      <span aria-hidden>{"●".repeat(effort)}{"○".repeat(3 - effort)}</span>
      <span className="sr-only">{t("d.effort", { n: effort })}</span>
    </span>
  );
}

function AlertCard({ alert, eventId, names }: { alert: Alert; eventId: string; names: Map<string, string> }) {
  const apply = useApplyFix(eventId);
  const { t, lang } = useLang();
  const [asked, setAsked] = useState<string | null>(null); // fix id of a swap waiting for the other guest's yes
  const open = alert.status === "open";

  const run = (fix: Fix) =>
    apply.mutate({ tableId: alert.tableId, fixId: fix.id }, {
      onSuccess: (r) => {
        if (r.swap) {
          setAsked(fix.id);
          toast.info(t("d.askedToast", { name: names.get(r.swap.b) ?? t("d.otherGuest") }));
        } else if (r.executionArn) {
          toast.success(t("d.replanFix"));
        } else {
          toast.success(t("d.resolvedToast", { n: tableNumber(alert.tableId) }));
        }
      },
      onError: (err) => toast.error(err.message),
    });

  return (
    <li className={cn("animate-enter rounded-2xl border-2 p-3", open ? "border-red-200 bg-red-50/60" : "border-transparent bg-gray-50")}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-display text-lg font-semibold">{t("common.tableN", { n: tableNumber(alert.tableId) })}</p>
        <p className="flex items-center gap-2 text-base" aria-label={t("d.reports", { ...alert.counts })}>
          {alert.counts.cold > 0 && <span>🥶 {alert.counts.cold}</span>}
          {alert.counts.loud > 0 && <span>🔊 {alert.counts.loud}</span>}
          {alert.counts.access > 0 && <span>♿ {alert.counts.access}</span>}
          <span className="text-xs text-gray-600">{agoText(t, alert.updatedAt)}</span>
          {!open && <Badge tone="green">{t("d.resolved")}</Badge>}
        </p>
      </div>
      {open && (
        <ul className="mt-2 space-y-2">
          {alert.fixes.map((fix) => {
            const waiting = asked === fix.id;
            const other = typeof fix.params.b === "string" ? names.get(fix.params.b) : undefined;
            return (
              <li key={fix.id} className="flex items-start justify-between gap-3 rounded-xl bg-white p-2.5">
                <div className="min-w-0">
                  <p className="font-medium leading-snug">{fixText(fix, alert.tableId, lang, t, names)}</p>
                  {waiting && <p className="mt-1 text-sm font-semibold text-blue-800">{t("d.waiting", { name: other ?? t("d.otherGuest") })}</p>}
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1">
                  <Button size="sm" disabled={apply.isPending || waiting} onClick={() => run(fix)}>
                    {t(waiting ? "d.asked" : fix.needsConsent ? "d.ask" : "d.apply")}
                  </Button>
                  <EffortDots effort={fix.effort} />
                </div>
              </li>
            );
          })}
          {alert.fixes.length === 0 && <li className="text-sm text-gray-700">{t("d.noFix")}</li>}
        </ul>
      )}
    </li>
  );
}

// ---------- late guests ----------
function holdChip(hold: LiveHold, t: Translate): { tone: BadgeTone; text: string } {
  switch (hold.state) {
    case "asking":
      return { tone: "amber", text: t(hold.attempt > 1 ? "d.chipAskedAgain" : "d.chipAsked", { ago: agoText(t, hold.updatedAt) }) };
    case "waiting_eta":
      return { tone: "amber", text: t(hold.fogExtended ? "d.chipComingFog" : "d.chipComing", { time: isoClock(hold.until) }) };
    case "released":
      return hold.backupTableId
        ? { tone: "green", text: t("d.chipBackup", { n: tableNumber(hold.backupTableId) }) }
        : { tone: "neutral", text: t("d.chipReleased") };
    case "locked":
      return { tone: "neutral", text: `★ ${t("d.chipVip")}` };
    default:
      return { tone: "green", text: t("d.chipArrived") };
  }
}

/** Two short beeps. Browsers only allow sound after the coordinator has clicked something on the page. */
function chime() {
  try {
    const Audio = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Audio) return;
    const ctx = new Audio();
    [0, 0.22].forEach((at) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = 740;
      gain.gain.setValueAtTime(0.18, ctx.currentTime + at);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + at + 0.18);
      osc.connect(gain).connect(ctx.destination);
      osc.start(ctx.currentTime + at);
      osc.stop(ctx.currentTime + at + 0.18);
    });
    setTimeout(() => void ctx.close(), 800);
  } catch {
    // sound is a nice-to-have
  }
}

const SOUND_KEY = "kb-alert-sound";

interface LateProps {
  holds: LiveHold[];
  offers: Offer[];
  names: Map<string, string>;
  guests: Guest[];
  wedding: string;
}

function LateGuests({ holds, offers, names, guests, wedding }: LateProps) {
  const { t } = useLang();
  const byId = useMemo(() => new Map(guests.map((g): [string, Guest] => [g.id, g])), [guests]);
  // Few guests read email at a wedding: the same question, ready to send on WhatsApp, in the guest's language.
  const whatsapp = (h: LiveHold): string | null => {
    const g = byId.get(h.guestId);
    if (!g) return null;
    const text = translate(g.lang === "hi" ? "hi" : "en", "wa.holdAsk", {
      name: firstName(g.lang === "hi" ? g.nameHi || g.name : g.name), n: tableNumber(h.tableId), wedding,
      link: `${window.location.origin}/g/${g.token}`,
    });
    return `https://wa.me/?text=${encodeURIComponent(text)}`;
  };
  if (!holds.length && !offers.length) {
    return <EmptyState icon="🪑" title={t("d.lateNone")}>{t("d.lateNoneBody")}</EmptyState>;
  }
  const who = (id: string) => names.get(id) ?? id;
  return (
    <div className="space-y-4">
      <ul className="divide-y divide-cream-dark">
        {holds.map((h) => {
          const chip = holdChip(h, t);
          return (
            <li key={h.guestId} className="flex animate-enter items-center justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="truncate font-medium">{who(h.guestId)}</p>
                <p className="text-sm text-gray-600">{t("common.tableN", { n: tableNumber(h.tableId) })}</p>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1">
                <Badge tone={chip.tone}>{chip.text}</Badge>
                {h.state === "asking" && whatsapp(h) && (
                  <a
                    href={whatsapp(h) ?? "#"} target="_blank" rel="noreferrer" title={t("d.whatsappHint", { name: who(h.guestId) })}
                    className="inline-flex min-h-8 items-center gap-1 rounded-lg bg-emerald-600 px-2.5 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    <MessageCircle className="h-3.5 w-3.5" aria-hidden /> {t("d.whatsapp")}
                    <span className="sr-only">: {t("d.whatsappHint", { name: who(h.guestId) })}</span>
                  </a>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {holds.some((h) => h.state === "released" && !h.backupTableId) && <p className="text-sm text-gray-600">{t("d.releasedNote")}</p>}
      {offers.length > 0 && (
        <div>
          <h3 className="mb-1 text-sm font-semibold text-gray-700">{t("d.offersTitle")}</h3>
          <ul className="space-y-2">
            {offers.map((o) => (
              <li key={o.id} className="animate-enter rounded-xl bg-emerald-50 p-2.5 text-sm">
                <p className="font-semibold">{t("d.offerSeat", { n: tableNumber(o.tableId) })}</p>
                {o.acceptedBy
                  ? <p className="text-emerald-800">✅ {t("d.offerAccepted", { name: who(o.acceptedBy) })}</p>
                  : <p className="text-gray-700">{t(isOpenOffer(o) ? "d.offerTo" : "d.offerExpired", { names: o.offeredTo.map((g) => firstName(who(g))).join(", ") })}</p>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// ---------- rides, warnings ----------
function Departures({ rides, advice, failed }: { rides: Ride[] | undefined; advice: string[]; failed: boolean }) {
  const { t } = useLang();
  if (failed) return <EmptyState icon="🚗" title={t("d.ridesFailed")}>{t("d.ridesFailedBody")}</EmptyState>;
  if (!rides) return <Skeleton className="h-32" />;
  if (!rides.length) return <EmptyState icon="🚗" title={t("d.ridesNone")}>{t("d.ridesNoneBody")}</EmptyState>;
  const now = nowNightHour();
  const next = [...rides].sort((a, b) => nightHour(a.leaveAt) - nightHour(b.leaveAt)).filter((r) => nightHour(r.leaveAt) >= now - 0.25);
  return (
    <div className="space-y-2">
      {advice.map((a) => <p key={a} className="rounded-xl bg-amber-100 p-2.5 text-sm font-medium text-amber-900">🌫️ {a}</p>)}
      <ul className="divide-y divide-cream-dark">
        {(next.length ? next : rides).slice(0, 12).map((r) => (
          <li key={r.id} className="py-2">
            <div className="flex items-center justify-between gap-3">
              <p className="font-display text-lg font-semibold text-maroon">{clock(r.leaveAt)}</p>
              <p className="text-sm text-gray-700">{t("d.rideLine", { n: r.guests.length, gate: r.gateId, how: t(r.driverId ? "d.rideOwnCar" : "d.rideCab") })}</p>
            </div>
            <p className="text-sm text-gray-600">{t("d.rideArea", { area: r.area, dir: r.direction, km: Math.round(r.distanceKm) })}</p>
            {r.fogAdvice && <p className="mt-1 text-sm font-medium text-amber-800">🌫️ {r.fogAdvice}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Warnings({ scores }: { scores: Scores | undefined }) {
  const { t } = useLang();
  if (!scores) return <Skeleton className="h-24" />;
  const w = scores.weather;
  return (
    <div className="space-y-2">
      <p className="rounded-xl bg-cream p-2.5 text-sm font-medium">
        {t("d.weatherNow", { temp: Math.round(w.t), wind: Math.round(w.wind), vis: w.vis >= 1000 ? `${(w.vis / 1000).toFixed(1)} km` : `${Math.round(w.vis)} m` })}
      </p>
      {scores.warnings.length === 0 && <EmptyState icon="✅" title={t("d.warningsNone")} />}
      {scores.warnings.map((warning, i) => (
        <p key={`${warning.code}-${i}`} role="alert" className={cn("rounded-xl p-2.5 text-sm font-medium", warning.code === "CO_RISK" ? "bg-red-100 text-red-900" : "bg-amber-100 text-amber-900")}>
          {warning.code === "CO_RISK" ? "☠️" : warning.code === "FOG" ? "🌫️" : warning.code === "HIGH_WIND" ? "💨" : "🔥"} {warning.message}
        </p>
      ))}
    </div>
  );
}

function LegendDot({ colour, dashed, children }: { colour: string; dashed?: boolean; children: ReactNode }) {
  return (
    <span className="flex items-center gap-1.5">
      <span aria-hidden className="h-3.5 w-3.5 rounded-full border-[3px]" style={{ borderColor: colour, borderStyle: dashed ? "dashed" : "solid" }} />
      {children}
    </span>
  );
}

// ---------- the page ----------
export default function Dashboard() {
  const { eventId = "" } = useParams();
  const qc = useQueryClient();
  const { t } = useLang();
  const [hour, setHour] = useState(currentScoreHour);
  const [tab, setTab] = useState<TabId>("alerts");
  const [qrOpen, setQrOpen] = useState(false);
  const [showLate, setShowLate] = useState(true);

  const event = useEvent(eventId);
  const guestsQuery = useGuests(eventId);
  const planQuery = usePlan(eventId);
  const { data: scores } = useScores(eventId, hour);
  const rides = useRides(eventId);
  const alertsQuery = useAlerts(eventId);
  const checkins = useCheckins(eventId);
  const holdsQuery = useHolds(eventId);
  const replan = useReplan(eventId);
  const simulate = useSimulateArrivals(eventId);
  const checkNow = useCheckNow(eventId);

  // Seats change during the night (swaps, standby, backup seats): keep the guest list and the clock fresh.
  useEffect(() => {
    const timer = setInterval(() => {
      setHour(currentScoreHour());
      void qc.invalidateQueries({ queryKey: ["guests", eventId] });
      void qc.invalidateQueries({ queryKey: ["event", eventId] });
    }, 15_000);
    return () => clearInterval(timer);
  }, [qc, eventId]);

  const guests = guestsQuery.data;
  const plan = planQuery.data;
  const holds = holdsQuery.data?.holds ?? [];
  const offers = holdsQuery.data?.offers ?? [];
  const alerts = alertsQuery.data ?? [];
  const openAlerts = alerts.filter((a) => a.status === "open");

  const names = useMemo(() => new Map((guests ?? []).map((g): [string, string] => [g.id, g.name])), [guests]);

  // Tonight's seats: the guest's live table wins over the plan (it includes swaps and backup seats).
  const livePlan = useMemo<Plan | null>(() => {
    if (!guests) return null;
    const assign: Record<string, string> = {};
    for (const g of guests) {
      if (g.rsvp === "no" || g.status === "released" || g.status === "no_show") continue;
      const table = g.tableId ?? plan?.assign[g.id];
      if (table) assign[g.id] = table;
    }
    return Object.keys(assign).length ? { ...(plan ?? EMPTY_PLAN), assign } : null;
  }, [guests, plan]);

  const marks = useMemo<TableMarks>(() => {
    const held = new Map<string, number>();
    const released = new Map<string, number>();
    for (const h of holds) {
      if (HOLD_OPEN.has(h.state)) held.set(h.tableId, (held.get(h.tableId) ?? 0) + 1);
      else if (h.state === "released" && !h.backupTableId) released.set(h.tableId, (released.get(h.tableId) ?? 0) + 1);
    }
    return {
      alert: new Set(openAlerts.map((a) => a.tableId)), held, released,
      offered: new Set(offers.filter(isOpenOffer).map((o) => o.tableId)),
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [holdsQuery.data, alertsQuery.data]);

  const lateIds = useMemo(() => {
    const coming = (guests ?? []).filter((g: Guest) => g.rsvp !== "no" && g.status !== "arrived" && g.status !== "released" && g.status !== "no_show");
    const arrived = (guests ?? []).some((g) => g.status === "arrived");
    return arrived && coming.length <= 60 ? coming.map((g) => g.id) : [];
  }, [guests]);

  // What changed since the last refresh: a new alert chimes, a late guest's answer shows as a notice.
  const [sound, setSound] = useState(() => {
    try { return localStorage.getItem(SOUND_KEY) !== "off"; } catch { return true; }
  });
  const seenAlerts = useRef<Set<string> | null>(null);
  const seenHolds = useRef<Map<string, string> | null>(null);
  useEffect(() => {
    if (!alertsQuery.data) return;
    const now = new Set(openAlerts.map((a) => a.tableId));
    const fresh = seenAlerts.current ? [...now].filter((id) => !seenAlerts.current?.has(id)) : [];
    seenAlerts.current = now;
    if (!fresh.length) return;
    for (const id of fresh) {
      const a = openAlerts.find((x) => x.tableId === id);
      const counts = a ? [a.counts.cold && `🥶 ${a.counts.cold}`, a.counts.loud && `🔊 ${a.counts.loud}`, a.counts.access && `♿ ${a.counts.access}`].filter(Boolean).join("  ") : "";
      toast.warning(t("d.newAlert", { n: tableNumber(id) }), { description: counts || undefined, duration: 8000 });
    }
    if (sound) chime();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alertsQuery.data]);
  useEffect(() => {
    if (!holdsQuery.data) return;
    const now = new Map(holds.map((h): [string, string] => [h.guestId, h.state]));
    const before = seenHolds.current;
    seenHolds.current = now;
    if (!before) return;
    for (const h of holds) {
      if (before.get(h.guestId) !== "asking" || h.state === "asking") continue;
      const name = names.get(h.guestId) ?? h.guestId;
      if (h.state === "waiting_eta") toast.info(t("d.holdComing", { name, time: isoClock(h.until) }));
      else if (h.state === "released") toast.info(t("d.holdReleased", { name }));
      else if (h.state === "arrived") toast.success(t("d.holdArrived", { name }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [holdsQuery.data]);
  const toggleSound = () => {
    const next = !sound;
    setSound(next);
    try { localStorage.setItem(SOUND_KEY, next ? "on" : "off"); } catch { /* private browsing */ }
    if (next) chime();
  };

  const venue = event.data?.venue;
  if (!event.data || !venue) {
    if (event.isError) {
      return (
        <div className="m-4 rounded-2xl bg-white p-6 text-center shadow-sm">
          <p className="mb-3 text-red-700">{t("d.loadFailed", { msg: event.error.message })}</p>
          <Button variant="secondary" onClick={() => void event.refetch()}>{t("common.tryAgain")}</Button>
        </div>
      );
    }
    return (
      <div className="space-y-4 p-4" role="status" aria-label={t("d.loading")}>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-24" />)}</div>
        <Skeleton className="h-[520px]" />
      </div>
    );
  }

  const ev = event.data;
  const seatsOnHold = holds.filter((h) => HOLD_OPEN.has(h.state)).length;
  const now = nowNightHour();
  const leavingSoon = (rides.data?.rides ?? []).filter((r) => { const h = nightHour(r.leaveAt); return h >= now && h < now + 1; }).length;
  const busyPlanning = replan.isPending || isSolving(plan);
  const sharmaJi = guests?.find((g) => g.id === "g020") ?? guests?.find((g) => /sharma ji/i.test(g.name));
  const demoTable = venue.tables.find((t) => t.id === "T14") ?? venue.tables[0];

  const startReplan = () =>
    replan.mutate("pending guest changes", {
      onSuccess: () => toast.success(t("d.replanStarted")),
      onError: (err) => toast.error(err.message),
    });

  const tabDefs: { id: TabId; label: Key; count?: number }[] = [
    { id: "alerts", label: "d.tabAlerts", count: openAlerts.length },
    { id: "late", label: "d.tabLate", count: seatsOnHold },
    { id: "arrivals", label: "d.tabArrivals" },
    { id: "rides", label: "d.tabRides" },
    { id: "warnings", label: "d.tabWarnings", count: scores?.warnings.length },
  ];
  const tabs = tabDefs.map((tab) => ({ ...tab, label: t(tab.label) }));
  const openOffers = offers.filter(isOpenOffer).length;

  return (
    <div className="space-y-4 p-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <ArrivedCard
          arrived={checkins.data?.arrived} expected={checkins.data?.expected} label={t("d.statArrived")}
          note={checkins.data ? t("d.statToCome", { n: Math.max(0, checkins.data.expected - checkins.data.arrived) }) : undefined}
        />
        <Stat label={t("d.statHold")} value={seatsOnHold} tone={seatsOnHold ? "warn" : "neutral"} delta={openOffers ? t("d.statHoldOffer", { n: openOffers }) : t("d.statHoldFor")} />
        <Stat
          className={openAlerts.length ? "bg-red-50 ring-2 ring-red-300" : undefined}
          label={t("d.statAlerts")} value={openAlerts.length} tone={openAlerts.length ? "bad" : "good"}
          delta={openAlerts.length ? t("common.tableN", { n: openAlerts.map((a) => tableNumber(a.tableId)).slice(0, 4).join(", ") }) : t("d.statAlertsNone")}
          action={(
            <button
              type="button" aria-pressed={sound} onClick={toggleSound} title={t(sound ? "d.soundOn" : "d.soundOff")} aria-label={t(sound ? "d.soundOn" : "d.soundOff")}
              className={cn("flex h-9 w-9 shrink-0 items-center justify-center rounded-lg", sound ? "bg-maroon text-white" : "bg-gray-200 text-gray-600")}
            >
              {sound ? <Bell className="h-4 w-4" aria-hidden /> : <BellOff className="h-4 w-4" aria-hidden />}
            </button>
          )}
        />
        <Stat label={t("d.statRides")} value={rides.isError ? "–" : leavingSoon} delta={rides.data?.advice.length ? `🌫️ ${t("d.statFog")}` : undefined} />
        <Stat
          label={t("d.statPending")} value={ev.pendingChanges ?? 0} tone={ev.pendingChanges ? "warn" : "neutral"}
          action={<Button size="sm" variant="secondary" disabled={busyPlanning || !plan || !ev.pendingChanges} loading={busyPlanning} onClick={startReplan}>{t("d.replan")}</Button>}
        />
      </div>

      {ev.demoMode && (
        <Card className="bg-white/60 shadow-none ring-1 ring-maroon/15" padded>
          <div className="flex flex-wrap items-center gap-2">
            <p className="mr-2 text-sm font-semibold text-gray-700" title={t("d.demoHint")}>{t("d.demoTitle")}</p>
            <Button
              size="sm" variant="secondary" loading={simulate.isPending}
              onClick={() => simulate.mutate(undefined, {
                onSuccess: (r) => toast.success(r.late?.length ? t("d.simulatedLate", { n: r.arrived, late: r.late.length }) : t("d.simulated", { n: r.arrived })),
                onError: (err) => toast.error(err.message),
              })}
            >
              {t("d.simulate")}
            </Button>
            <Button
              size="sm" variant="secondary" loading={checkNow.isPending}
              onClick={() => checkNow.mutate(undefined, {
                onSuccess: (r) => { setTab("late"); toast.success(r.started ? t("d.askedLate", { n: r.started }) : t("d.nobodyNew")); },
                onError: (err) => toast.error(err.message),
              })}
            >
              {t("d.checkNow")}
            </Button>
            {sharmaJi && (
              <a href={`/g/${sharmaJi.token}`} target="_blank" rel="noreferrer" className="inline-flex min-h-8 items-center gap-1 rounded-lg px-2 text-sm font-semibold text-maroon underline">
                {t("d.openGuest")} <ExternalLink className="h-3.5 w-3.5" aria-hidden />
              </a>
            )}
            {demoTable && (
              <a href={`/t/${eventId}/${demoTable.id}`} target="_blank" rel="noreferrer" className="inline-flex min-h-8 items-center gap-1 rounded-lg px-2 text-sm font-semibold text-maroon underline">
                {t("d.openTable", { n: tableNumber(demoTable.id) })} <ExternalLink className="h-3.5 w-3.5" aria-hidden />
              </a>
            )}
            {USE_MOCKS && (
              <Button
                size="sm" variant="ghost" className="ml-auto"
                onClick={() => void import("@/mocks/live").then((m) => { m.resetLiveMock(); window.location.reload(); })}
              >
                {t("d.reset")}
              </Button>
            )}
          </div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_440px]">
        <Card
          className="min-w-0" title={t("d.floorPlan", { time: clock(`${String(hour % 24).padStart(2, "0")}:00`) })}
          action={<Button size="sm" variant="secondary" onClick={() => setQrOpen(true)}><QrCode className="h-4 w-4" aria-hidden /> {t("d.printQr")}</Button>}
        >
          <FloorPlanCanvas venue={venue} scores={scores} view="warmth" highlightTableIds={[...marks.alert]} height={620} onTableClick={(id) => { if (marks.alert.has(id)) setTab("alerts"); }}>
            {livePlan && <GuestLayer guests={guests ?? []} plan={livePlan} tables={venue.tables} highlightGuestIds={showLate && lateIds.length ? lateIds : undefined} />}
            <LiveLayer tables={venue.tables} marks={marks} />
          </FloorPlanCanvas>
          {!livePlan && guests && (
            <p className="mt-2 rounded-xl bg-amber-50 p-3 text-amber-900">
              {t("d.noPlan")} <Link to={`/events/${eventId}/plan`} className="font-semibold underline">{t("d.noPlanLink")}</Link> {t("d.noPlanAfter")}
            </p>
          )}
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-gray-700">
            <LegendDot colour={LIVE_COLOURS.alert}>{t("d.legendAlert")}</LegendDot>
            <LegendDot colour={LIVE_COLOURS.held}>{t("d.legendHeld")}</LegendDot>
            <LegendDot colour={LIVE_COLOURS.released} dashed>{t("d.legendReleased")}</LegendDot>
            <LegendDot colour={LIVE_COLOURS.offered}>{t("d.legendOffered")}</LegendDot>
            <span className="flex items-center gap-1.5">
              <span aria-hidden className="h-3 w-16 rounded-full" style={{ background: "linear-gradient(90deg,#3B82F6,#A9C9F7,#F6E7A1,#FACC15,#F97316)" }} /> {t("d.legendWarmth")}
            </span>
            {lateIds.length > 0 && (
              <label className="ml-auto flex items-center gap-1.5">
                <input type="checkbox" checked={showLate} onChange={(e) => setShowLate(e.target.checked)} /> {t("d.legendLate", { n: lateIds.length })}
              </label>
            )}
          </div>
        </Card>

        <Card className="min-w-0 self-start">
          <Tabs tabs={tabs} value={tab} onChange={setTab} aria-label={t("d.tabsLabel")} className="mb-3" />
          <div role="tabpanel" aria-label={tabs.find((x) => x.id === tab)?.label} className="max-h-[640px] overflow-y-auto pr-1">
            {tab === "alerts" && (
              alertsQuery.isPending ? <Skeleton className="h-32" />
                : alertsQuery.isError ? <p className="text-red-700">{t("d.alertsFailed", { msg: alertsQuery.error.message })}</p>
                  : alerts.length === 0 ? <EmptyState icon="😌" title={t("d.alertsNone")}>{t("d.alertsNoneBody")}</EmptyState>
                    : <ul className="space-y-3">{[...openAlerts, ...alerts.filter((a) => a.status !== "open")].map((a) => <AlertCard key={a.tableId} alert={a} eventId={eventId} names={names} />)}</ul>
            )}
            {tab === "late" && (holdsQuery.isPending ? <Skeleton className="h-32" /> : <LateGuests holds={holds} offers={offers} names={names} guests={guests ?? []} wedding={ev.name} />)}
            {tab === "arrivals" && (
              !checkins.data ? <Skeleton className="h-32" />
                : checkins.data.recent.length === 0 ? <EmptyState icon="🚪" title={t("d.arrivalsNone")}>{t("d.arrivalsNoneBody")}</EmptyState>
                  : (
                    <ul className="divide-y divide-cream-dark">
                      {checkins.data.recent.map((c) => (
                        <li key={c.guestId} className="flex items-center justify-between gap-3 py-2">
                          <span className="truncate font-medium">{c.name}</span>
                          <span className="shrink-0 text-sm text-gray-600">{isoClock(c.at)}</span>
                        </li>
                      ))}
                    </ul>
                  )
            )}
            {tab === "rides" && <Departures rides={rides.data?.rides} advice={rides.data?.advice ?? []} failed={rides.isError} />}
            {tab === "warnings" && <Warnings scores={scores} />}
          </div>
        </Card>
      </div>

      <QrCardsDialog open={qrOpen} onClose={() => setQrOpen(false)} eventId={eventId} eventName={ev.name} tables={venue.tables} />
    </div>
  );
}
