// STAND-IN written by Person D so mock mode works end to end. Person A owns this file
// (branch venue/editor-ui) and replaces it with handlers built on their real scoring.
// Backed by the sample wedding, like B's and C's mocks, so every page shows the same event.
import sample from "@data/sample_event.json";
import lawn from "@data/venues/open_lawn_40.json";
import tent from "@data/venues/tent_25.json";
import { MockError, registerMock, resolveMock, type MockContext } from "./index";
import type { Event, Feature, Guest, Ride, Scores, Venue } from "@/types";

const templates: Record<string, Venue> = {
  open_lawn_40: lawn as unknown as Venue,
  tent_25: tent as unknown as Venue,
};

/** The one mock wedding. Other mock files change it through these helpers. */
export const mockEvent: Event = structuredClone(sample.event) as unknown as Event;

export function bumpPendingChanges(by = 1): void {
  mockEvent.pendingChanges += by;
}

registerMock("GET", "/venue-templates", () => ({
  templates: Object.entries(templates).map(([id, v]) => ({ id, name: v.name, type: v.type, tables: v.tables.length })),
}));

registerMock("GET", "/venue-templates/{id}", ({ params }: MockContext) => {
  const venue = templates[params.id];
  if (!venue) throw new MockError(404, "template not found");
  return venue;
});

registerMock("GET", "/events", () => ({ events: [mockEvent] }));

registerMock("POST", "/events", ({ body }: MockContext) => {
  const input = body as { name?: string; date?: string; templateId?: string };
  if (!input.name || !input.date) throw new MockError(400, "name and date are required");
  // Mock mode has one wedding: "creating" renames it and swaps the venue.
  mockEvent.name = input.name;
  mockEvent.date = input.date;
  if (input.templateId && templates[input.templateId]) mockEvent.venue = structuredClone(templates[input.templateId]);
  return mockEvent;
});

registerMock("GET", "/events/{e}", () => mockEvent);

registerMock("PUT", "/events/{e}/venue", ({ body }: MockContext) => {
  mockEvent.venue = body as Venue;
  return mockEvent;
});

// ---------- a rough stand-in for A's scoring ----------
const NIGHT: Record<number, { t: number; wind: number; vis: number }> = {
  18: { t: 14, wind: 6, vis: 4000 }, 19: { t: 12.5, wind: 7, vis: 3000 }, 20: { t: 11, wind: 8, vis: 2200 },
  21: { t: 9.5, wind: 9, vis: 1500 }, 22: { t: 8, wind: 9, vis: 900 }, 23: { t: 7, wind: 10, vis: 400 },
  24: { t: 6.5, wind: 10, vis: 180 }, 25: { t: 6, wind: 8, vis: 120 }, 26: { t: 5.5, wind: 7, vis: 90 },
};

const centre = (f: Feature): [number, number] =>
  f.w && f.h ? [(f.x ?? 0) + f.w / 2, (f.y ?? 0) + f.h / 2] : [f.x ?? 0, f.y ?? 0];

