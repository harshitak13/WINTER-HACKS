// Mock handlers for Person C's planning endpoints. A "solve" takes 3 seconds and seats
// families in order. Guests come from B's mocks, so late RSVPs show up on the Guests page too.
import sample from "@data/sample_event.json";
import { registerMock, resolveMock } from "./index";
import type { SeatingPlan } from "@/api/plan";
import type { Guest, Venue } from "@/types";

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
