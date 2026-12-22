// Mock backend for the wedding night (Person D): guest page, check-in, seat holds, feedback.
//
// The state is kept in localStorage, so a demo can run across tabs with no backend:
// the dashboard in one tab, Sharma ji's guest page in another. "Reset demo" on the dashboard
// (mock mode only) clears it. Holds move on by themselves, like the real workflow in demo mode:
// asked -> (no reply for 60 s) released -> the seat is offered to the standby list.
import sample from "@data/sample_event.json";
import { MockError, registerMock, resolveMock, type MockContext } from "./index";
import { bumpPendingChanges, mockEvent, mockScores } from "./venue";
import type { Checkins, CheckinResult, LiveGuestView, LiveHold, LivePrompt } from "@/api/live";
import type { Guest, Offer, Plan, Table } from "@/types";

const sampleGuests = sample.guests as unknown as Guest[];
const byToken = new Map(sampleGuests.map((g) => [g.token, g]));
const byId = new Map(sampleGuests.map((g) => [g.id, g]));

const ASK_TIMEOUT_MS = 60_000;
const STORE_KEY = "kb-mock-live-v1";
const SHARMAS = ["g020", "g021", "g022", "g023"];

interface MockHold extends LiveHold {
  token: string;
  askedAt: number;
  untilMs?: number;
}

interface LiveState {
  arrived: Record<string, string>; // guestId -> ISO time
  overrides: Record<string, Partial<Guest>>;
  holds: Record<string, MockHold>;
  offers: Offer[];
  reports: Record<string, number>; // "table|device" -> time of the last report
}

const empty = (): LiveState => ({ arrived: {}, overrides: {}, holds: {}, offers: [], reports: {} });

function load(): LiveState {
  try {
    return { ...empty(), ...(JSON.parse(localStorage.getItem(STORE_KEY) ?? "{}") as Partial<LiveState>) };
  } catch {
    return empty();
  }
}

function save(state: LiveState): void {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify(state));
  } catch {
    // private browsing: the demo still works inside one tab
  }
}

/** Dashboard, mock mode only. */
export function resetLiveMock(): void {
  save(empty());
}

const iso = (ms = Date.now()) => new Date(ms).toISOString();
const label = (tableId: string | null | undefined) => (tableId ?? "?").replace(/^T0*/, "");

// ---------- seats: the plan made in this tab, else families in guest-list order ----------
function fallbackSeats(): Record<string, string> {
  const open = mockEvent.venue.tables.filter((t: Table) => !t.buffer && !t.locked && !t.singles);
  const assign: Record<string, string> = {};
  const used = new Map<string, number>();
  const home = new Map<string, string>();
  for (const g of sampleGuests) {
    let table = home.get(g.familyId);
    if (!table || (used.get(table) ?? 0) >= 10) {
      table = (open.find((t) => (used.get(t.id) ?? 0) <= t.seats - 4) ?? open[open.length - 1]).id;
      home.set(g.familyId, table);
    }
    assign[g.id] = table;
    used.set(table, (used.get(table) ?? 0) + 1);
  }
  return assign;
}

let fallback: Record<string, string> | null = null;

async function seats(eventId: string): Promise<Record<string, string>> {
  const plan = (await resolveMock("GET", `/events/${eventId}/plan`, undefined)) as Plan | null;
  if (plan?.status === "done") return plan.assign;
  fallback ??= fallbackSeats();
  return fallback;
}

async function liveGuest(state: LiveState, g: Guest): Promise<Guest> {
  const table = (await seats(g.eventId))[g.id] ?? null;
  const arrived = state.arrived[g.id] ? { status: "arrived" as const } : {};
  return { ...g, tableId: table, ...arrived, ...state.overrides[g.id] };
}