export function mockScores(venue: Venue, hour: number): Scores {
  const w = NIGHT[hour] ?? NIGHT[22];
  const weather = { t: w.t, wind: w.wind, windFrom: 315, vis: w.vis, humidity: 78 };
  const near = (x: number, y: number, f: Feature) => {
    const [fx, fy] = centre(f);
    return Math.max(0.6, Math.hypot(x - fx, y - fy));
  };
  const tables: Scores["tables"] = {};
  for (const t of venue.tables) {
    let warmth = w.t - w.wind * 0.3; // feels-like: the wind takes a few degrees off
    let noise = 58;
    let smoke = 0;
    for (const f of venue.features) {
      const d = near(t.x, t.y, f);
      if (f.type === "heater") warmth += (f.kw ?? 12) / (1.4 + d * d * 0.35);
      if (f.type === "angithi") warmth += 5 / (1 + d * d * 0.3);
      if (f.type === "bonfire") warmth += 14 / (1.5 + d * d * 0.2);
      if (f.type === "dj_speaker") noise = Math.max(noise, (f.db ?? 105) - 20 * Math.log10(d));
      if (f.type === "angithi" || f.type === "bonfire") smoke = Math.max(smoke, Math.min(1, 1.6 / d));
    }
    const edge = Math.min(t.x, t.y, venue.size.w - t.x, venue.size.h - t.y);
    if (edge < 5) warmth -= (5 - edge) * 0.3; // the edge of an open lawn catches the wind
    tables[t.id] = {
      warmth: Math.round(warmth * 10) / 10,
      noise: Math.round(noise),
      smoke: Math.round(smoke * 100) / 100,
    };
  }
  const warnings: Scores["warnings"] = [];
  if (w.vis < 300) {
    warnings.push({ code: "FOG", message: `Dense fog after ${hour - 12 > 12 ? hour - 24 : hour - 12} ${hour >= 24 ? "AM" : "PM"}: visibility about ${w.vis} m. Long drives should leave earlier or wait for morning.` });
  }
  const flame = venue.features.find((f) => f.type === "bonfire" || f.type === "angithi");
  if (flame) {
    warnings.push({ code: "KIDS_NEAR_FLAME", featureId: flame.id, message: `Keep children's tables at least 4 m from ${flame.label ?? flame.id}.` });
  }
  const plumes = venue.features
    .filter((f) => f.type === "angithi" || f.type === "bonfire")
    .map((f) => ({ source: f.id, x: f.x ?? 0, y: f.y ?? 0, dirTo: 135, len: 8, halfAngle: 20 }));
  return { hour, weather, tables, plumes, warnings };
}

registerMock("GET", "/events/{e}/scores", ({ query }: MockContext) => {
  const hour = Number(query.hour ?? 22);
  if (!Number.isInteger(hour) || hour < 18 || hour > 26) throw new MockError(400, "hour must be an integer 18..26");
  return mockScores(mockEvent.venue, hour);
});

// ---------- rides: families who leave after dinner, up to 4 per car ----------
registerMock("GET", "/events/{e}/rides", async ({ params }: MockContext) => {
  const { guests } = (await resolveMock("GET", `/events/${params.e}/guests`, undefined)) as { guests: Guest[] };
  const gate = mockEvent.venue.features.find((f) => f.type === "gate")?.id ?? "G1";
  const families = new Map<string, Guest[]>();
  for (const g of guests) {
    if (g.rsvp === "no" || g.status === "released" || g.status === "no_show" || !g.homeArea) continue;
    families.set(g.familyId, [...(families.get(g.familyId) ?? []), g]);
  }
  const directions: Ride["direction"][] = ["S", "SW", "N", "E", "NE", "W"];
  const rides: Ride[] = [...families.values()].slice(0, 14).map((family, i) => {
    const group = family.slice(0, 4);
    const first = group[0];
    const far = i % 5 === 4;
    const leaveAt = first.leaving === "after_dinner" ? "22:20" : first.leaving === "after_pheras" ? "02:40" : /^\d\d:\d\d$/.test(first.leaving) ? first.leaving : "02:00";
    return {
      id: `ride${String(i + 1).padStart(2, "0")}`,
      guests: group.map((g) => g.id),
      leaveAt,
      gateId: gate,
      driverId: group.find((g) => g.hasCar)?.id ?? null,
      area: first.homeArea ?? "Jaipur",
      direction: directions[i % directions.length],
      distanceKm: far ? 34 : 4 + (i % 7) * 1.5,
      fogAdvice: far ? "Fog after 11 PM: leave by 10:30 PM or stay till morning" : null,
    };
  });
  return {
    rides: rides.sort((a, b) => ((a.leaveAt < "12:00" ? "3" : "") + a.leaveAt).localeCompare((b.leaveAt < "12:00" ? "3" : "") + b.leaveAt)),
    advice: ["Dense fog expected after 11 PM. Guests driving more than 20 km should leave by 10:30 PM or wait for morning."],
  };
});
