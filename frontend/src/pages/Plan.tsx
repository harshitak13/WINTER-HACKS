import { useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import { LEAVING_OPTIONS, NEEDS, useGuests } from "@/api/guests";
import {
  isExplaining, isSolving, randomKnowsNobody, usePlan, usePreviousPlan, useReplan, useRsvp, useSolve,
} from "@/api/plan";
import type { SeatingPlan } from "@/api/plan";
import { useRules } from "@/api/rules";
import { useEvent, useScores } from "@/api/venue";
import { FloorPlanCanvas } from "@/components/floorplan/FloorPlanCanvas";
import { GuestLayer } from "@/components/floorplan/GuestLayer";
import { MovedHighlight } from "@/components/floorplan/MovedHighlight";
import { TimeSlider } from "@/components/floorplan/TimeSlider";
import { RulesChat } from "@/components/RulesChat";
import { WhySeatPanel } from "@/components/WhySeatPanel";
import type { Guest, Need, Scores, Table } from "@/types";

const FIELD = "rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm";
const PRIMARY = "rounded-lg bg-maroon px-5 py-2 font-semibold text-white disabled:opacity-50";
const SECONDARY = "rounded-lg border border-gray-300 bg-white px-4 py-2 font-semibold hover:bg-gray-50 disabled:opacity-50";
const CARD = "rounded-2xl bg-white p-4 shadow-sm";
const VIEWS = [["warmth", "🔥 Warmth"], ["noise", "🔊 Noise"], ["smoke", "💨 Smoke"], ["none", "Plain"]] as const;
type View = (typeof VIEWS)[number][0];
const TABS = [["metrics", "Results"], ["rules", "Rules"], ["rsvp", "Late RSVP"]] as const;
type Tab = (typeof TABS)[number][0];

const people = (n: number) => `${n} guest${n === 1 ? "" : "s"}`;

// ---------- progress ----------
function Progress({ plan, starting }: { plan: SeatingPlan | null | undefined; starting: boolean }) {
  const solving = starting || isSolving(plan);
  const explaining = !solving && isExplaining(plan);
  const [, tick] = useState(0);
  useEffect(() => {
    if (!solving) return;
    const timer = setInterval(() => tick((n) => n + 1), 500);
    return () => clearInterval(timer);
  }, [solving]);
  if (!solving && !explaining) return null;

  const elapsed = plan && isSolving(plan) ? Math.max(0, (Date.now() - Date.parse(plan.createdAt)) / 1000) : 0;
  // The server only says "solving"; on a full plan the first seconds go to weather and scores.
  const full = plan?.mode !== "replan";
  const steps = full ? ["Scores", "Solve", "Explain", "Done"] : ["Solve", "Explain", "Done"];
  const now = steps.indexOf(explaining ? "Explain" : full && elapsed < 4 ? "Scores" : "Solve");
  return (
    <div role="status" className="flex flex-wrap items-center gap-2 text-sm">
      {steps.map((s, i) => {
        const tone = i === now ? "animate-pulse bg-marigold text-gray-900" : i < now ? "bg-green-100 text-green-900" : "bg-gray-100 text-gray-600";
        return <span key={s} className={`rounded-full px-3 py-1 font-semibold ${tone}`}>{i < now && "✓ "}{s}</span>;
      })}
      {solving && <span className="tabular-nums text-gray-700">{Math.floor(elapsed)} s</span>}
    </div>
  );
}

// ---------- results tab ----------
function Metric({ icon, label, good, children }: { icon: string; label: string; good?: boolean; children: ReactNode }) {
  return (
    <div className={`rounded-2xl p-4 ${good ? "bg-green-50" : "bg-gray-50"}`}>
      <div className={`text-3xl font-bold tabular-nums ${good ? "text-green-800" : ""}`}>{children}</div>
      <div className="mt-1 text-sm text-gray-700">{icon} {label}</div>
    </div>
  );
}

function Metrics({ plan, baseline, feuds }: { plan: SeatingPlan; baseline: number; feuds: number }) {
  const { metrics: m } = plan;
  const extra = Object.entries(plan.extraChairs ?? {}).sort(([a], [b]) => a.localeCompare(b));
  const chairs = extra.reduce((sum, [, n]) => sum + n, 0);
  const better = baseline > m.knowsNobody;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3">
        <Metric icon="👥" label="Guests who know nobody at their table" good={m.knowsNobody === 0}>
          {better && <><s className="text-xl font-normal text-gray-600">{baseline}</s>{" → "}</>}
          {m.knowsNobody}
        </Metric>
        <Metric icon="🔥" label="Elders & infants in the warmest seats">{Math.round(m.warmSeatsToPriorityPct)}%</Metric>
        <Metric icon="⚔️" label="Feuds apart and out of sight" good={feuds > 0 && m.feudsSeparated >= feuds}>
          {m.feudsSeparated}{feuds > 0 && ` / ${feuds}`}
        </Metric>
        <Metric icon="⏱️" label="Solved in">{Math.round(m.solveSeconds)} s</Metric>
      </div>
      {better && <p className="text-xs text-gray-700">Crossed out: the average if seats were handed out at random.</p>}
      {plan.relaxed && (
        <p className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
          ⚠️ Not every wish could be met, so this plan skips the preferences. Feuds, wheelchair spaces and fire safety still hold.
        </p>
      )}
      {chairs > 0 && (
        <p className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
          🪑 More guests than seats. Add {chairs} chair{chairs === 1 ? "" : "s"}: {extra.map(([t, n]) => (n > 1 ? `${t} (${n})` : t)).join(", ")}
        </p>
      )}
    </div>
  );
}