function landmark(table: Table): string {
  const venue = mockEvent.venue;
  const dist = (x: number, y: number) => Math.hypot(table.x - x, table.y - y);
  const heater = venue.features
    .filter((f) => f.type === "heater" || f.type === "angithi")
    .sort((a, b) => dist(a.x ?? 0, a.y ?? 0) - dist(b.x ?? 0, b.y ?? 0))[0];
  const stage = venue.features.find((f) => f.type === "stage");
  const parts: string[] = [];
  if (heater && dist(heater.x ?? 0, heater.y ?? 0) <= 8) parts.push(`near ${heater.type === "heater" ? "Heater" : "Angithi"} ${heater.id}`);
  if (stage) {
    const [left, right] = [stage.x ?? 0, (stage.x ?? 0) + (stage.w ?? 0)];
    parts.push(table.x < left ? "left of the stage" : table.x > right ? "right of the stage" : "in front of the stage");
  }
  return parts.join(", ") || `table ${table.id}`;
}

// ---------- the workflow moves on by itself ----------
function release(state: LiveState, hold: MockHold): void {
  hold.state = "released";
  hold.updatedAt = iso();
  state.overrides[hold.guestId] = { ...state.overrides[hold.guestId], status: "released", tableId: null };
  const standby = sampleGuests.filter((g) => g.age >= 65 && state.arrived[g.id] && !g.vipLock).slice(0, 3).map((g) => g.id);
  if (standby.length) {
    state.offers.unshift({
      id: `o${Math.random().toString(36).slice(2, 10)}`, tableId: hold.tableId, seats: 1, offeredTo: standby,
      acceptedBy: null, createdAt: iso(), expiresAt: iso(Date.now() + 120_000),
    });
  }
}

function advance(state: LiveState): LiveState {
  const now = Date.now();
  let changed = false;
  for (const hold of Object.values(state.holds)) {
    if (hold.state === "asking" && now - hold.askedAt > ASK_TIMEOUT_MS) {
      if (hold.attempt >= 2) release(state, hold);
      else Object.assign(hold, { attempt: 2, askedAt: now, updatedAt: iso() });
      changed = true;
    } else if (hold.state === "waiting_eta" && hold.untilMs && now > hold.untilMs) {
      if (state.arrived[hold.guestId]) hold.state = "arrived";
      else release(state, hold);
      changed = true;
    }
  }
  if (changed) save(state);
  return state;
}

// ---------- guest page ----------
async function guestView(token: string): Promise<LiveGuestView> {
  const base = byToken.get(token);
  if (!base) throw new MockError(404, "We could not find this invitation link");
  const state = advance(load());
  const guest = await liveGuest(state, base);
  const table = mockEvent.venue.tables.find((t) => t.id === guest.tableId) ?? null;
  const hold = state.holds[guest.id];
  const prompts: LivePrompt[] = [];
  if (hold?.state === "asking") {
    prompts.push({
      type: "hold", text: `Your warm seat at Table ${label(hold.tableId)} is ready 🔥 Are you coming?`,
      textHi: `आपकी गरम सीट टेबल ${label(hold.tableId)} पर तैयार है 🔥 क्या आप आ रहे हैं?`,
      textTe: `టేబుల్ ${label(hold.tableId)} వద్ద మీ వెచ్చని సీటు సిద్ధంగా ఉంది 🔥 మీరు వస్తున్నారా?`,
    });
  }
  const offer = state.offers.find((o) => o.offeredTo.includes(guest.id) && !o.acceptedBy && Date.parse(o.expiresAt) > Date.now());
  if (offer) {
    prompts.push({
      type: "offer", offerId: offer.id, tableId: offer.tableId,
      text: `A warmer seat at Table ${label(offer.tableId)} just became free. Would you like it?`,
      textHi: `टेबल ${label(offer.tableId)} पर एक गरम सीट खाली हुई है। क्या आपको चाहिए?`,
      textTe: `టేబుల్ ${label(offer.tableId)} వద్ద ఒక వెచ్చని సీటు ఖాళీ అయింది. మీకు కావాలా?`,
    });
  }
  const ridesAnswer = (await resolveMock("GET", `/events/${guest.eventId}/rides`, undefined)) as { rides: LiveGuestView["ride"][] };
  const ride = ridesAnswer.rides.find((r) => r?.guests.includes(guest.id)) ?? null;
  const first = (id: string) => (byId.get(id)?.name ?? "").split(" ")[0];
  return {
    guest: {
      id: guest.id, name: guest.name, nameHi: guest.nameHi, tableId: guest.tableId, leaving: guest.leaving,
      expectedArrival: guest.expectedArrival, status: guest.status, lang: guest.lang,
    },
    event: {
      id: mockEvent.id, name: mockEvent.name, date: mockEvent.date, venueName: mockEvent.venue.name,
      dinnerStart: mockEvent.dinnerStart,
    },
    table: table ? { id: table.id, x: table.x, y: table.y, landmark: landmark(table) } : null,
    venue: mockEvent.venue,
    ride: ride && {
      ...ride, companions: ride.guests.filter((id) => id !== guest.id).map(first),
      driverName: ride.driverId ? first(ride.driverId) : null,
    },
    prompts,
    hold: hold ? { state: hold.state, until: hold.until, etaMin: hold.etaMin, attempt: hold.attempt, fogExtended: hold.fogExtended } : null,
  };
}

