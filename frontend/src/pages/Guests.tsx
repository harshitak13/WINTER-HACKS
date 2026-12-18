import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useParams } from "react-router-dom";
import { toast } from "sonner";
import {
  LEAVING_OPTIONS, NEEDS, leavingLabel, useBulkAddGuests, useCleanGuests, useDeleteGuest, useGuests, useLoadSample,
  usePatchGuest,
} from "@/api/guests";
import type { Guest, GuestStatus, Leaving, Need } from "@/types";

const INPUT = "rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm";
const PRIMARY = "rounded-lg bg-maroon px-4 py-2 font-semibold text-white disabled:opacity-50";
const SECONDARY = "rounded-lg border border-gray-300 bg-white px-4 py-2 font-semibold hover:bg-gray-50 disabled:opacity-50";
const REPLAN_FIELDS = ["leaving", "needs", "knows", "singlesOptIn"] as const;
const STATUSES: GuestStatus[] = ["expected", "arrived", "held", "released", "no_show"];

// ---------- small shared pieces ----------
function Overlay({ title, side, onClose, children }: { title: string; side?: boolean; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const box = side ? "ml-auto h-full w-full max-w-md" : "m-auto max-h-[90vh] w-full max-w-4xl rounded-2xl";
  return (
    <div className="fixed inset-0 z-40 !m-0 flex bg-black/40" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div role="dialog" aria-modal="true" aria-label={title} className={`overflow-y-auto bg-white p-5 shadow-2xl ${box}`}>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-xl font-bold text-maroon">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-lg px-3 py-2 text-xl text-gray-600 hover:bg-black/5">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** After dinner / After pheras / All night / a time. Calls onChange only with a complete value. */
function LeavingSelect({ value, onChange, label }: { value: Leaving; onChange: (v: Leaving) => void; label: string }) {
  const isTime = !LEAVING_OPTIONS.some((o) => o.id === value);
  const [picking, setPicking] = useState(false);
  const [time, setTime] = useState(isTime ? value : "22:30");
  useEffect(() => {
    if (isTime) setTime(value);
  }, [isTime, value]);
  const commit = () => {
    setPicking(false);
    if (time && time !== value) onChange(time);
  };
  return (
    <span className="inline-flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
      <select
        aria-label={label}
        value={picking || isTime ? "custom" : value}
        onChange={(e) => {
          if (e.target.value === "custom") setPicking(true);
          else {
            setPicking(false);
            onChange(e.target.value);
          }
        }}
        className="rounded-lg border border-gray-300 bg-white px-2 py-1 text-sm"
      >
        {LEAVING_OPTIONS.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
        <option value="custom">At a time…</option>
      </select>
      {(picking || isTime) && (
        <input
          type="time" aria-label={`${label}: time`} value={time} autoFocus={picking}
          onChange={(e) => setTime(e.target.value)} onBlur={commit}
          onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
          className="rounded-lg border border-gray-300 px-1 py-1 text-sm"
        />
      )}
    </span>
  );
}

function NeedChips({ needs }: { needs: Need[] }) {
  return (
    <span className="flex flex-wrap gap-1">
      {NEEDS.filter((n) => needs.includes(n.id)).map((n) => (
        <span key={n.id} className="whitespace-nowrap rounded-full bg-gray-100 px-2 py-0.5 text-xs">{n.icon} {n.label}</span>
      ))}
    </span>
  );
}

// ---------- edit drawer ----------
function KnowsPicker({ guest, all, value, onChange }: { guest: Guest; all: Guest[]; value: string[]; onChange: (v: string[]) => void }) {
  const [q, setQ] = useState("");
  const found = q.trim()
    ? all.filter((g) => g.familyId !== guest.familyId && !value.includes(g.id) && g.name.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 6)
    : [];
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-1">
        {value.map((id) => (
          <button key={id} type="button" title="Remove" onClick={() => onChange(value.filter((v) => v !== id))} className="rounded-full bg-gray-100 px-2 py-1 text-xs">
            {all.find((g) => g.id === id)?.name ?? id} ✕
          </button>
        ))}
      </div>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search guests to add…" aria-label="Search guests to add" className={`${INPUT} w-full`} />
      {found.map((g) => (
        <button key={g.id} type="button" onClick={() => { onChange([...value, g.id]); setQ(""); }} className="block w-full rounded-lg px-2 py-1 text-left text-sm hover:bg-gray-100">
          {g.name} <span className="text-gray-600">· {g.familyId} · {g.age}</span>
        </button>
      ))}
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="flex flex-col gap-1 text-sm font-medium">{label}{children}</label>;
}

function EditDrawer({ eventId, guest, all, onClose }: { eventId: string; guest: Guest; all: Guest[]; onClose: () => void }) {
  const [draft, setDraft] = useState(guest);
  const [confirming, setConfirming] = useState(false);
  const patch = usePatchGuest(eventId);
  const del = useDeleteGuest(eventId);
  const set = <K extends keyof Guest>(key: K, value: Guest[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const trait = (key: "city" | "work" | "college", value: string) => set("traits", { ...draft.traits, [key]: value || null });

  const submit = () => {
    const keys: (keyof Guest)[] = ["name", "nameHi", "familyId", "side", "age", "gender", "needs", "knows", "traits", "singlesOptIn",
      "vipLock", "expectedArrival", "leaving", "homeArea", "hasCar", "email", "lang", "rsvp"];
    const changed = keys.filter((k) => JSON.stringify(draft[k]) !== JSON.stringify(guest[k]));
    if (!changed.length) return onClose();
    const changes = Object.fromEntries(changed.map((k) => [k, draft[k]])) as Partial<Guest>;
    patch.mutate({ id: guest.id, changes }, {
      onSuccess: () => {
        const replan = REPLAN_FIELDS.some((k) => changed.includes(k));
        toast.success(replan ? `${draft.name} saved. Re-plan to apply.` : `${draft.name} saved`);
        onClose();
      },
      onError: (e) => toast.error(e.message),
    });
  };

  const text = `${INPUT} font-normal`;
  return (
    <Overlay title={guest.name} side onClose={onClose}>
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Name"><input required value={draft.name} onChange={(e) => set("name", e.target.value)} className={text} /></Field>
          <Field label="Name in Hindi"><input lang="hi" required value={draft.nameHi} onChange={(e) => set("nameHi", e.target.value)} className={text} /></Field>
          <Field label="Family"><input required value={draft.familyId} onChange={(e) => set("familyId", e.target.value)} className={text} /></Field>
          <Field label="Age"><input type="number" required min={0} max={120} value={Number.isNaN(draft.age) ? "" : draft.age} onChange={(e) => set("age", e.target.valueAsNumber)} className={text} /></Field>
          <Field label="Side">
            <select value={draft.side} onChange={(e) => set("side", e.target.value as Guest["side"])} className={text}>
              <option value="bride">Bride</option><option value="groom">Groom</option>
            </select>
          </Field>
          <Field label="Gender">
            <select value={draft.gender} onChange={(e) => set("gender", e.target.value as Guest["gender"])} className={text}>
              <option value="f">Female</option><option value="m">Male</option><option value="o">Other / not set</option>
            </select>
          </Field>
          <Field label="Expected arrival"><input type="time" required value={draft.expectedArrival} onChange={(e) => set("expectedArrival", e.target.value)} className={text} /></Field>
          <Field label="RSVP">
            <select value={draft.rsvp} onChange={(e) => set("rsvp", e.target.value as Guest["rsvp"])} className={text}>
              <option value="yes">Yes</option><option value="maybe">Maybe</option><option value="no">No</option>
            </select>
          </Field>
        </div>
        <div className="text-sm font-medium">Leaving<div className="mt-1 font-normal"><LeavingSelect label="Leaving" value={draft.leaving} onChange={(v) => set("leaving", v)} /></div></div>
        <fieldset>
          <legend className="mb-1 text-sm font-medium">Needs</legend>
          <div className="grid grid-cols-2 gap-1 text-sm">
            {NEEDS.map((n) => (
              <label key={n.id} className="flex items-center gap-2">
                <input type="checkbox" checked={draft.needs.includes(n.id)} onChange={(e) => set("needs", e.target.checked ? [...draft.needs, n.id] : draft.needs.filter((x) => x !== n.id))} />
                {n.icon} {n.label}
              </label>
            ))}
          </div>
        </fieldset>
        <div><div className="mb-1 text-sm font-medium">Knows (outside the family)</div><KnowsPicker guest={guest} all={all} value={draft.knows} onChange={(v) => set("knows", v)} /></div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="City"><input value={draft.traits.city ?? ""} onChange={(e) => trait("city", e.target.value)} className={text} /></Field>
          <Field label="Work"><input value={draft.traits.work ?? ""} onChange={(e) => trait("work", e.target.value)} className={text} /></Field>
          <Field label="College"><input value={draft.traits.college ?? ""} onChange={(e) => trait("college", e.target.value)} className={text} /></Field>
          <Field label="Home area"><input value={draft.homeArea ?? ""} onChange={(e) => set("homeArea", e.target.value || null)} className={text} /></Field>
          <Field label="Email"><input type="email" value={draft.email ?? ""} onChange={(e) => set("email", e.target.value || null)} className={text} /></Field>
          <Field label="Messages in">
            <select value={draft.lang} onChange={(e) => set("lang", e.target.value as Guest["lang"])} className={text}>
              <option value="hi">Hindi</option><option value="en">English</option>
            </select>
          </Field>
        </div>
        <div className="space-y-2 text-sm">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={draft.singlesOptIn} disabled={!(draft.age >= 18)} onChange={(e) => set("singlesOptIn", e.target.checked)} />
            Singles table <span className="text-gray-600">(only if the guest agreed)</span>
          </label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={draft.vipLock} onChange={(e) => set("vipLock", e.target.checked)} /> VIP: never give this seat away</label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={draft.hasCar} onChange={(e) => set("hasCar", e.target.checked)} /> Has a car</label>
        </div>
        <div className="flex items-center gap-2 border-t pt-4">
          <button type="submit" disabled={patch.isPending} className={PRIMARY}>{patch.isPending ? "Saving…" : "Save"}</button>
          <button
            type="button" disabled={del.isPending}
            onClick={() => {
              if (!confirming) return setConfirming(true);
              del.mutate(guest.id, { onSuccess: () => { toast.success(`${guest.name} removed`); onClose(); }, onError: (e) => toast.error(e.message) });
            }}
            className="ml-auto rounded-lg px-4 py-2 font-semibold text-red-700 hover:bg-red-50"
          >
            {confirming ? "Yes, remove this guest" : "Remove"}
          </button>
        </div>
      </form>
    </Overlay>
  );
}

// ---------- import dialog ----------
/** Small CSV reader: quotes, doubled quotes, commas and line breaks inside quotes, BOM. */
export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = [];
  let row: string[] = [], cell = "", quoted = false;
  const src = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (quoted) {
      if (c === '"' && src[i + 1] === '"') { cell += '"'; i++; }
      else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && src[i + 1] === "\n") i++;
      row.push(cell); rows.push(row); row = []; cell = "";
    } else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  const [header, ...body] = rows.filter((r) => r.some((x) => x.trim()));
  if (!header) return [];
  const keys = header.map((h) => h.trim().toLowerCase());
  return body.map((r) => Object.fromEntries(keys.map((k, i) => [k, (r[i] ?? "").trim()])));
}

export function csvToGuests(text: string): { guests: Partial<Guest>[]; warnings: string[] } {
  const warnings: string[] = [];
  const rows = parseCsv(text);
  if (rows.length && !("name" in rows[0])) return { guests: [], warnings: ["The first line must have a “name” column."] };
  const guests = rows.flatMap((r, i) => {
    const at = `Row ${i + 2}`;
    if (!r.name) { warnings.push(`${at}: no name, skipped`); return []; }
    const g: Partial<Guest> = { name: r.name };
    if (r.family) g.familyId = r.family;
    const side = r.side?.toLowerCase();
    if (side === "bride" || side === "groom") g.side = side;
    else if (side) warnings.push(`${at}: side “${r.side}” is not bride or groom`);
    if (r.age) {
      if (/^\d{1,3}$/.test(r.age) && Number(r.age) <= 120) g.age = Number(r.age);
      else warnings.push(`${at}: age “${r.age}” ignored`);
    }
    const needs = (r.needs ?? "").toLowerCase().split(/[;|,]/).map((n) => n.trim().replace(/\s+/g, "_")).filter(Boolean);
    g.needs = needs.filter((n): n is Need => NEEDS.some((x) => x.id === n));
    const unknown = needs.filter((n) => !NEEDS.some((x) => x.id === n));
    if (unknown.length) warnings.push(`${at}: unknown needs ignored: ${unknown.join(", ")}`);
    if (r.leaving) {
      const l = r.leaving.toLowerCase().replace(/\s+/g, "_");
      if (LEAVING_OPTIONS.some((o) => o.id === l) || /^([01]\d|2[0-3]):[0-5]\d$/.test(l)) g.leaving = l;
      else warnings.push(`${at}: leaving “${r.leaving}” ignored (use after dinner, after pheras, all night or 22:30)`);
    }
    if (r.homearea) g.homeArea = r.homearea;
    if (r.email) g.email = r.email;
    return [g];
  });
  return { guests, warnings };
}

type ImportTab = "paste" | "csv" | "sample";

function ImportDialog({ eventId, guestCount, onClose }: { eventId: string; guestCount: number; onClose: () => void }) {
  const [tab, setTab] = useState<ImportTab>("paste");
  const [text, setText] = useState("");
  const [rows, setRows] = useState<Partial<Guest>[] | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [defaultSide, setDefaultSide] = useState<"" | Guest["side"]>("");
  const clean = useCleanGuests(eventId);
  const bulk = useBulkAddGuests(eventId);
  const sample = useLoadSample(eventId);

  const review = (result: { guests: Partial<Guest>[]; warnings: string[] }) => {
    setRows(result.guests);
    setWarnings(result.warnings);
  };
  const update = (i: number, changes: Partial<Guest>) => setRows((rs) => rs && rs.map((r, j) => (j === i ? { ...r, ...changes } : r)));
  const noSide = rows?.filter((r) => !r.side).length ?? 0;
  const noAge = rows?.filter((r) => r.age === undefined).length ?? 0;

  const save = () => {
    if (!rows) return;
    bulk.mutate(rows.map((r) => ({ ...r, side: r.side ?? (defaultSide || undefined) })), {
      onSuccess: (added) => { toast.success(`${added.length} guests added`); onClose(); },
      onError: (e) => toast.error(e.message),
    });
  };

  if (rows) {
    return (
      <Overlay title="Check before saving" onClose={onClose}>
        {warnings.length > 0 && (
          <ul className="mb-4 list-disc space-y-1 rounded-lg bg-yellow-100 p-3 pl-8 text-sm text-yellow-950">{warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        )}
        {rows.length === 0 ? <p className="py-6 text-center text-gray-600">No guests found.</p> : (
          <div className="max-h-[50vh] overflow-auto rounded-lg border">
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0 bg-gray-100"><tr><th className="p-2">Name</th><th className="p-2">Family</th><th className="p-2">Side</th><th className="p-2">Age</th><th className="p-2">Needs</th><th className="p-2" /></tr></thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={i} className="border-t">
                    <td className="p-2"><input aria-label={`Name, row ${i + 1}`} value={r.name ?? ""} onChange={(e) => update(i, { name: e.target.value })} className={`${INPUT} w-full min-w-40`} /></td>
                    <td className="p-2">{r.familyId ?? "new"}</td>
                    <td className="p-2">
                      <select aria-label={`Side, row ${i + 1}`} value={r.side ?? ""} onChange={(e) => update(i, { side: (e.target.value || undefined) as Guest["side"] | undefined })} className={`${INPUT} ${r.side ? "" : "border-amber-500"}`}>
                        <option value="">Not set</option><option value="bride">Bride</option><option value="groom">Groom</option>
                      </select>
                    </td>
                    <td className="p-2"><input aria-label={`Age, row ${i + 1}`} type="number" min={0} max={120} value={r.age ?? ""} onChange={(e) => update(i, { age: e.target.value === "" ? undefined : Math.round(Number(e.target.value)) })} className={`${INPUT} w-20 ${r.age === undefined ? "border-amber-500" : ""}`} /></td>
                    <td className="p-2"><NeedChips needs={r.needs ?? []} /></td>
                    <td className="p-2"><button type="button" aria-label={`Remove row ${i + 1}`} onClick={() => setRows(rows.filter((_, j) => j !== i))} className="px-2 text-gray-600">✕</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
          {noSide > 0 && (
            <label>{noSide} without a side are on the{" "}
              <select value={defaultSide} onChange={(e) => setDefaultSide(e.target.value as typeof defaultSide)} className={INPUT}>
                <option value="">choose…</option><option value="bride">bride's side</option><option value="groom">groom's side</option>
              </select>
            </label>
          )}
          {noAge > 0 && <span className="text-gray-700">{noAge} without an age will be saved as 35.</span>}
          <span className="ml-auto flex gap-2">
            <button type="button" onClick={() => setRows(null)} className={SECONDARY}>Back</button>
            <button type="button" disabled={!rows.length || bulk.isPending || (noSide > 0 && !defaultSide)} onClick={save} className={PRIMARY}>
              {bulk.isPending ? "Saving…" : `Save ${rows.length} guests`}
            </button>
          </span>
        </div>
      </Overlay>
    );
  }

  const tabs: [ImportTab, string][] = [["paste", "Paste a list"], ["csv", "Upload CSV"], ["sample", "Sample wedding"]];
  return (
    <Overlay title="Add guests" onClose={onClose}>
      <div role="tablist" className="mb-4 flex gap-2 border-b">
        {tabs.map(([id, label]) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={`border-b-2 px-3 py-2 font-semibold ${tab === id ? "border-maroon text-maroon" : "border-transparent text-gray-600"}`}>{label}</button>
        ))}
      </div>
      {tab === "paste" && (
        <div className="space-y-3">
          <textarea rows={9} value={text} maxLength={20000} aria-label="Guest list text" onChange={(e) => setText(e.target.value)} className={`${INPUT} w-full`}
            placeholder={"Ladkiwale:\nSharma ji aur family (4), Dadi wheelchair pe\nLadkewale:\nRohit, groom ka dost, Bangalore se"} />
          <button type="button" disabled={!text.trim() || clean.isPending} onClick={() => clean.mutate(text, { onSuccess: review, onError: (e) => toast.error(e.message) })} className={PRIMARY}>
            {clean.isPending ? "Reading the list…" : "Clean with AI"}
          </button>
        </div>
      )}
      {tab === "csv" && (
        <div className="space-y-3 text-sm">
          <p>Columns: <code>name, family, side, age, needs, leaving, homeArea, email</code>. Only name is required. Separate several needs with “;”.</p>
          <input type="file" accept=".csv,text/csv" aria-label="CSV file" onChange={async (e) => { const f = e.target.files?.[0]; if (f) review(csvToGuests(await f.text())); }} />
        </div>
      )}
      {tab === "sample" && (
        <div className="space-y-3">
          <p>400 guests in 118 families, with feuding uncles, Dadi's wheelchair and 14 singles, plus their seating rules.</p>
          {guestCount > 0 && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-800">This replaces the {guestCount} guests and all rules in this wedding.</p>}
          <button type="button" disabled={sample.isPending} className={PRIMARY}
            onClick={() => sample.mutate(undefined, { onSuccess: (r) => { toast.success(`${r.guests} guests and ${r.rules} rules loaded`); onClose(); }, onError: (e) => toast.error(e.message) })}>
            {sample.isPending ? "Loading…" : guestCount > 0 ? "Replace with sample wedding" : "Load sample wedding (400 guests)"}
          </button>
        </div>
      )}
    </Overlay>
  );
}

// ---------- page ----------
export default function Guests() {
  const { eventId = "" } = useParams();
  const { data: guests, isPending, isError, error, refetch } = useGuests(eventId);
  const patch = usePatchGuest(eventId);
  const [q, setQ] = useState("");
  const [side, setSide] = useState("");
  const [need, setNeed] = useState("");
  const [leaving, setLeaving] = useState("");
  const [status, setStatus] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);

  const shown = useMemo(() => {
    const s = q.trim().toLowerCase();
    return (guests ?? []).filter((g) =>
      (!s || g.name.toLowerCase().includes(s) || g.nameHi.includes(s) || g.familyId.includes(s)) &&
      (!side || g.side === side) && (!need || g.needs.includes(need as Need)) && (!status || g.status === status) &&
      (!leaving || (leaving === "time" ? g.leaving.includes(":") : g.leaving === leaving)));
  }, [guests, q, side, need, leaving, status]);

  const changeLeaving = (g: Guest, value: Leaving) =>
    patch.mutate({ id: g.id, changes: { leaving: value } }, {
      onSuccess: () => toast.success(`${g.name} leaves: ${leavingLabel(value).toLowerCase()}. Re-plan to apply.`),
      onError: (e) => toast.error(e.message),
    });

  if (isPending) {
    return <div className="space-y-2 p-4" aria-label="Loading guests">{Array.from({ length: 8 }, (_, i) => <div key={i} className="h-10 animate-pulse rounded-lg bg-gray-200" />)}</div>;
  }
  if (isError) {
    return <div className="p-8 text-center"><p className="mb-3 text-red-700">Could not load the guests: {error.message}</p><button type="button" onClick={() => refetch()} className={SECONDARY}>Try again</button></div>;
  }

  const edited = guests.find((g) => g.id === editing);
  const count = (n: number, one: string, many = one) => `${n} ${n === 1 ? one : many}`;
  const summary = [
    count(guests.length, "guest", "guests"), count(new Set(guests.map((g) => g.familyId)).size, "family", "families"),
    count(guests.filter((g) => g.needs.includes("wheelchair")).length, "wheelchair"), count(guests.filter((g) => g.singlesOptIn).length, "singles opt-in"),
  ].join(" · ");
  const filter = (label: string, value: string, set: (v: string) => void, options: [string, string][]) => (
    <select aria-label={label} value={value} onChange={(e) => set(e.target.value)} className={INPUT}>
      <option value="">{label}: all</option>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
    </select>
  );

  return (
    <div className="space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <div><h1 className="text-2xl font-bold text-maroon">Guests</h1><p className="text-sm text-gray-700">{summary}</p></div>
        <button type="button" onClick={() => setImporting(true)} className={`${PRIMARY} ml-auto`}>Add guests</button>
      </div>

      {guests.length === 0 ? (
        <div className="rounded-2xl border-2 border-dashed border-gray-300 p-12 text-center">
          <p className="mb-4 text-lg">No guests yet. Paste your WhatsApp list, upload a CSV, or try the sample wedding.</p>
          <button type="button" onClick={() => setImporting(true)} className={PRIMARY}>Add guests</button>
        </div>
      ) : (
        <>
          <div className="flex flex-wrap gap-2">
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search name or family" aria-label="Search name or family" className={`${INPUT} min-w-56 flex-1`} />
            {filter("Side", side, setSide, [["bride", "Bride"], ["groom", "Groom"]])}
            {filter("Needs", need, setNeed, NEEDS.map((n) => [n.id, n.label]))}
            {filter("Leaving", leaving, setLeaving, [...LEAVING_OPTIONS.map((o): [string, string] => [o.id, o.label]), ["time", "At a time"]])}
            {filter("Status", status, setStatus, STATUSES.map((s) => [s, s.replace("_", " ")]))}
          </div>
          <div className="overflow-x-auto rounded-xl border bg-white">
            <table className="w-full text-left text-sm">
              <thead className="bg-gray-100"><tr>{["Name", "Family", "Side", "Age", "Needs", "Leaving", "Table", "Status"].map((h) => <th key={h} className="p-2">{h}</th>)}</tr></thead>
              <tbody>
                {shown.map((g) => (
                  <tr key={g.id} onClick={() => setEditing(g.id)} className="cursor-pointer border-t hover:bg-cream">
                    <td className="p-2">
                      <button type="button" className="text-left font-medium hover:underline">{g.name}{g.vipLock && <span title="VIP"> 👑</span>}{g.singlesOptIn && <span title="Singles table"> 💘</span>}</button>
                      <div lang="hi" className="text-xs text-gray-600">{g.nameHi}</div>
                    </td>
                    <td className="whitespace-nowrap p-2">{g.familyId}</td>
                    <td className="whitespace-nowrap p-2"><span aria-hidden className={`mr-1 inline-block h-2.5 w-2.5 rounded-full ${g.side === "bride" ? "bg-bride" : "bg-groom"}`} />{g.side}</td>
                    <td className="p-2">{g.age}</td>
                    <td className="p-2"><NeedChips needs={g.needs} /></td>
                    <td className="p-2"><LeavingSelect label={`Leaving: ${g.name}`} value={g.leaving} onChange={(v) => changeLeaving(g, v)} /></td>
                    <td className="p-2">{g.tableId ?? "–"}</td>
                    <td className="whitespace-nowrap p-2">{g.status.replace("_", " ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {shown.length === 0 && <p className="p-8 text-center text-gray-600">No guest matches these filters.</p>}
          </div>
          {shown.length !== guests.length && <p className="text-sm text-gray-600">Showing {shown.length} of {guests.length}</p>}
        </>
      )}

      {edited && <EditDrawer key={edited.id} eventId={eventId} guest={edited} all={guests} onClose={() => setEditing(null)} />}
      {importing && <ImportDialog eventId={eventId} guestCount={guests.length} onClose={() => setImporting(false)} />}
    </div>
  );
}
