// Venue helpers for the live pages (Person D): directions in the guest's language, and a
// zoomed-in piece of the venue for the phone-sized seat map. Pure functions, contract types only.
import type { Key, Translate } from "@/i18n";
import type { Feature, FeatureType, Table, Venue } from "@/types";

const isRect = (f: Feature) => f.w !== undefined && f.h !== undefined && f.x !== undefined && f.y !== undefined;

/** Distance from a point to a feature: to the edge of a rectangle, else to its point. Same rule as kb.geometry. */
function featureDistance(x: number, y: number, f: Feature): number {
  if (isRect(f)) {
    const dx = Math.max(f.x! - x, 0, x - (f.x! + f.w!));
    const dy = Math.max(f.y! - y, 0, y - (f.y! + f.h!));
    return Math.hypot(dx, dy);
  }
  return Math.hypot(x - (f.x ?? 0), y - (f.y ?? 0));
}

const LANDMARKS: FeatureType[] = ["heater", "angithi", "bonfire", "washroom", "buffet", "dj_speaker", "dance_floor", "gate", "pillar", "entrance_kiosk", "mandap"];
const NEAR_M = 8;

/** "Heater H2", "the washroom": the kind of thing in the chosen language (venue labels are English only). */
export function featureName(f: Feature, t: Translate): string {
  return f.type === "stage" || f.type === "open_side" || f.type === "ramp" ? f.label ?? f.id : t(`ft.${f.type}` as Key, { id: f.id });
}

/**
 * "near Heater H2, left of the stage" in the chosen language. Mirrors kb.geometry.landmark_text,
 * whose answer is English only; `fallback` (the server's text) is used if nothing can be said.
 */
export function landmarkText(table: Pick<Table, "x" | "y">, venue: Venue, t: Translate, fallback = ""): string {
  const parts: string[] = [];
  let nearest: Feature | null = null;
  let best = Infinity;
  for (const f of venue.features) {
    if (!LANDMARKS.includes(f.type)) continue;
    const d = featureDistance(table.x, table.y, f);
    if (d < best) [nearest, best] = [f, d];
  }
  if (nearest && best <= NEAR_M) parts.push(t("lm.near", { thing: featureName(nearest, t) }));

  const anchor = venue.features.find((f) => f.type === "stage" && isRect(f)) ?? venue.features.find((f) => f.type === "mandap" && isRect(f));
  if (anchor) {
    const what = anchor.type === "stage" ? "Stage" : "Mandap";
    const side = table.x < anchor.x! ? "leftOf" : table.x > anchor.x! + anchor.w! ? "rightOf" : "frontOf";
    parts.push(t(`lm.${side}${what}` as Key));
  }
  return parts.join(", ") || fallback;
}

/**
 * The part of the venue around one table, as a small venue of its own (same shape, shifted
 * coordinates), so any floor plan component draws it zoomed in. Things outside the window are
 * dropped; stages and other areas are cut at its edge.
 */
export function cropVenue(venue: Venue, around: Pick<Table, "x" | "y">, spanW = 26, spanH = 18): Venue {
  const w = Math.min(spanW, venue.size.w);
  const h = Math.min(spanH, venue.size.h);
  const x0 = Math.min(Math.max(around.x - w / 2, 0), venue.size.w - w);
  const y0 = Math.min(Math.max(around.y - h / 2, 0), venue.size.h - h);
  const inside = (x: number, y: number, pad = 0) => x >= x0 - pad && x <= x0 + w + pad && y >= y0 - pad && y <= y0 + h + pad;

  const features: Feature[] = [];
  for (const f of venue.features) {
    if (f.type === "open_side") {
      if (!f.from || !f.to || !inside(f.from[0], f.from[1]) && !inside(f.to[0], f.to[1])) {
        // Keep a side that runs straight along the window (the usual case: one whole edge of the lawn).
        if (!f.from || !f.to) continue;
        const vertical = f.from[0] === f.to[0] && f.from[0] >= x0 && f.from[0] <= x0 + w;
        const level = f.from[1] === f.to[1] && f.from[1] >= y0 && f.from[1] <= y0 + h;
        if (!vertical && !level) continue;
      }
      const clamp = ([x, y]: [number, number]): [number, number] => [Math.min(Math.max(x, x0), x0 + w) - x0, Math.min(Math.max(y, y0), y0 + h) - y0];
      const [from, to] = [clamp(f.from), clamp(f.to)];
      if (from[0] !== to[0] || from[1] !== to[1]) features.push({ ...f, from, to });
    } else if (isRect(f)) {
      const left = Math.max(f.x!, x0);
      const top = Math.max(f.y!, y0);
      const right = Math.min(f.x! + f.w!, x0 + w);
      const bottom = Math.min(f.y! + f.h!, y0 + h);
      if (right - left <= 0.5 || bottom - top <= 0.5) continue;
      // A sliver of a stage has no room for its name: keep the shape, drop the words.
      const sliver = right - left < 5 || bottom - top < 2;
      features.push({ ...f, x: left - x0, y: top - y0, w: right - left, h: bottom - top, ...(sliver ? { label: "" } : {}) });
    } else if (inside(f.x ?? 0, f.y ?? 0)) {
      features.push({ ...f, x: (f.x ?? 0) - x0, y: (f.y ?? 0) - y0 });
    }
  }
  return {
    ...venue,
    size: { w, h },
    tables: venue.tables.filter((tb) => inside(tb.x, tb.y, -0.6)).map((tb) => ({ ...tb, x: tb.x - x0, y: tb.y - y0 })),
    features,
  };
}
