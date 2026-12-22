// Every type in contract Section 7, copied as-is (docs/handoff/00_SHARED_CONTRACT.md).
// Created by Person D with the UI shell so everyone compiles; Person A owns this file.
// JSON is camelCase everywhere: DynamoDB items, API bodies and these types match 1:1.

// ---------- Event & venue ----------
export type VenueType = "open_lawn" | "tent" | "banquet_hall" | "farmhouse" | "rooftop";
export interface Event {
  id: string;                 // short uuid, e.g. "e7f3k2"
  name: string;               // "Sharma–Verma Wedding"
  date: string;               // "YYYY-MM-DD"
  ownerSub: string;           // Cognito sub of the coordinator
  venue: Venue;
  dinnerStart: string;        // "HH:MM" IST
  dinnerEnd: string;
  planVersion: number;        // 0 = no plan yet
  pendingChanges: number;     // guest edits since last plan (leaving time, needs, …)
  demoMode: boolean;
  createdAt: string;          // ISO
}
export interface Venue {
  name: string; type: VenueType;
  location: { lat: number; lng: number; city: string };
  size: { w: number; h: number };            // metres
  eventStart: string; pheraMuhurat: string;  // "HH:MM"
  tables: Table[]; features: Feature[];
}
export interface Table {
  id: string;            // "T01".."T40"
  x: number; y: number;  // centre, metres
  seats: number;         // usually 10
  wheelchairSlots: number;
  locked: boolean;       // VIP table: solver keeps current/fixed assignments
  buffer: boolean;       // backup table: left empty by the solver, used for latecomers/standby
  singles: boolean;      // singles table (only singlesOptIn guests)
}
export type FeatureType = "gate" | "open_side" | "stage" | "mandap" | "dj_speaker" | "dance_floor" | "buffet"
  | "heater" | "angithi" | "bonfire" | "washroom" | "ramp" | "pillar" | "entrance_kiosk";
export interface Feature {
  id: string; type: FeatureType;
  x?: number; y?: number;          // point features / top-left of rectangles
  w?: number; h?: number;          // rectangles: stage, mandap, dance_floor, buffet
  r?: number;                      // pillar radius
  from?: [number, number]; to?: [number, number];  // open_side segment
  open?: boolean;                  // gate
  kind?: "electric" | "gas" | "coal";  // heater; angithi = coal; bonfire = wood
  kw?: number;                     // heater power
  db?: number;                     // dj_speaker loudness at 1 m (default 105)
  portable?: boolean;              // heater can be moved by a fix
  counters?: ("main" | "jain" | "kids")[];  // buffet
  label?: string;
}

// ---------- Guests ----------
export type Need = "wheelchair" | "asthma" | "pregnant" | "infant" | "hearing" | "elderly_frail" | "diet_jain" | "diet_kids";
export type Leaving = "after_dinner" | "after_pheras" | "all_night" | string; // or "HH:MM"
export type GuestStatus = "expected" | "arrived" | "held" | "released" | "no_show";
export type AgeBand = "0-12" | "13-17" | "18-25" | "26-35" | "36-50" | "51-65" | "66+";
export interface Guest {
  id: string;            // "g001"
  token: string;         // 22-char random url-safe; used in guest links and QR codes
  eventId: string;
  name: string; nameHi: string;        // Devanagari name (Bedrock fills on import)
  familyId: string;                    // "sharma-1"
  side: "bride" | "groom";
  age: number; gender: "f" | "m" | "o";
  needs: Need[];
  knows: string[];                     // guest ids known OUTSIDE own family
  traits: { city: string | null; work: string | null; college: string | null; ageBand: AgeBand };
  singlesOptIn: boolean;               // ONLY true if the guest said yes
  vipLock: boolean;                    // never released by seat holds
  expectedArrival: string;             // "HH:MM"
  leaving: Leaving;                    // guest or coordinator can edit
  homeArea: string | null;
  homeLatLng: { lat: number; lng: number } | null;
  hasCar: boolean;
  email: string | null;
  lang: "hi" | "en";
  rsvp: "yes" | "no" | "maybe";
  tableId: string | null;              // current assignment (mirrors latest plan)
  status: GuestStatus;
}

// ---------- Rules ----------
export type RuleKind = "apart" | "together" | "same_table" | "prefer_near" | "prefer_far" | "fixed_table";
export interface Rule {
  id: string;                // "r01"
  kind: RuleKind;
  guests: string[];          // apart: exactly 2; same_table: 2+; prefer_*: 1+; fixed_table: 1+
  family?: string;           // together: familyId
  feature?: string;          // prefer_near / prefer_far: feature id
  tableId?: string;          // fixed_table
  hard: boolean;             // true = must; false = prefer
  outOfSight?: boolean;      // apart only: also not visible from each other
  weight: number;            // 1..10 (soft rules)
  source: string;            // the original Hinglish text
  confidence: number;        // 0..1 from Bedrock
}

