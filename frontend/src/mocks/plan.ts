// Mock handlers for Person C's planning endpoints. A "solve" takes 3 seconds and seats
// families in order. Guests come from B's mocks, so late RSVPs show up on the Guests page too.
import sample from "@data/sample_event.json";
import { registerMock, resolveMock } from "./index";
import type { SeatingPlan } from "@/api/plan";
import type { Alert, Guest, Venue } from "@/types";

interface Ctx {
  params: Record<string, string>;
  body: unknown;
  query?: Record<string, string>;
}

const SOLVE_MS = 3000;
const EXPLAIN_MS = 3000;
const { tables } = sample.event.venue as unknown as Venue;
const plans: SeatingPlan[] = [];
let readyAt = 0;

async function currentGuests(eventId: string): Promise<Guest[]> {
  return ((await resolveMock("GET", `/events/${eventId}/guests`, undefined)) as { guests: Guest[] }).guests;
}

function seat(guests: Guest[], previous: Record<string, string>): Record<string, string> {
  const assign: Record<string, string> = {};
  const used = new Map<string, number>();
  const taken = (t: string) => used.get(t) ?? 0;
  const put = (g: Guest, t: string) => {
    assign[g.id] = t;
    used.set(t, taken(t) + 1);
  };
  guests.filter((g) => previous[g.id]).forEach((g) => put(g, previous[g.id]));
  const families = new Map<string, Guest[]>();
  for (const g of guests) {
    if (!assign[g.id]) families.set(g.familyId, [...(families.get(g.familyId) ?? []), g]);
  }
  const open = tables.filter((t) => !t.buffer && !t.singles);
  // Biggest families first; extra chairs only when no table has room.
  for (const family of [...families.values()].sort((a, b) => b.length - a.length)) {
    const fits = (extra: number) => open.find((t) => taken(t.id) + family.length <= t.seats + extra);
    const emptiest = open.reduce((a, b) => (taken(a.id) <= taken(b.id) ? a : b));
    const home = fits(0) ?? fits(2) ?? emptiest;
    family.forEach((g) => put(g, home.id));
  }
  return assign;
}

async function build(eventId: string, version: number, mode: "full" | "replan"): Promise<SeatingPlan> {
  const guests = (await currentGuests(eventId)).filter((g) => g.rsvp !== "no");
  const last = plans.filter((p) => p.status === "done").at(-1);
  const assign = seat(guests, mode === "replan" && last ? last.assign : {});
  const moved: string[] = [];
  const [a, b] = ["g028", "g031"];
  if (mode === "replan" && last && assign[a] && assign[b] && assign[a] !== assign[b]) {
    // Two guests trade places, so there is something to highlight.
    [assign[a], assign[b]] = [assign[b], assign[a]];
    moved.push(a, b);
  }
  const extraChairs: Record<string, number> = {};
  for (const t of tables) {
    const over = Object.values(assign).filter((id) => id === t.id).length - t.seats;
    if (over > 0) extraChairs[t.id] = over;
  }
  return {
    version, mode, status: "done", relaxed: false, assign, moved, extraChairs,
    metrics: { knowsNobody: 0, warmSeatsToPriorityPct: 60.3, feudsSeparated: 6, solveSeconds: 3, objective: 330 },
    reasons: Object.fromEntries(guests.map((g) => [g.id, ["with your family", "one of the warmest tables"]])),
    explanations: {},
    createdAt: new Date().toISOString(),
  };
}

function start(mode: "full" | "replan") {
  const version = plans.length + 1;
  plans.push({
    version, mode, status: "solving", relaxed: false, assign: {}, moved: [], reasons: {}, explanations: {},
    metrics: { knowsNobody: 0, warmSeatsToPriorityPct: 0, feudsSeparated: 0, solveSeconds: 0, objective: 0 },
    createdAt: new Date().toISOString(),
  });
  readyAt = Date.now() + SOLVE_MS;
  return { executionArn: `mock:${version}`, planVersion: version };
}

/** The mock backend only moves on when somebody asks for the plan. */
async function advance(eventId: string) {
  const last = plans.at(-1);
  if (last?.status === "solving" && Date.now() >= readyAt) {
    plans[last.version - 1] = await build(eventId, last.version, last.mode);
  } else if (last?.status === "done" && Date.now() >= readyAt + EXPLAIN_MS && !last.explanations.g001) {
    const text = "Aapko garam aur shaant table mili hai, parivaar bhi saath mein 😊";
    const ids = ["g001", "g010", "g011", "g030", ...last.moved];
    plans[last.version - 1] = { ...last, explanations: Object.fromEntries(ids.map((g) => [g, text])) };
  }
}

registerMock("GET", "/events/{e}/plan", async ({ params, query }: Ctx) => {
  await advance(params.e);
  return (query?.version ? plans.find((p) => p.version === Number(query.version)) : plans.at(-1)) ?? null;
});

registerMock("POST", "/events/{e}/solve", () => start("full"));

registerMock("POST", "/events/{e}/replan", () => start("replan"));

registerMock("POST", "/events/{e}/rsvp", async ({ params, body }: Ctx) => {
  await resolveMock("POST", `/events/${params.e}/guests:bulk`, body);
  return start("replan");
});

// ---------- alerts, offers, swaps ----------
const alerts: Alert[] = [{
  tableId: "T14", counts: { cold: 4, loud: 0, access: 0 }, status: "open", updatedAt: new Date().toISOString(),
  fixes: [
    {
      id: "shawls-T14", kind: "shawls", text: "Send 6 shawls to T14", textHi: "T14 पर 6 शॉल भेजें",
      params: { count: 6 }, effort: 1, needsConsent: false,
    },
    {
      id: "heater_move-H4-0--2", kind: "heater_move", text: "Move Heater H4 2 m up on the plan: T14 +1.8°C",
      textHi: "हीटर H4 को नक्शे में 2 मीटर ऊपर खिसकाएं: T14 +1.8°C",
      params: { featureId: "H4", dx: 0, dy: -2, gainC: 1.8 }, effort: 2, needsConsent: false,
    },
    {
      id: "swap-g268-g092", kind: "swap", text: "Swap an elder at T14 with a younger guest at warmer T23 (asks them first)",
      textHi: "T14 के बुज़ुर्ग को ज़्यादा गर्म T23 पर बदलें (पहले पूछेंगे)",
      params: { a: "g268", b: "g092", fromTable: "T14", toTable: "T23" }, effort: 3, needsConsent: true,
    },
  ],
}];

registerMock("GET", "/events/{e}/alerts", () => ({ alerts }));

registerMock("POST", "/events/{e}/alerts/{tableId}/apply", ({ params, body }: Ctx) => {
  const alert = alerts.find((a) => a.tableId === params.tableId);
  const fix = alert?.fixes.find((f) => f.id === (body as { fixId: string }).fixId);
  if (!alert || !fix) throw new Error("this suggestion has changed, pick one from the updated list");
  if (fix.kind === "swap") {
    return { ok: true, swap: { id: "smock0001", ...fix.params, state: "pending", createdAt: new Date().toISOString() } };
  }
  alert.status = "resolved";
  return { ok: true };
});

registerMock("POST", "/offers/{o}/accept", () => ({ ok: true, tableId: "T21" }));

registerMock("POST", "/swaps/{s}/reply", ({ body }: Ctx) => ({
  state: (body as { yes: boolean }).yes ? "accepted" : "declined",
}));
