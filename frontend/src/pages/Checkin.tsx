// The usher's page at the gate (Person D). Coordinator login.
// Scan the guest's QR (their guest-page link), or search the name and tap "Check in".
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { Camera, CameraOff, Search } from "lucide-react";
import { toast } from "sonner";
import { ApiError } from "@/api/client";
import { useGuests } from "@/api/guests";
import { useCheckin, useCheckins, type CheckinResult } from "@/api/live";
import { useEvent } from "@/api/venue";
import { Badge, Button, Input, Skeleton, cn } from "@/components/ui";
import { useLang } from "@/i18n";
import { LanguageSwitch } from "@/i18n/LanguageSwitch";
import { tableNumber, tokenFromScan } from "@/lib/format";
import { landmarkText } from "@/lib/venue";
import type { Venue } from "@/types";

const SCANNER_ID = "kb-qr-reader";
const SAME_CODE_PAUSE_MS = 4000;
const MAX_ROWS = 30;

/** A short beep and a buzz, so the usher does not have to look at the screen. */
function signal(ok: boolean) {
  navigator.vibrate?.(ok ? 120 : [80, 60, 80]);
  try {
    const Audio = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Audio) return;
    const ctx = new Audio();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.frequency.value = ok ? 880 : 220;
    gain.gain.setValueAtTime(0.15, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.25);
    osc.onended = () => void ctx.close();
  } catch {
    // sound is a nice-to-have
  }
}

interface Scanner {
  stop: () => Promise<void>;
  clear: () => void;
}

function ResultCard({ result, venue }: { result: CheckinResult; venue?: Venue }) {
  const { t, lang } = useLang();
  const { guest, seatChanged, table } = result;
  const backup = !!seatChanged;
  const seat = table?.id ?? guest.tableId;
  const spot = venue?.tables.find((tb) => tb.id === seat);
  const where = lang !== "en" && venue && spot ? landmarkText(spot, venue, t, table?.landmark) : undefined;
  return (
    <div role="status" key={guest.id} className={cn("animate-pop rounded-3xl p-5 text-center shadow-md", backup ? "bg-amber-400 text-gray-900" : seat ? "bg-emerald-600 text-white" : "bg-amber-400 text-gray-900")}>
      <p className="text-2xl font-bold">{backup || !seat ? "⚠️" : "✅"} {guest.name}</p>
      {seat ? (
        <>
          <p className="font-display text-5xl font-bold leading-tight">{t(backup ? "ci.backup" : "common.tableN", { n: tableNumber(seat) })}</p>
          {table?.landmark && <p className="text-xl">{where ?? table.landmark}</p>}
        </>
      ) : (
        <p className="text-xl font-semibold">{t("ci.noSeat")}</p>
      )}
      {guest.needs.includes("wheelchair") && <p className="mt-2 text-lg font-semibold">♿ {t("ci.wheelchair")}</p>}
    </div>
  );
}