registerMock("GET", "/g/{token}", ({ params }: MockContext) => guestView(params.token));

registerMock("PATCH", "/g/{token}", ({ params, body }: MockContext) => {
  const base = byToken.get(params.token);
  if (!base) throw new MockError(404, "We could not find this invitation link");
  const { leaving, expectedArrival } = body as { leaving?: string; expectedArrival?: string };
  if (leaving !== undefined && !/^(after_dinner|after_pheras|all_night|\d{1,2}:\d{2})$/.test(leaving)) {
    throw new MockError(400, "leaving must be after_dinner, after_pheras, all_night or a time like 23:30");
  }
  const state = load();
  state.overrides[base.id] = {
    ...state.overrides[base.id], ...(leaving !== undefined ? { leaving } : {}),
    ...(expectedArrival !== undefined ? { expectedArrival } : {}),
  };
  save(state);
  bumpPendingChanges();
  return guestView(params.token);
});

// ---------- check-in ----------
async function checkIn(state: LiveState, base: Guest): Promise<CheckinResult> {
  const before = await liveGuest(state, base);
  let seatChanged: CheckinResult["seatChanged"] = null;
  if (before.status !== "arrived") {
    state.arrived[base.id] = iso();
    const next: Partial<Guest> = { ...state.overrides[base.id], status: "arrived" };
    if (before.status === "released" || !before.tableId) {
      const buffer = mockEvent.venue.tables.find((t) => t.buffer) ?? mockEvent.venue.tables[0];
      next.tableId = buffer.id;
      seatChanged = { tableId: buffer.id };
      if (state.holds[base.id]) state.holds[base.id].backupTableId = buffer.id;
    }
    state.overrides[base.id] = next;
    const hold = state.holds[base.id];
    if (hold && (hold.state === "asking" || hold.state === "waiting_eta")) Object.assign(hold, { state: "arrived", updatedAt: iso() });
  }
  const guest = await liveGuest(state, base);
  const table = mockEvent.venue.tables.find((t) => t.id === guest.tableId);
  return { guest, seatChanged, table: table ? { id: table.id, landmark: landmark(table) } : null };
}

registerMock("POST", "/checkin", async ({ body }: MockContext) => {
  const base = byToken.get(String((body as { token?: string }).token ?? "").trim());
  if (!base) throw new MockError(404, "This QR code is not on the guest list");
  const state = load();
  const result = await checkIn(state, base);
  save(state);
  // Keep B's guest list (this tab) in step, so the usher's search shows who is in.
  await resolveMock("PATCH", `/events/${base.eventId}/guests/${base.id}`, { status: "arrived", tableId: result.guest.tableId });
  return result;
});

registerMock("GET", "/events/{e}/checkins", (): Checkins => {
  const state = advance(load());
  const recent = Object.entries(state.arrived)
    .sort((a, b) => b[1].localeCompare(a[1]) || a[0].localeCompare(b[0]))
    .slice(0, 20)
    .map(([guestId, at]) => ({ guestId, name: byId.get(guestId)?.name ?? guestId, at }));
  return { arrived: Object.keys(state.arrived).length, expected: sampleGuests.filter((g) => g.rsvp !== "no").length, recent };
});