// ---------- Scores ----------
export interface TableScore { warmth: number; noise: number; smoke: number } // °C feels-like, dB, 0..1
export interface WeatherHour { t: number; wind: number; windFrom: number; vis: number; humidity: number } // °C, km/h, degrees, metres, %
export interface Plume { source: string; x: number; y: number; dirTo: number; len: number; halfAngle: number }
export interface Warning { code: "CO_RISK" | "KIDS_NEAR_FLAME" | "FOG" | "HIGH_WIND"; message: string; featureId?: string; tableId?: string }
export interface Scores { hour: number; weather: WeatherHour; tables: Record<string, TableScore>; plumes: Plume[]; warnings: Warning[] }
// hour: integer 18..26 (24 = 00:00, 25 = 01:00, 26 = 02:00 next day)

// ---------- Plan ----------
export interface Plan {
  version: number;
  status: "solving" | "done" | "failed";
  mode: "full" | "replan";
  relaxed: boolean;                       // true if the fallback model was used
  assign: Record<string, string>;         // guestId -> tableId
  moved: string[];                        // guests whose table changed vs previous version
  metrics: { knowsNobody: number; warmSeatsToPriorityPct: number; feudsSeparated: number; solveSeconds: number; objective: number };
  reasons: Record<string, string[]>;      // solver facts per guest, e.g. ["warmest table with wheelchair space", "next to daughter"]
  explanations: Record<string, string>;   // Bedrock one-liners (Hinglish), filled by Explain step
  createdAt: string; error?: string;
}

// ---------- Live night ----------
export interface Hold {
  guestId: string; familyId: string; tableId: string;
  state: "asking" | "waiting_eta" | "arrived" | "released" | "locked";
  attempt: number; etaMin?: number; until?: string;  // ISO
  taskToken?: string; executionArn: string; updatedAt: string;
}
export interface Offer {
  id: string; tableId: string; seats: number;
  offeredTo: string[];          // guest ids (top 3 standby)
  acceptedBy: string | null; createdAt: string; expiresAt: string;
}
export interface Feedback { tableId: string; type: "cold" | "loud" | "access"; token: string | null; ts: string }
export interface Fix {
  id: string;
  kind: "shawls" | "heater_move" | "swap" | "chair" | "wheelchair_space" | "replan_guest";
  text: string; textHi?: string;
  params: Record<string, unknown>;  // shawls:{count} heater_move:{featureId,dx,dy,gainC} swap:{a,b,fromTable,toTable} chair:{count} replan_guest:{guestId}
  effort: 1 | 2 | 3;                // 1 = easiest
  needsConsent: boolean;            // swap only
}
export interface Alert { tableId: string; counts: { cold: number; loud: number; access: number }; fixes: Fix[]; status: "open" | "resolved"; updatedAt: string }
export interface Swap { id: string; a: string; b: string; fromTable: string; toTable: string; state: "pending" | "accepted" | "declined"; createdAt: string }
export interface Ride {
  id: string; guests: string[]; leaveAt: string; gateId: string;
  driverId: string | null; area: string; direction: "N"|"NE"|"E"|"SE"|"S"|"SW"|"W"|"NW";
  distanceKm: number; fogAdvice: string | null;
}
export interface VoiceQuery {
  id: string; eventId: string;
  status: "uploaded" | "transcribing" | "thinking" | "ask_which" | "done" | "failed";
  transcript?: string; intent?: "table" | "dinner" | "ride" | "cold" | "photo" | "other";
  guestId?: string | null;
  candidates?: { guestId: string; name: string; hint: string }[];  // when ask_which
  answerText?: string; answerTextHi?: string; audioUrl?: string;   // presigned GET for the mp3
  error?: string;
}

// ---------- Guest page view (GET /g/{token}) ----------
export type Prompt =
  | { type: "hold"; text: string }                                   // show Coming 20 / Coming 45+ / Not coming
  | { type: "offer"; offerId: string; tableId: string; text: string } // show Accept
  | { type: "swap"; swapId: string; text: string }                    // show Yes / No
  | { type: "moved"; text: string };
export interface GuestView {
  guest: Pick<Guest, "id" | "name" | "nameHi" | "tableId" | "leaving" | "expectedArrival" | "status" | "lang">;
  event: { id: string; name: string; date: string; venueName: string; dinnerStart: string };
  table: { id: string; x: number; y: number; landmark: string } | null; // "near Heater 2, left of the stage"
  venue: Venue;               // for the mini-map
  ride: Ride | null;
  prompts: Prompt[];
}
