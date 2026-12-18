import { useState } from "react";
import { toast } from "sonner";
import { useGuests } from "@/api/guests";
import { useParseRules, useRules, useSaveRules } from "@/api/rules";
import { useEvent } from "@/api/venue";
import type { Guest, Rule, Venue } from "@/types";

const CHECK_BELOW = 0.6;

const plain = (name: string) => name.replace(/\s*\(.*?\)/, "");

/** "Rajesh Sharma (Bunty mama) and Pramod Verma (Pappu chacha) at different tables" */
export function ruleSentence(rule: Rule, guests: Map<string, Guest>, venue?: Venue): string {
  const names = rule.guests.map((id) => guests.get(id)?.name ?? id);
  const list = names.length <= 3 ? names.join(names.length === 2 ? " and " : ", ") : `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
  const place = () => {
    const f = venue?.features.find((x) => x.id === rule.feature);
    return f?.label ?? f?.type.replace(/_/g, " ") ?? rule.feature ?? "?";
  };
  switch (rule.kind) {
    case "apart":
      return `${list} at different tables`;
    case "together": {
      const first = guests.get(rule.guests[0]);
      return first ? `${plain(first.name)}'s family (${rule.guests.length}) stays together` : `${list} stay together`;
    }
    case "same_table":
      return `${list} at the same table`;
    case "prefer_near":
      return `${list} near ${place()}`;
    case "prefer_far":
      return `${list} away from ${place()}`;
    case "fixed_table":
      return `${list} at table ${rule.tableId}`;
  }
}

interface ChipProps {
  rule: Rule;
  sentence: string;
  onChange: (rule: Rule) => void;
  onDelete: () => void;
}

function RuleChip({ rule, sentence, onChange, onDelete }: ChipProps) {
  const tone = rule.hard ? "border-red-300 bg-red-50" : "border-amber-300 bg-amber-50";
  return (
    <li className={`rounded-xl border p-3 text-sm ${tone}`} title={rule.source}>
      <div className="flex items-start gap-2">
        <button
          type="button"
          onClick={() => onChange({ ...rule, hard: !rule.hard, weight: rule.hard ? 5 : 10 })}
          title="Switch between must and prefer"
          className={`shrink-0 rounded-full px-2 py-1 text-xs font-bold text-white ${rule.hard ? "bg-red-700" : "bg-amber-700"}`}
        >
          {rule.hard ? "✔ MUST" : "⭐ PREFER"}
        </button>
        <span className="min-w-0 flex-1 break-words pt-0.5">{sentence}</span>
        <button type="button" onClick={onDelete} aria-label={`Delete rule: ${sentence}`} className="shrink-0 rounded px-2 py-1 text-gray-600 hover:bg-black/5">
          ✕
        </button>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-gray-700">
        {rule.confidence < CHECK_BELOW && (
          <span className="rounded bg-yellow-300 px-2 py-0.5 font-semibold text-yellow-950">check this</span>
        )}
        {rule.kind === "apart" && (
          <label className="flex cursor-pointer items-center gap-1">
            <input type="checkbox" checked={!!rule.outOfSight} onChange={(e) => onChange({ ...rule, outOfSight: e.target.checked })} />
            👁️ out of sight
          </label>
        )}
        {!rule.hard && (
          <label className="flex items-center gap-2">
            how much
            <input type="range" min={1} max={10} value={rule.weight} onChange={(e) => onChange({ ...rule, weight: Number(e.target.value) })} />
            {rule.weight}/10
          </label>
        )}
        {rule.source && <span className="w-full truncate italic text-gray-600">“{rule.source}”</span>}
      </div>
    </li>
  );
}