export default function Checkin() {
  const { eventId = "" } = useParams();
  const event = useEvent(eventId);
  const guests = useGuests(eventId);
  const counts = useCheckins(eventId);
  const checkin = useCheckin();
  const { t } = useLang();
  const [result, setResult] = useState<CheckinResult | null>(null);
  const [q, setQ] = useState("");
  const [scanning, setScanning] = useState(false);
  const scanner = useRef<Scanner | null>(null);
  const last = useRef({ token: "", at: 0 });

  const run = useCallback((token: string) => {
    checkin.mutate(token, {
      onSuccess: (r) => {
        setResult(r);
        signal(true);
      },
      onError: (err) => {
        signal(false);
        toast.error(err instanceof ApiError && err.status === 404 ? t("ci.notOnList") : err.message);
      },
    });
  }, [checkin, t]);

  const onScan = useCallback((text: string) => {
    const token = tokenFromScan(text);
    const now = Date.now();
    if (!token) {
      if (now - last.current.at > SAME_CODE_PAUSE_MS) toast.error(t("ci.notGuestQr"));
      last.current = { token: "", at: now };
      return;
    }
    // The camera sees the same code many times a second.
    if (token === last.current.token && now - last.current.at < SAME_CODE_PAUSE_MS) return;
    last.current = { token, at: now };
    run(token);
  }, [run, t]);
  const onScanRef = useRef(onScan);
  onScanRef.current = onScan;

  const stopCamera = useCallback(async () => {
    const s = scanner.current;
    scanner.current = null;
    setScanning(false);
    try {
      await s?.stop();
      s?.clear();
    } catch {
      // already stopped
    }
  }, []);

  const startCamera = async () => {
    setScanning(true);
    try {
      const { Html5Qrcode } = await import("html5-qrcode");
      const reader = new Html5Qrcode(SCANNER_ID);
      scanner.current = reader;
      await reader.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: (w: number, h: number) => { const side = Math.floor(Math.min(w, h) * 0.75); return { width: side, height: side }; } },
        (text: string) => onScanRef.current(text),
        () => undefined, // "no QR in this frame" is not an error
      );
    } catch {
      scanner.current = null;
      setScanning(false);
      toast.error(t("ci.cameraFailed"));
    }
  };

  useEffect(() => () => void stopCamera(), [stopCamera]);

  const rows = useMemo(() => {
    const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return [];
    return (guests.data ?? [])
      .filter((g) => {
        const text = `${g.name} ${g.nameHi} ${g.familyId} ${g.id}`.toLowerCase();
        return words.every((w) => text.includes(w));
      })
      .slice(0, MAX_ROWS);
  }, [q, guests.data]);

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col gap-4 px-4 pb-10 pt-4">
      <header className="flex items-end justify-between gap-3">
        <div className="min-w-0">
          <p className="font-display text-lg font-semibold text-maroon"><span aria-hidden>🪔</span> {t("ci.title")}</p>
          <p className="truncate text-gray-700">{event.data?.name ?? " "}</p>
        </div>
        <div className="text-right" aria-live="polite">
          <p className="font-display text-4xl font-bold leading-none text-maroon tabular-nums">
            {counts.data ? counts.data.arrived : "–"}
            <span className="text-xl font-medium text-gray-500"> / {counts.data?.expected ?? "–"}</span>
          </p>
          <p className="text-sm text-gray-600">{t("ci.arrived")}</p>
        </div>
      </header>

      <LanguageSwitch />

      {result && <ResultCard result={result} venue={event.data?.venue} />}

      <section className="rounded-3xl bg-white p-4 shadow-sm">
        <div id={SCANNER_ID} className={cn("overflow-hidden rounded-2xl bg-black", !scanning && "hidden")} />
        {!scanning && (
          <p className="mb-3 text-gray-700">{t("ci.askGuest")}</p>
        )}
        <Button size="xl" className="mt-1 w-full" variant={scanning ? "secondary" : "primary"} onClick={() => (scanning ? void stopCamera() : void startCamera())}>
          {scanning ? <CameraOff className="h-6 w-6" aria-hidden /> : <Camera className="h-6 w-6" aria-hidden />}
          {scanning ? t("ci.stop") : t("ci.scan")}
        </Button>
      </section>

      <section className="rounded-3xl bg-white p-4 shadow-sm">
        <h2 className="mb-2 text-lg font-semibold text-maroon">{t("ci.noPhone")}</h2>
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-5 w-5 -translate-y-1/2 text-gray-400" aria-hidden />
          <Input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("ci.searchPlaceholder")} aria-label={t("ci.searchLabel")} className="min-h-12 pl-10 text-lg" />
        </div>
        {guests.isPending && q && <Skeleton className="mt-3 h-14" />}
        {guests.isError && <p className="mt-3 text-red-700">{t("ci.listFailed")} <button type="button" className="font-semibold underline" onClick={() => void guests.refetch()}>{t("common.tryAgain")}</button></p>}
        {q.trim() && guests.data && rows.length === 0 && <p className="mt-3 text-gray-700">{t("ci.noMatch", { q: q.trim() })}</p>}
        <ul className="mt-3 divide-y divide-cream-dark">
          {rows.map((g) => {
            const here = g.status === "arrived";
            return (
              <li key={g.id} className="flex min-h-14 items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <p className="truncate text-lg font-semibold">{g.name}</p>
                  <p className="truncate text-sm text-gray-600">
                    {g.tableId ? t("common.tableN", { n: tableNumber(g.tableId) }) : g.status === "released" ? t("ci.seatReleased") : t("ci.noTableYet")}
                    {`, ${t(g.side === "bride" ? "ci.sideBride" : "ci.sideGroom")}`}{g.vipLock ? `, ${t("ci.vip")}` : ""}
                  </p>
                </div>
                {here ? <Badge tone="green">{t("ci.badgeArrived")}</Badge> : (
                  <Button size="lg" disabled={checkin.isPending} onClick={() => run(g.token)}>{t("ci.checkIn")}</Button>
                )}
              </li>
            );
          })}
        </ul>
        {rows.length === MAX_ROWS && <p className="mt-2 text-sm text-gray-600">{t("ci.showingFirst", { n: MAX_ROWS })}</p>}
      </section>
    </main>
  );
}