// ---------- one table ----------
interface TableCardProps {
  table: Table;
  guests: Guest[];
  plan: SeatingPlan | null;
  scores?: Scores;
  onGuest: (id: string) => void;
  onClose: () => void;
}

function TableCard({ table, guests, plan, scores, onGuest, onClose }: TableCardProps) {
  const here = guests.filter((g) => plan?.assign[g.id] === table.id).sort((a, b) => a.familyId.localeCompare(b.familyId));
  const score = scores?.tables[table.id];
  const kind = table.buffer ? " · backup table" : table.singles ? " · singles table" : table.locked ? " · VIP table" : "";
  return (
    <section className={CARD} aria-label={`Table ${table.id}`}>
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold text-maroon">
          {table.id} <span className="text-sm font-normal text-gray-700">{people(here.length)}, {table.seats} seats{kind}</span>
        </h2>
        <button type="button" onClick={onClose} aria-label="Close table" className="rounded-lg px-3 py-1 text-gray-600 hover:bg-black/5">✕</button>
      </div>
      {score && (
        <p className="mt-1 text-sm">🔥 {score.warmth.toFixed(1)}°C · 🔊 {Math.round(score.noise)} dB · 💨 {Math.round(score.smoke * 100)}% smoke</p>
      )}
      <ul className="mt-2 max-h-56 overflow-y-auto">
        {here.map((g) => (
          <li key={g.id}>
            <button type="button" onClick={() => onGuest(g.id)} className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-gray-100">
              <span aria-hidden className={`h-2.5 w-2.5 shrink-0 rounded-full ${g.side === "bride" ? "bg-bride" : "bg-groom"}`} />
              <span className="min-w-0 flex-1 truncate">{g.name}, {g.age}</span>
              <span>{NEEDS.filter((n) => g.needs.includes(n.id)).map((n) => n.icon).join("")}{g.vipLock && "👑"}</span>
            </button>
          </li>
        ))}
        {!here.length && <li className="py-2 text-sm text-gray-700">{table.buffer ? "Kept free for latecomers." : "Nobody here."}</li>}
      </ul>
    </section>
  );
}

// ---------- late RSVP tab ----------
interface Row {
  key: number;
  name: string;
  age: string;
  needs: Need[];
}

interface LateRsvpProps {
  families: string[];
  busy: boolean;
  canPlan: boolean;
  /** Resolves to false when the request was refused, so the form keeps its content. */
  onSubmit: (guests: Partial<Guest>[]) => Promise<boolean>;
}