/** Hinglish seating wishes -> rules to confirm. Used on C's Plan page. */
export function RulesChat({ eventId }: { eventId: string }) {
  const { data: event } = useEvent(eventId);
  const { data: guests = [] } = useGuests(eventId);
  const saved = useRules(eventId);
  const parse = useParseRules(eventId);
  const save = useSaveRules(eventId);

  const [text, setText] = useState("");
  const [drafts, setDrafts] = useState<Rule[]>([]);
  const [unmatched, setUnmatched] = useState<string[]>([]);
  // Unsaved edits to the saved rules; null = no edits.
  const [edited, setEdited] = useState<Rule[] | null>(null);

  const byId = new Map(guests.map((g) => [g.id, g]));
  const existing = edited ?? saved.data ?? [];
  const dirty = drafts.length > 0 || edited !== null;

  const runParse = () =>
    parse.mutate(text, {
      onSuccess: (result) => {
        // Ids continue after the saved rules, so renumber past drafts that aren't saved yet.
        const max = Math.max(0, ...[...existing, ...drafts].map((r) => Number(r.id.slice(1)) || 0));
        setDrafts([...drafts, ...result.rules.map((r, i) => ({ ...r, id: `r${String(max + 1 + i).padStart(2, "0")}` }))]);
        setUnmatched(result.unmatchedNames);
        if (result.rules.length) setText("");
        else toast.warning("No rule found in that. Try naming the guests.");
      },
      onError: (e) => toast.error(e.message),
    });

  const runSave = () =>
    save.mutate([...existing, ...drafts], {
      onSuccess: (rules) => {
        setDrafts([]);
        setEdited(null);
        setUnmatched([]);
        toast.success(`${rules.length} rules saved. Solve again to apply them.`);
      },
      onError: (e) => toast.error(e.message),
    });

  const chips = (rules: Rule[], set: (rules: Rule[]) => void) => (
    <ul className="space-y-2">
      {rules.map((r) => (
        <RuleChip
          key={r.id}
          rule={r}
          sentence={ruleSentence(r, byId, event?.venue)}
          onChange={(next) => set(rules.map((x) => (x.id === r.id ? next : x)))}
          onDelete={() => set(rules.filter((x) => x.id !== r.id))}
        />
      ))}
    </ul>
  );

  return (
    <section className="space-y-4" aria-label="Seating rules">
      <div className="space-y-2">
        <label htmlFor="rules-text" className="font-semibold text-maroon">
          Who should sit where? Write it the way you'd say it.
        </label>
        <textarea
          id="rules-text"
          rows={3}
          maxLength={4000}
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Bunty mama aur Pappu chacha alag… Dadi ko stage ke paas…"
          className="w-full rounded-xl border border-gray-300 bg-white p-3"
        />
        <button
          type="button"
          disabled={!text.trim() || parse.isPending}
          onClick={runParse}
          className="rounded-lg bg-maroon px-4 py-2 font-semibold text-white disabled:opacity-50"
        >
          {parse.isPending ? "Reading…" : "Parse with AI"}
        </button>
      </div>

      {unmatched.length > 0 && (
        <p role="status" className="rounded-lg bg-yellow-100 p-3 text-sm text-yellow-950">
          Not sure about: <b>{unmatched.join(", ")}</b>. Check the rules below, or write the full name.
        </p>
      )}

      {drafts.length > 0 && (
        <div className="space-y-2">
          <h3 className="font-semibold">New rules: check, then save</h3>
          {chips(drafts, setDrafts)}
        </div>
      )}

      {dirty && (
        <div className="flex gap-2">
          <button type="button" disabled={save.isPending || !saved.data} onClick={runSave} className="rounded-lg bg-marigold px-4 py-2 font-semibold text-gray-900 disabled:opacity-50">
            {save.isPending ? "Saving…" : "Save rules"}
          </button>
          <button type="button" onClick={() => { setDrafts([]); setEdited(null); setUnmatched([]); }} className="rounded-lg px-4 py-2 text-gray-700 hover:bg-black/5">
            Discard changes
          </button>
        </div>
      )}

      <div className="space-y-2">
        <h3 className="font-semibold">Saved rules{saved.data ? ` (${saved.data.length})` : ""}</h3>
        {saved.isPending && <p className="animate-pulse text-sm text-gray-600">Loading rules…</p>}
        {saved.isError && <p className="text-sm text-red-700">Could not load the rules: {saved.error.message}</p>}
        {saved.data && existing.length === 0 && <p className="text-sm text-gray-600">No rules yet.</p>}
        {chips(existing, setEdited)}
      </div>
    </section>
  );
}

export default RulesChat;
