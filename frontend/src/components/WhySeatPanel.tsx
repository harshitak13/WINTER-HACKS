import { useEffect } from "react";
import { NEEDS, leavingLabel, useGuests } from "@/api/guests";
import { usePlan } from "@/api/plan";
import { useScores } from "@/api/venue";

interface Props {
  eventId: string;
  guestId: string;
  onClose: () => void;
  /** Hour of the time slider, 18..26. */
  hour?: number;
}

function hourLabel(hour: number): string {
  const h = hour % 24;
  return `${h % 12 || 12} ${h < 12 ? "AM" : "PM"}`;
}

function Score({ icon, label, value, good }: { icon: string; label: string; value: string; good: boolean }) {
  return (
    <div className={`rounded-xl p-3 text-center ${good ? "bg-green-50" : "bg-orange-50"}`}>
      <div aria-hidden>{icon}</div>
      <div className="text-lg font-bold">{value}</div>
      <div className="text-xs text-gray-700">{label}</div>
    </div>
  );
}

/** "Why this seat?" side panel. Opened from C's floor plan. */
export function WhySeatPanel({ eventId, guestId, onClose, hour = 21 }: Props) {
  const { data: guests, isPending, isError } = useGuests(eventId);
  const { data: plan } = usePlan(eventId);
  const { data: scores } = useScores(eventId, hour);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const guest = guests?.find((g) => g.id === guestId);
  const tableId = guest ? (plan?.assign[guest.id] ?? guest.tableId) : null;
  const score = tableId ? scores?.tables[tableId] : undefined;
  const reasons = plan?.reasons[guestId] ?? [];
  const explanation = plan?.explanations[guestId];
  const family = guest
    ? (guests ?? []).filter((g) => g.familyId === guest.familyId && g.id !== guest.id && tableId && (plan?.assign[g.id] ?? g.tableId) === tableId)
    : [];

  return (
    <aside role="dialog" aria-label="Why this seat" className="fixed inset-y-0 right-0 z-40 w-full max-w-sm overflow-y-auto bg-white p-5 shadow-2xl">
      <button type="button" onClick={onClose} aria-label="Close" className="float-right rounded-lg px-3 py-2 text-xl text-gray-600 hover:bg-black/5">
        ✕
      </button>
      {isPending && <p className="animate-pulse text-gray-600">Loading…</p>}
      {(isError || (guests && !guest)) && <p className="text-red-700">This guest could not be loaded.</p>}
      {guest && (
        <div className="space-y-5">
          <header>
            <h2 className="text-xl font-bold text-maroon">{guest.name}</h2>
            <p lang="hi" className="text-gray-700">{guest.nameHi}</p>
            <p className="mt-1 text-sm text-gray-700">
              {guest.age} years · <span className={guest.side === "bride" ? "text-bride" : "text-groom"}>{guest.side}'s side</span> · leaves:{" "}
              {leavingLabel(guest.leaving).toLowerCase()}
            </p>
            <div className="mt-2 flex flex-wrap gap-1">
              {NEEDS.filter((n) => guest.needs.includes(n.id)).map((n) => (
                <span key={n.id} className="rounded-full bg-gray-100 px-2 py-1 text-xs">{n.icon} {n.label}</span>
              ))}
              {guest.vipLock && <span className="rounded-full bg-amber-100 px-2 py-1 text-xs">👑 VIP</span>}
            </div>
          </header>

          {tableId ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-xl bg-maroon px-4 py-2 text-2xl font-bold text-white">{tableId}</span>
                {plan?.moved.includes(guest.id) && (
                  <span className="rounded-full bg-marigold px-3 py-1 text-sm font-semibold text-gray-900">moved in last re-plan</span>
                )}
              </div>
              <blockquote className="border-l-4 border-marigold pl-4 text-xl leading-relaxed">
                {explanation ? `“${explanation}”` : <span className="text-base text-gray-600">No explanation for this guest. The facts are below.</span>}
              </blockquote>
              {score && (
                <div>
                  <h3 className="mb-2 text-sm font-semibold">At {hourLabel(hour)}</h3>
                  <div className="grid grid-cols-3 gap-2">
                    <Score icon="🔥" label="feels like" value={`${score.warmth.toFixed(1)}°C`} good={score.warmth >= 10} />
                    <Score icon="🔊" label="noise" value={`${Math.round(score.noise)} dB`} good={score.noise <= 80} />
                    <Score icon="💨" label="smoke" value={`${Math.round(score.smoke * 100)}%`} good={score.smoke < 0.3} />
                  </div>
                </div>
              )}
              {reasons.length > 0 && (
                <div>
                  <h3 className="mb-1 text-sm font-semibold">Why this table</h3>
                  <ul className="list-disc space-y-1 pl-5 text-sm">{reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                </div>
              )}
              <div>
                <h3 className="mb-1 text-sm font-semibold">Family at this table</h3>
                <p className="text-sm">{family.length ? family.map((g) => `${g.name}, ${g.age}`).join(" · ") : "None"}</p>
              </div>
            </>
          ) : (
            <p className="rounded-xl bg-gray-100 p-4">No table yet. Press Solve to make a plan.</p>
          )}
        </div>
      )}
    </aside>
  );
}

export default WhySeatPanel;