function LateRsvp({ families, busy, canPlan, onSubmit }: LateRsvpProps) {
  const nextKey = useRef(1);
  const blank = (name = ""): Row => ({ key: nextKey.current++, name, age: "", needs: [] });
  const [rows, setRows] = useState<Row[]>([{ key: 0, name: "", age: "", needs: [] }]);
  const [family, setFamily] = useState("");
  const [side, setSide] = useState<Guest["side"]>("bride");
  const [leaving, setLeaving] = useState("after_dinner");
  const [size, setSize] = useState("6");
  const change = (key: number, part: Partial<Row>) => setRows((all) => all.map((r) => (r.key === key ? { ...r, ...part } : r)));
  const named = rows.filter((r) => r.name.trim());

  const addFamily = () => {
    const total = Math.min(12, Math.max(1, Math.floor(Number(size)) || 1));
    const label = family.trim() || "Late family";
    setFamily(label);
    const missing = Math.max(0, total - named.length);
    setRows([...named, ...Array.from({ length: missing }, (_, i) => blank(`${label} guest ${named.length + i + 1}`))]);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const guests = named.map((r): Partial<Guest> => ({
      name: r.name.trim(), side, leaving, needs: r.needs,
      ...(r.age !== "" && { age: Number(r.age) }),
      ...(family.trim() && { familyId: family.trim() }),
    }));
    if (await onSubmit(guests)) {
      setRows([blank()]);
      setFamily("");
    }
  };

  return (
    <form onSubmit={(e) => void submit(e)} className="space-y-3 text-sm">
      <label className="block">Family
        <input className={`${FIELD} w-full`} list="late-families" value={family} onChange={(e) => setFamily(e.target.value)} placeholder="New name, or pick an existing family" />
      </label>
      <datalist id="late-families">{families.map((f) => <option key={f} value={f} />)}</datalist>
      <div className="grid grid-cols-2 gap-2">
        <label>Side
          <select className={`${FIELD} w-full`} value={side} onChange={(e) => setSide(e.target.value as Guest["side"])}>
            <option value="bride">Bride</option>
            <option value="groom">Groom</option>
          </select>
        </label>
        <label>Leaving
          <select className={`${FIELD} w-full`} value={leaving} onChange={(e) => setLeaving(e.target.value)}>
            {LEAVING_OPTIONS.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
          </select>
        </label>
      </div>
      <div className="flex items-center gap-2">
        <button type="button" onClick={addFamily} className={SECONDARY}>Add family of</button>
        <input type="number" min={1} max={12} aria-label="Family size" value={size} onChange={(e) => setSize(e.target.value)} className={`${FIELD} w-20`} />
      </div>
      <ul className="max-h-72 space-y-2 overflow-y-auto">
        {rows.map((r) => (
          <li key={r.key} className="space-y-1 rounded-xl bg-gray-50 p-2">
            <div className="flex gap-2">
              <input className={`${FIELD} min-w-0 flex-1`} aria-label="Name" placeholder="Name" value={r.name} onChange={(e) => change(r.key, { name: e.target.value })} />
              <input className={`${FIELD} w-20`} type="number" min={0} max={120} step={1} aria-label={`Age of ${r.name || "guest"}`} placeholder="Age" value={r.age} onChange={(e) => change(r.key, { age: e.target.value })} />
              {rows.length > 1 && (
                <button type="button" aria-label={`Remove ${r.name || "guest"}`} onClick={() => setRows((all) => all.filter((x) => x.key !== r.key))} className="px-2 text-gray-600">✕</button>
              )}
            </div>
            <div className="flex flex-wrap gap-1">
              {NEEDS.map((n) => {
                const on = r.needs.includes(n.id);
                return (
                  <button
                    key={n.id} type="button" title={n.label} aria-label={n.label} aria-pressed={on}
                    onClick={() => change(r.key, { needs: on ? r.needs.filter((x) => x !== n.id) : [...r.needs, n.id] })}
                    className={`rounded-full px-2 py-1 ${on ? "bg-marigold" : "bg-white opacity-60"}`}
                  >
                    {n.icon}
                  </button>
                );
              })}
            </div>
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => setRows((all) => [...all, blank()])} className="font-semibold text-maroon">+ Add another person</button>
      <button type="submit" disabled={busy || !named.length || !canPlan} className={`${PRIMARY} w-full`}>
        {busy ? "Planning…" : `Seat ${named.length ? people(named.length) : "late guests"}`}
      </button>
      {!canPlan && <p className="text-gray-700">Make a first plan with Solve, then add late guests here.</p>}
    </form>
  );
}

// ---------- page ----------
export default function Plan() {
  const { eventId = "" } = useParams();
  const qc = useQueryClient();
  const event = useEvent(eventId);
  const guestsQuery = useGuests(eventId);
  const { data: rules } = useRules(eventId);
  const [hour, setHour] = useState(22);
  const { data: scores } = useScores(eventId, hour);
  const [view, setView] = useState<View>("warmth");
  const [tab, setTab] = useState<Tab>("metrics");
  const [version, setVersion] = useState<number>();
  const [guestId, setGuestId] = useState<string | null>(null);
  const [tableId, setTableId] = useState<string | null>(null);
  const [showMoves, setShowMoves] = useState(true);
  const [waitingFor, setWaitingFor] = useState<number | null>(null);

  const latestQuery = usePlan(eventId);
  const latest = latestQuery.data;
  const picked = usePlan(eventId, version);
  const wanted = version ? picked.data : latest;
  const previous = usePreviousPlan(eventId, wanted?.version).data ?? null;
  // While solving, or after a failure, keep showing the last good plan.
  const shown = wanted?.status === "done" ? wanted : previous;

  const solve = useSolve(eventId);
  const replan = useReplan(eventId);
  const rsvp = useRsvp(eventId);
  const starting = solve.isPending || replan.isPending || rsvp.isPending;
  const busy = starting || isSolving(latest);

  // One message when the plan we asked for is finished.
  useEffect(() => {
    if (waitingFor === null || !latest || latest.version < waitingFor || latest.status === "solving") return;
    setWaitingFor(null);
    void qc.invalidateQueries({ queryKey: ["guests", eventId] });
    void qc.invalidateQueries({ queryKey: ["event", eventId] });
    if (latest.status === "failed") {
      toast.error(latest.error ?? "The plan could not be made");
    } else if (latest.mode === "replan") {
      setShowMoves(true);
      const n = latest.moved.length;
      toast.success(n === 0 ? "Re-planned: nobody had to move" : `${n <= 10 ? "Only " : ""}${people(n)} moved`);
    } else {
      toast.success(`${people(Object.keys(latest.assign).length)} seated`);
    }
  }, [waitingFor, latest, qc, eventId]);

  const start = async (run: () => Promise<{ planVersion: number }>): Promise<boolean> => {
    try {
      const { planVersion } = await run();
      setVersion(undefined);
      setWaitingFor(planVersion);
      return true;
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Could not start planning");
      return false;
    }
  };

  const venue = event.data?.venue;
  const guests = guestsQuery.data;
  const baseline = useMemo(() => (guests && venue ? randomKnowsNobody(guests, venue) : 0), [guests, venue]);
  const families = useMemo(() => [...new Set((guests ?? []).map((g) => g.familyId))].sort(), [guests]);

  if (!venue || !guests || latest === undefined) {
    if (event.isError || guestsQuery.isError || latestQuery.isError) {
      const retry = () => [event, guestsQuery, latestQuery].forEach((q) => void q.refetch());
      return (
        <div className={`${CARD} m-4 text-center`}>
          <p className="mb-3 text-red-700">This wedding could not be loaded.</p>
          <button type="button" className={SECONDARY} onClick={retry}>Try again</button>
        </div>
      );
    }
    return <div className="m-4 h-[600px] animate-pulse rounded-2xl bg-black/5" role="status" aria-label="Loading plan" />;
  }

  const pending = event.data?.pendingChanges ?? 0;
  const table = venue.tables.find((t) => t.id === tableId);
  const moves = shown?.mode === "replan" && shown.moved.length > 0;
  const unfinished = wanted && wanted.status !== "done" && !isSolving(wanted) ? wanted : null;
  return (
    <div className="space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy || !guests.length} onClick={() => void start(() => solve.mutateAsync())} className={`${PRIMARY} text-lg`}>
          {busy ? "Planning…" : latest ? "Solve again" : "Solve"}
        </button>
        <Progress plan={latest} starting={starting} />
        {latest && (
          <label className="ml-auto flex items-center gap-2 text-sm">Plan
            <select value={version ?? ""} onChange={(e) => setVersion(Number(e.target.value) || undefined)} className={FIELD}>
              <option value="">Latest (v{latest.version})</option>
              {Array.from({ length: latest.version - 1 }, (_, i) => latest.version - 1 - i).map((v) => <option key={v} value={v}>v{v}</option>)}
            </select>
          </label>
        )}
      </div>

      {pending > 0 && latest && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl bg-amber-50 p-3 text-amber-900">
          <span>Pending changes: {pending}</span>
          <button type="button" disabled={busy} onClick={() => void start(() => replan.mutateAsync("pending changes"))} className={SECONDARY}>Re-plan</button>
        </div>
      )}
      {unfinished && (
        <p role="alert" className="rounded-xl bg-red-50 p-3 text-red-800">
          Plan v{unfinished.version} was not finished: {unfinished.error ?? "it took too long"}.{shown && ` Showing v${shown.version} instead.`}
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className={`${CARD} min-w-0 space-y-3`}>
          <div className="flex flex-wrap items-center gap-3">
            <div role="group" aria-label="Colour tables by" className="flex flex-wrap gap-1">
              {VIEWS.map(([id, label]) => (
                <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)} className={`rounded-lg px-3 py-1.5 text-sm font-semibold ${view === id ? "bg-maroon text-white" : "bg-gray-100"}`}>{label}</button>
              ))}
            </div>
            {moves && (
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={showMoves} onChange={(e) => setShowMoves(e.target.checked)} /> Show who moved ({shown.moved.length})
              </label>
            )}
            <span className="ml-auto flex gap-3 text-xs">
              <span><span aria-hidden className="text-bride">●</span> Bride's side</span>
              <span><span aria-hidden className="text-groom">●</span> Groom's side</span>
            </span>
          </div>
          <FloorPlanCanvas
            venue={venue} scores={scores} view={view} selectedTableId={tableId ?? undefined} height={600}
            onTableClick={(id) => setTableId((old) => (old === id ? null : id))}
          >
            {shown && (
              <GuestLayer
                guests={guests} plan={shown} tables={venue.tables} onGuestClick={setGuestId}
                highlightGuestIds={moves && showMoves ? shown.moved : undefined}
              />
            )}
            {moves && showMoves && <MovedHighlight guests={guests} plan={shown} previous={previous} tables={venue.tables} />}
          </FloorPlanCanvas>
          <TimeSlider hour={hour} onChange={setHour} />
        </div>

        <div className="min-w-0 space-y-4">
          {table && (
            <TableCard table={table} guests={guests} plan={shown} scores={scores} onGuest={setGuestId} onClose={() => setTableId(null)} />
          )}
          <div className={CARD}>
            <div role="tablist" className="mb-4 flex gap-1 rounded-xl bg-gray-100 p-1">
              {TABS.map(([id, label]) => (
                <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={`flex-1 rounded-lg px-2 py-2 text-sm font-semibold ${tab === id ? "bg-white shadow-sm" : "text-gray-700"}`}>{label}</button>
              ))}
            </div>
            {tab === "rules" && <RulesChat eventId={eventId} />}
            {tab === "rsvp" && (
              <LateRsvp families={families} busy={busy} canPlan={!!shown} onSubmit={(late) => start(() => rsvp.mutateAsync(late))} />
            )}
            {tab === "metrics" && shown && (
              <Metrics plan={shown} baseline={baseline} feuds={(rules ?? []).filter((r) => r.kind === "apart").length} />
            )}
            {tab === "metrics" && !shown && guests.length > 0 && (
              <p className="text-gray-700">{busy ? "Making the first plan…" : `No plan yet. Press Solve to seat ${people(guests.length)}.`}</p>
            )}
            {tab === "metrics" && !guests.length && (
              <p className="text-gray-700">No guests yet. <Link to={`/events/${eventId}/guests`} className="font-semibold text-maroon underline">Add guests</Link> first.</p>
            )}
          </div>
        </div>
      </div>
      {guestId && <WhySeatPanel eventId={eventId} guestId={guestId} hour={hour} onClose={() => setGuestId(null)} />}
    </div>
  );
}