registerMock("POST", "/events/{e}/checkins:simulate", async ({ params, body }: MockContext) => {
  const state = load();
  const asked = (body as { exceptGuestIds?: string[] }).exceptGuestIds;
  const others = sampleGuests.filter((g) => !SHARMAS.includes(g.id) && !g.vipLock && g.age >= 18);
  const late = new Set(asked ?? [...SHARMAS, ...[57, 112, 203, 318].map((i) => others[i % others.length].id)]);
  const arriving = sampleGuests.filter((g) => !late.has(g.id) && !state.arrived[g.id] && g.rsvp !== "no");
  const base = Date.now();
  arriving.forEach((g, i) => {
    state.arrived[g.id] = iso(base - (arriving.length - i) * 400);
  });
  save(state);
  await Promise.all(arriving.map((g) => resolveMock("PATCH", `/events/${params.e}/guests/${g.id}`, { status: "arrived" })));
  return { arrived: arriving.length, late: [...late].sort() };
});

// ---------- seat holds ----------
registerMock("GET", "/events/{e}/holds", () => {
  const state = advance(load());
  const holds = Object.values(state.holds)
    .map(({ token: _token, askedAt: _askedAt, untilMs: _untilMs, ...hold }) => hold)
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  return { holds, offers: state.offers };
});

registerMock("POST", "/events/{e}/holds:check-now", async ({ params }: MockContext) => {
  const state = load();
  const assign = await seats(params.e);
  const late = sampleGuests.filter((g) => !state.arrived[g.id] && g.rsvp !== "no" && assign[g.id] && state.overrides[g.id]?.status !== "released");
  if (late.length > 40) {
    throw new MockError(409, `${late.length} guests have not arrived yet. Press Simulate arrivals first, so only a few guests are late.`);
  }
  let started = 0;
  for (const g of late) {
    if (state.holds[g.id]) continue;
    const locked = g.vipLock || !!mockEvent.venue.tables.find((t) => t.id === assign[g.id])?.locked;
    state.holds[g.id] = {
      guestId: g.id, familyId: g.familyId, tableId: assign[g.id], state: locked ? "locked" : "asking", attempt: 1,
      executionArn: `mock:seathold:${g.id}`, updatedAt: iso(), token: g.token, askedAt: Date.now(),
    };
    // Remember the seat too: another tab has no plan in memory and must show the same table.
    state.overrides[g.id] = { ...state.overrides[g.id], tableId: assign[g.id], ...(locked ? {} : { status: "held" as const }) };
    started++;
  }
  save(state);
  return { started, late: late.length };
});

registerMock("POST", "/hold/{token}/reply", ({ params, body }: MockContext) => {
  const state = load();
  const mine = Object.values(state.holds).find((h) => h.token === params.token);
  if (!mine) throw new MockError(404, "nobody is asking about this seat");
  if (mine.state !== "asking") throw new MockError(409, "this question has already been answered");
  const { coming, etaMin } = body as { coming: boolean; etaMin?: number };
  // One answer speaks for the family.
  for (const hold of Object.values(state.holds)) {
    if (hold.familyId !== mine.familyId || hold.state !== "asking") continue;
    if (!coming) {
      release(state, hold);
      continue;
    }
    const eta = etaMin ?? 30;
    const fog = mockScores(mockEvent.venue, 24).weather.vis < 200;
    const waitMs = ((eta + 10 + (fog ? 20 : 0)) * 60_000) / 10; // demo mode: ten times faster
    Object.assign(hold, {
      state: "waiting_eta", etaMin: eta, fogExtended: fog, untilMs: Date.now() + waitMs, until: iso(Date.now() + waitMs), updatedAt: iso(),
    });
  }
  save(state);
  return { state: coming ? "waiting_eta" : "released" };
});

// ---------- table QR feedback (alerts themselves are C's mock) ----------
registerMock("POST", "/events/{e}/tables/{t}/feedback", ({ params, body }: MockContext) => {
  const { type, device, token } = body as { type?: string; device?: string; token?: string };
  if (!["cold", "loud", "access"].includes(type ?? "")) throw new MockError(400, "type must be one of cold, loud, access");
  if (!mockEvent.venue.tables.some((t) => t.id === params.t)) throw new MockError(404, "table not found");
  const state = load();
  const key = `${params.t}|${token ?? device ?? "ip"}`;
  if (Date.now() - (state.reports[key] ?? 0) < 20_000) throw new MockError(429, "Thanks! We already got your report");
  state.reports[key] = Date.now();
  save(state);
  return { ok: true };
});
