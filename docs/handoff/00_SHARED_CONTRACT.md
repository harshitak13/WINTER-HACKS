# 00 · Shared Contract: Shaadi Sorted 🔥

**Every AI assistant on the team must read this file before writing code.** It defines the data shapes, API, shared code, AWS conventions and schedule that all four parts depend on. If your person brief and this file disagree, **this file wins**. Don't change anything here without telling the team; Person A owns this file.

---

## 1. What we are building

**Shaadi Sorted** (*400 guests. Zero drama.*) is a seating planner for big Indian **winter weddings** (≈400 guests) that keeps working **during** the wedding.

- **Venue model:** gates, open sides, heaters, angithis/bonfires, DJ, dance floor, stage, mandap, buffet counters, washrooms, ramps, pillars, entrance kiosk. Venue type: open lawn / tent / banquet hall / farmhouse / rooftop.
- **Tonight's weather** (Open-Meteo: temperature, wind speed and direction, visibility) → every table gets a **warmth (°C), noise (dB) and smoke (0–1)** score per hour, 6 PM–2 AM. Safety warnings: carbon monoxide risk (coal/gas heaters inside a tent or hall), kids near open flames, fog.
- **Rules in Hinglish** ("Bunty mama aur Pappu chacha alag, Nani ko stage ke paas") → Amazon Bedrock → structured rules the user confirms.
- **OR-Tools CP-SAT solver:** families together, capacity, wheelchair space, feuding pairs apart **and out of sight**, elders and infants warm and quiet, asthma/infant/pregnant guests out of smoke, **early leavers near the exit**, pheras-stayers near the mandap, elders near washrooms, diet near the right counter, **singles table (opt-in only)**, and **nobody alone** (≥ 2 known people outside their own family at the table, or ≥ 1 person with something in common).
- **Late RSVP → re-plan that moves as few guests as possible.**
- **During the wedding:** gate **check-in**. A guest not arrived 30 min after their expected time → **seat hold** ("Are you coming?" → keep the seat until their ETA, longer in fog → or release it to the **standby list**, first to accept wins). VIP seats are never released; latecomers whose seat was released get a **backup seat**.
- **Table QR:** guests tap 🥶 too cold / 🔊 too loud / ♿ need a chair or wheelchair space → alerts → smallest fix (shawls → move a heater → seat swap with consent; chair / wheelchair space / re-seat for ♿).
- **Guest page:** my table + mini-map, dinner time, **when I'm leaving** (guest can set it), ride home, prompts (are you coming / seat offer / swap request / you were moved).
- **Rides home:** grouped by leaving time and direction, ≤ 4 per car, elders with a younger guest, fog-aware departure advice.
- **Dadi voice kiosk:** "Mera table kahan hai?" → Transcribe (hi-IN) → Bedrock → guest lookup → Polly Hindi answer. Also answers dinner / ride / "bahut thand hai" (logs a cold report).

---

> **Naming note:** the app is called **Shaadi Sorted** (repo `shaadi-sorted`). Internal code names keep the short prefix **`kb`** (Python package `kb`, stacks `kb-<name>` / `kb-prod`, bucket `kb-data-…`, event source `kb.plan`). Don't rename them.

## 2. How to use these docs with an AI assistant

1. Commit `docs/handoff/*` to the repo (Person A does this in the first branch).
2. Each person opens the repo in their AI coding tool and says:
   > Read `docs/handoff/00_SHARED_CONTRACT.md` and `docs/handoff/<your file>.md`. Implement only the branch `<branch name>` exactly as specified. Only create or edit files listed as mine (or my marked section of `backend/template.yaml`). Use the shapes, endpoints and function signatures from the contract exactly. Write the tests listed. Then show me how to run them.
3. **One branch at a time**, in the order in your brief. Create the branch from the latest `main`, open a PR, merge, then start the next one.
4. If something you need from a teammate isn't merged yet, **use the mocks/sample data** (Section 11.4 and `data/sample_event.json`) and keep going. Never wait idle.

---

## 3. Team, branches, merge order, schedule

| Person | Part | Branch prefix | Brief |
|---|---|---|---|
| **A** | Venue, weather, rides, **AWS base + deployment** | `venue/` | `A_venue_weather_deploy.md` |
| **B** | Guests, Bedrock AI, Dadi voice | `ai/` | `B_guests_ai_voice.md` |
| **C** | Solver, planning workflows, fixes & standby | `solver/` | `C_solver_planning.md` |
| **D** | **UI shell**, guest page, check-in, seat holds, feedback, dashboard | `live/` | `D_live_night_ui.md` |

### Schedule (IST). Merge in the listed order within each slot.
| Slot | A | B | C | D | Merge order / deadline |
|---|---|---|---|---|---|
| **Thu night** | `venue/setup-infra` | `ai/sample-data` | `solver/core` (local only, may continue Fri AM) | `live/ui-shell` | A 11:30 PM → D 12:15 AM → B 12:45 AM |
| **Fri AM** | `venue/venue-api` | `ai/guest-import` | `solver/core` | `live/guest-page` | A 11 → B 12 → C 12:30 → D 1 PM |
| **Fri PM** | `venue/weather-scores` → `venue/editor-ui` | `ai/rules` | `solver/plan-stepfn` → `solver/plan-ui` | `live/checkin` | A scores 4 PM · B 6 PM · C stepfn 7 PM · A ui 8 PM · C ui 9 PM · D 9 PM |
| ✅ **Fri 9 PM** | **Core works on the deployed site: Solve → floor plan with real weather** | | | | |
| **Sat AM** | `venue/rides-fog` | `ai/explain` | `solver/replan-sight-singles` | `live/seat-hold` | A 12:30 → B 1 → C 1:30 → D 2 PM |
| **Sat PM** | `venue/ci-deploy` | `ai/voice-kiosk` | `solver/fixes-standby` | `live/feedback-alerts` → `live/dashboard` | **C 6 PM first** → A 8 → B 9 → D feedback 9:30 → D dashboard 11 PM |
| 🔒 **Sat 11 PM** | **No new features after this** | | | | |
| **Sun** | `venue/polish`, video edit, **submit** | `ai/polish`, README + writeup | `solver/polish`, architecture diagram | `live/polish`, demo data + full test | Submit by **10 PM** |

After merging, post in the team chat: "✅ `<branch>` merged, `<next person>` you're up."

### Git rules
- Start from latest `main`: `git checkout main`, `git pull`, `git checkout -b <branch>` (in Windows PowerShell 5.1 run these as separate lines, since `&&` isn't supported).
- Before the PR: `git pull --rebase origin main`.
- PR title: `<prefix>: <what>`. CI must pass. Commit small and often (the history must show work on Dec 17–20).
- **Never commit secrets** (`.env*`, AWS keys).

---

## 4. Repo layout and owners

```
shaadi-sorted/
├── .github/workflows/ci.yml, deploy-backend.yml          A
├── .gitignore, CODEOWNERS, amplify.yml                    A
├── README.md                                              B
├── docs/
│   ├── handoff/*.md                                       A (this contract), each person their brief
│   ├── api.md                                             A
│   └── architecture.png                                   C
├── data/
│   ├── generate_guests.py, sample_event.json              B
│   └── venues/open_lawn_40.json, tent_25.json             A
├── backend/
│   ├── template.yaml        A owns; sections "# ===== B =====", "# ===== C =====", "# ===== D =====" edited by B, C, D
│   ├── samconfig.toml       A
│   ├── requirements-dev.txt A  (pytest, moto[dynamodb,s3,stepfunctions], boto3)
│   ├── layers/common/requirements.txt                     A
│   ├── layers/common/kb/          ← shared Python package "kb", deployed as a Lambda layer
│   │   ├── __init__.py, models.py, db.py, http.py, clients.py, geometry.py, weather.py, scoring.py   A
│   │   ├── bedrock.py                                     B
│   │   ├── seating/__init__.py, fixes.py, standby.py      C
│   │   └── notify.py, feedback.py                         D
│   ├── functions/
│   │   ├── venue/ scores/ rides/                          A
│   │   ├── guests/ rules/ explain/ voice/                 B
│   │   ├── solver/ (container) plan_api/ fixes_api/       C
│   │   └── guest_page/ checkin/ holds/ feedback/          D
│   ├── statemachines/
│   │   ├── plan_seating.asl.json, replan.asl.json         C
│   │   └── seat_hold.asl.json                             D
│   ├── prompts/*.md, prompts/tests/*.json                 B
│   └── tests/test_<area>_*.py                             each owner
└── frontend/
    ├── package.json, vite.config.ts, tailwind.config.js, postcss.config.js, index.html, tsconfig*.json, .env.example   D
    └── src/
        ├── main.tsx, App.tsx, index.css                   D
        ├── types.ts                                       A
        ├── api/client.ts                                  D
        ├── api/venue.ts                                   A
        ├── api/guests.ts, rules.ts, voice.ts              B
        ├── api/plan.ts, alerts.ts                         C
        ├── api/live.ts                                    D
        ├── mocks/index.ts                                 D;  mocks/venue.ts A · mocks/guests.ts B · mocks/plan.ts C · mocks/live.ts D
        ├── auth/Login.tsx, auth/RequireAuth.tsx           D
        ├── components/ui/*, Layout.tsx                    D
        ├── components/floorplan/FloorPlanCanvas.tsx, HeatLayer.tsx, SmokePlume.tsx, TimeSlider.tsx, MiniMap.tsx   A
        ├── components/floorplan/GuestLayer.tsx, MovedHighlight.tsx   C
        ├── components/RulesChat.tsx, WhySeatPanel.tsx     B
        └── pages/
            ├── Events.tsx, VenueEditor.tsx, Rides.tsx     A
            ├── Guests.tsx, Kiosk.tsx                      B
            ├── Plan.tsx                                   C
            └── GuestPage.tsx, TablePage.tsx, Checkin.tsx, Dashboard.tsx   D
```

---

## 5. Tech and versions

| Area | Choice |
|---|---|
| Backend | Python **3.12**, `arm64` Lambdas (solver: container image, x86_64 is fine), boto3 from the runtime |
| Solver | `ortools` 9.x (CP-SAT) in the container image |
| Voice fuzzy match | `rapidfuzz` (in `functions/voice/requirements.txt`) |
| Tests | `pytest`, `moto` for DynamoDB/S3 where needed; pure functions tested directly |
| IaC | **AWS SAM**; build with `sam build --use-container` |
| Frontend | **React 18 + Vite 5 + TypeScript**, Tailwind CSS 3, shadcn/ui-style components, **react-konva** + konva, **@tanstack/react-query v5**, **react-router-dom v6**, **aws-amplify v6** + `@aws-amplify/ui-react` (auth only), `qrcode.react`, `html5-qrcode`, `sonner` (toasts) |
| Weather | Open-Meteo forecast API (free, no key) |
| Node | 20 LTS |

---

## 6. AWS conventions

- **Region:** `ap-south-1` (Mumbai). Bedrock: use the Claude model/inference-profile ID shown in the Bedrock console for your region (APAC cross-region profile if needed). It's passed as SAM parameter `BedrockModelId`, never hard-coded.
- **Stacks:** each person deploys their own test copy: `sam deploy --stack-name kb-<name> --resolve-s3 --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND`. Production is `kb-prod`, deployed **only by CI from `main`** (Person A).
- **SAM parameters:** `Stage` (dev|prod), `BedrockModelId`, `SesFrom` (verified SES email), `FrontendUrl` (Amplify URL, or `http://localhost:5173`), `DemoMode` (`true`|`false`, default `true`).
- **Template sections:** A writes the base (Globals, Parameters, API, Cognito, DynamoDB, S3, layer, Location, A's functions, Outputs). B, C, D add resources **only** inside their own marked section. Each function declares its own `HttpApi` events with `ApiId: !Ref HttpApi`. Public routes set `Auth: { Authorizer: NONE }`.
- **Globals.Function.Environment.Variables** (A defines; available to every function):
  `TABLE_NAME`, `BUCKET_NAME`, `BEDROCK_MODEL_ID`, `SES_FROM`, `FRONTEND_URL`, `DEMO_MODE`, `PLACE_INDEX`, `EVENT_BUS` (= `default`).
  Functions that need more (state machine ARNs, scheduler role) add them in their own definition.
- **S3 bucket name** is fixed: `!Sub "kb-data-${AWS::StackName}-${AWS::AccountId}"`. Always use this string (never `!Ref DataBucket`) in env vars and policies, to avoid a circular dependency with B's S3-triggered voice function.
- **Layers are not in Globals.** Every zip function lists `Layers: [!Ref CommonLayer]` itself and imports `from kb import ...`. The solver container copies `layers/common/kb` into its image (see C's brief).
- **Names:** logical IDs in PascalCase with an owner-area prefix: `VenueFunction`, `GuestsFunction`, `SolverFunction`, `SeatHoldStateMachine`, …
- **Outputs** (A): `ApiUrl`, `UserPoolId`, `UserPoolClientId`, `BucketName`. Others may add outputs in their section.
- **Cost safety:** DynamoDB on-demand, S3 lifecycle (delete `voice/` after 3 days), $10 AWS Budget alarm (A, in the console).

---

## 7. Data model (JSON is camelCase everywhere: Python dicts, DynamoDB items, API, TypeScript)

```ts
// ---------- Event & venue ----------
type VenueType = "open_lawn" | "tent" | "banquet_hall" | "farmhouse" | "rooftop";
interface Event {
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
interface Venue {
  name: string; type: VenueType;
  location: { lat: number; lng: number; city: string };
  size: { w: number; h: number };            // metres
  eventStart: string; pheraMuhurat: string;  // "HH:MM"
  tables: Table[]; features: Feature[];
}
interface Table {
  id: string;            // "T01".."T40"
  x: number; y: number;  // centre, metres
  seats: number;         // usually 10
  wheelchairSlots: number;
  locked: boolean;       // VIP table: solver keeps current/fixed assignments
  buffer: boolean;       // backup table: left empty by the solver, used for latecomers/standby
  singles: boolean;      // singles table (only singlesOptIn guests)
}
type FeatureType = "gate" | "open_side" | "stage" | "mandap" | "dj_speaker" | "dance_floor" | "buffet"
  | "heater" | "angithi" | "bonfire" | "washroom" | "ramp" | "pillar" | "entrance_kiosk";
interface Feature {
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
type Need = "wheelchair" | "asthma" | "pregnant" | "infant" | "hearing" | "elderly_frail" | "diet_jain" | "diet_kids";
type Leaving = "after_dinner" | "after_pheras" | "all_night" | string; // or "HH:MM"
type GuestStatus = "expected" | "arrived" | "held" | "released" | "no_show";
type AgeBand = "0-12" | "13-17" | "18-25" | "26-35" | "36-50" | "51-65" | "66+";
interface Guest {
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
type RuleKind = "apart" | "together" | "same_table" | "prefer_near" | "prefer_far" | "fixed_table";
interface Rule {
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
interface TableScore { warmth: number; noise: number; smoke: number } // °C feels-like, dB, 0..1
interface WeatherHour { t: number; wind: number; windFrom: number; vis: number; humidity: number } // °C, km/h, degrees, metres, %
interface Plume { source: string; x: number; y: number; dirTo: number; len: number; halfAngle: number }
interface Warning { code: "CO_RISK" | "KIDS_NEAR_FLAME" | "FOG" | "HIGH_WIND"; message: string; featureId?: string; tableId?: string }
interface Scores { hour: number; weather: WeatherHour; tables: Record<string, TableScore>; plumes: Plume[]; warnings: Warning[] }
// hour: integer 18..26 (24 = 00:00, 25 = 01:00, 26 = 02:00 next day)

// ---------- Plan ----------
interface Plan {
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
interface Hold {
  guestId: string; familyId: string; tableId: string;
  state: "asking" | "waiting_eta" | "arrived" | "released" | "locked";
  attempt: number; etaMin?: number; until?: string;  // ISO
  taskToken?: string; executionArn: string; updatedAt: string;
}
interface Offer {
  id: string; tableId: string; seats: number;
  offeredTo: string[];          // guest ids (top 3 standby)
  acceptedBy: string | null; createdAt: string; expiresAt: string;
}
interface Feedback { tableId: string; type: "cold" | "loud" | "access"; token: string | null; ts: string }
interface Fix {
  id: string;
  kind: "shawls" | "heater_move" | "swap" | "chair" | "wheelchair_space" | "replan_guest";
  text: string; textHi?: string;
  params: Record<string, unknown>;  // shawls:{count} heater_move:{featureId,dx,dy,gainC} swap:{a,b,fromTable,toTable} chair:{count} replan_guest:{guestId}
  effort: 1 | 2 | 3;                // 1 = easiest
  needsConsent: boolean;            // swap only
}
interface Alert { tableId: string; counts: { cold: number; loud: number; access: number }; fixes: Fix[]; status: "open" | "resolved"; updatedAt: string }
interface Swap { id: string; a: string; b: string; fromTable: string; toTable: string; state: "pending" | "accepted" | "declined"; createdAt: string }
interface Ride {
  id: string; guests: string[]; leaveAt: string; gateId: string;
  driverId: string | null; area: string; direction: "N"|"NE"|"E"|"SE"|"S"|"SW"|"W"|"NW";
  distanceKm: number; fogAdvice: string | null;
}
interface VoiceQuery {
  id: string; eventId: string;
  status: "uploaded" | "transcribing" | "thinking" | "ask_which" | "done" | "failed";
  transcript?: string; intent?: "table" | "dinner" | "ride" | "cold" | "photo" | "other";
  guestId?: string | null;
  candidates?: { guestId: string; name: string; hint: string }[];  // when ask_which
  answerText?: string; answerTextHi?: string; audioUrl?: string;   // presigned GET for the mp3
  error?: string;
}

// ---------- Guest page view (GET /g/{token}) ----------
type Prompt =
  | { type: "hold"; text: string }                                   // show Coming 20 / Coming 45+ / Not coming
  | { type: "offer"; offerId: string; tableId: string; text: string } // show Accept
  | { type: "swap"; swapId: string; text: string }                    // show Yes / No
  | { type: "moved"; text: string };
interface GuestView {
  guest: Pick<Guest, "id" | "name" | "nameHi" | "tableId" | "leaving" | "expectedArrival" | "status" | "lang">;
  event: { id: string; name: string; date: string; venueName: string; dinnerStart: string };
  table: { id: string; x: number; y: number; landmark: string } | null; // "near Heater 2, left of the stage"
  venue: Venue;               // for the mini-map
  ride: Ride | null;
  prompts: Prompt[];
}
```

**Python:** `kb/models.py` provides `TypedDict`s with the same names and fields, plus helpers `age_band(age) -> AgeBand`, `new_id(prefix) -> str`, `new_token() -> str`, `leaving_to_hour(leaving, event) -> float` (`after_dinner` → dinnerEnd, `after_pheras` → pheraMuhurat + 1 h, `all_night` → 26, "HH:MM" → hour where times before 12:00 count as next day: "01:30" → 25.5).

---

## 8. DynamoDB: one table (`TABLE_NAME`)

`PK` (string), `SK` (string), `ttl` (number, optional), stream `NEW_AND_OLD_IMAGES`.
**GSI1:** `GSI1PK` / `GSI1SK` (used for guest tokens and the owner's events).

| Item | PK | SK | GSI1PK / GSI1SK | Owner |
|---|---|---|---|---|
| Event | `EVENT#{e}` | `META` | `OWNER#{sub}` / `EVENT#{e}` | A |
| Guest | `EVENT#{e}` | `GUEST#{g}` | `TOKEN#{token}` / `GUEST` | B |
| Rules (one item) | `EVENT#{e}` | `RULES` | | B |
| Scores | `EVENT#{e}` | `SCORE#H{hour}` | | A |
| Plan | `EVENT#{e}` | `PLAN#{version:04d}` | | C |
| Hold | `EVENT#{e}` | `HOLD#{g}` | `HOLDTOKEN#{guestToken}` / `HOLD` | D |
| Offer | `EVENT#{e}` | `OFFER#{o}` | `OFFER#{o}` / `OFFER` | C |
| Swap | `EVENT#{e}` | `SWAP#{s}` | `SWAP#{s}` / `SWAP` | C |
| Feedback | `EVENT#{e}` | `FB#{tableId}#{isoTs}` (ttl +30 min) | | D |
| Rate limit | `EVENT#{e}` | `FBRL#{tokenOrIp}#{tableId}` (ttl +5 min) | | D |
| Alert | `EVENT#{e}` | `ALERT#{tableId}` | | D writes, C's fixes compute |
| Check-in log | `EVENT#{e}` | `CHECKIN#{g}` | | D |
| Rides cache | `EVENT#{e}` | `RIDES` (ttl +2 min) — `{rides, advice}` | | A (B's voice reads it) |
| Voice query | `VOICE#{id}` | `META` (ttl +1 day) | | B |

Store numbers as `Decimal` in DynamoDB. `kb.db` converts floats ↔ Decimal automatically, so callers always use plain `float`/`int`.

---

## 9. API (HTTP API; base URL = stack output `ApiUrl`)

Auth: **coord** = Cognito JWT (ID token in `Authorization: Bearer …`); **public** = no auth (guest token in the path/body is the credential).
All bodies are JSON. Errors: `{ "error": "message" }` with status 400/403/404/409/429/500.

| Method & path | Auth | Owner | Request → Response |
|---|---|---|---|
| `GET /venue-templates` | coord | A | → `{ templates: {id,name,type,tables:number}[] }` |
| `GET /venue-templates/{id}` | coord | A | → `Venue` |
| `POST /events` | coord | A | `{ name, date, templateId, dinnerStart?, dinnerEnd? }` → `Event` |
| `GET /events` | coord | A | → `{ events: Event[] }` (owner's) |
| `GET /events/{e}` | coord | A | → `Event` |
| `PUT /events/{e}/venue` | coord | A | `Venue` → `Event` (invalidates cached scores) |
| `GET /events/{e}/scores?hour=22` | coord | A | → `Scores` (computed + cached) |
| `GET /events/{e}/rides` | coord | A | → `{ rides: Ride[], advice: string[] }` |
| `GET /events/{e}/guests` | coord | B | → `{ guests: Guest[] }` |
| `POST /events/{e}/guests:bulk` | coord | B | `{ guests: Partial<Guest>[] }` → `{ guests: Guest[] }` (fills id, token, nameHi, ageBand, defaults) |
| `PATCH /events/{e}/guests/{g}` | coord | B | `Partial<Guest>` → `Guest` (increments `pendingChanges` if leaving/needs/knows changed) |
| `DELETE /events/{e}/guests/{g}` | coord | B | → `{ ok: true }` |
| `POST /events/{e}/guests:load-sample` | coord | B | `{}` → `{ guests: number, rules: number }` (loads the 400-guest sample wedding + rules, for demos) |
| `POST /events/{e}/guests:clean` | coord | B | `{ text }` → `{ guests: Partial<Guest>[], warnings: string[] }` |
| `POST /events/{e}/rules:parse` | coord | B | `{ text }` → `{ rules: Rule[], unmatchedNames: string[] }` |
| `GET /events/{e}/rules` · `PUT /events/{e}/rules` | coord | B | `{ rules: Rule[] }` |
| `POST /voice` | public | B | `{ eventId }` → `{ voiceId, uploadUrl, contentType: "audio/webm" }` |
| `GET /voice/{id}` | public | B | → `VoiceQuery` |
| `POST /voice/{id}/choose` | public | B | `{ guestId }` → `VoiceQuery` (answers for the chosen guest) |
| `POST /events/{e}/solve` | coord | C | `{}` → `{ executionArn, planVersion }` |
| `GET /events/{e}/plan[?version=n]` | coord | C | → `Plan` (404 if none) |
| `POST /events/{e}/rsvp` | coord | C | `{ guests: Partial<Guest>[] }` → `{ executionArn, planVersion }` (adds guests then re-plans) |
| `POST /events/{e}/replan` | coord | C | `{ reason }` → `{ executionArn, planVersion }` |
| `GET /events/{e}/alerts` | coord | C | → `{ alerts: Alert[] }` |
| `POST /events/{e}/alerts/{tableId}/apply` | coord | C | `{ fixId }` → `{ ok, swap?: Swap, executionArn?: string }` |
| `POST /offers/{o}/accept` | public | C | `{ token }` → `{ ok: true, tableId }` or 409 |
| `POST /swaps/{s}/reply` | public | C | `{ token, yes }` → `{ state }` |
| `GET /g/{token}` | public | D | → `GuestView` |
| `PATCH /g/{token}` | public | D | `{ leaving?, expectedArrival? }` → `GuestView` (increments `pendingChanges`) |
| `POST /checkin` | public | D | `{ token }` → `{ guest: Guest, seatChanged: { tableId: string } | null }` |
| `POST /events/{e}/checkins:simulate` | coord | D | `{ exceptGuestIds?: string[] }` → `{ arrived: number }` (demo: checks in everyone except a few late guests) |
| `GET /events/{e}/checkins` | coord | D | → `{ arrived: number, expected: number, recent: {guestId,name,at}[] }` |
| `POST /hold/{token}/reply` | public | D | `{ coming: boolean, etaMin?: number }` → `{ state }` |
| `GET /events/{e}/holds` | coord | D | → `{ holds: Hold[], offers: Offer[] }` |
| `POST /events/{e}/holds:check-now` | coord | D | `{}` → `{ started: number }` (demo: starts SeatHold for every guest not yet arrived whose expected arrival + 30 min has passed, or all of them in demo mode) |
| `POST /events/{e}/tables/{t}/feedback` | public | D | `{ type, token? }` → `{ ok: true }` or 429 |

Person A keeps `docs/api.md` in sync with this table.

---

## 10. Shared Python code (`backend/layers/common/kb`): exact signatures

```python
# kb/clients.py (A): cached boto3 clients
def table(): ...            # boto3 DynamoDB Table resource for TABLE_NAME
def s3(): ...; def sfn(): ...; def bedrock_runtime(): ...; def transcribe(): ...; def polly(): ...
def ses(): ...; def scheduler(): ...; def events(): ...; def location(): ...

# kb/models.py (A): TypedDicts from Section 7 + helpers
def age_band(age: int) -> str
def new_id(prefix: str) -> str            # "e"+6 chars, "o"+8 chars, …
def new_token() -> str                    # secrets.token_urlsafe(16)
def leaving_to_hour(leaving: str, event: dict) -> float
def hhmm_to_hour(hhmm: str) -> float      # "19:30" -> 19.5; "01:30" -> 25.5

# kb/db.py (A): all DynamoDB access goes through here
def get_event(e: str) -> dict | None
def put_event(event: dict) -> None
def list_events_for_owner(sub: str) -> list[dict]
def update_event(e: str, **fields) -> dict
def incr_event(e: str, field: str, by: int = 1) -> int
def list_guests(e: str) -> list[dict]
def get_guest(e: str, g: str) -> dict | None
def get_guest_by_token(token: str) -> dict | None
def put_guests(guests: list[dict]) -> None          # batch, sets GSI1 keys
def update_guest(e: str, g: str, **fields) -> dict
def delete_guest(e: str, g: str) -> None
def get_rules(e: str) -> list[dict]
def put_rules(e: str, rules: list[dict]) -> None
def get_scores(e: str, hour: int) -> dict | None
def put_scores(e: str, scores: dict) -> None
def get_plan(e: str, version: int | None = None) -> dict | None   # None = latest
def put_plan(e: str, plan: dict) -> None
def next_plan_version(e: str) -> int               # atomic counter on the event
def put_item(pk: str, sk: str, data: dict, ttl_seconds: int | None = None, gsi1: tuple[str, str] | None = None) -> None
def put_item_if_absent(pk: str, sk: str, data: dict, ttl_seconds: int | None = None) -> bool   # False if it exists
def get_item(pk: str, sk: str) -> dict | None
def query_prefix(pk: str, sk_prefix: str) -> list[dict]
def query_gsi1(gsi1pk: str) -> list[dict]
def update_item(pk: str, sk: str, condition: str | None = None, **fields) -> dict | None  # None if the condition failed

# kb/http.py (A)
def handler(fn)                                # decorator: catches HttpError/Exception -> JSON error, adds CORS headers
class HttpError(Exception): def __init__(self, status: int, message: str)
def ok(body: dict | list, status: int = 200) -> dict
def body(event) -> dict
def path(event, name: str) -> str
def query(event, name: str, default=None) -> str | None
def user_sub(event) -> str                     # raises HttpError(401) when missing
def require_owner(event, e: str) -> dict       # loads the event, 404/403 checks, returns it
def client_ip(event) -> str

# kb/geometry.py (A)
def dist(ax, ay, bx, by) -> float
def bearing(ax, ay, bx, by) -> float           # degrees, 0 = +y ("north" on the plan), clockwise
def angle_diff(a: float, b: float) -> float    # 0..180
def feature_center(f: dict) -> tuple[float, float]
def segment_hits_rect(p1, p2, rect: tuple[float, float, float, float]) -> bool   # rect = (x, y, w, h)
def segment_hits_circle(p1, p2, cx, cy, r) -> bool
def point_segment_distance(px, py, ax, ay, bx, by) -> float
def tables_see(t1: dict, t2: dict, venue: dict, max_dist: float = 20.0) -> bool  # False if > max_dist or blocked by stage/mandap/buffet/pillar
def nearest_feature(x, y, venue: dict, types: list[str]) -> tuple[dict | None, float]
def landmark_text(table: dict, venue: dict) -> str   # "near Heater H2, left of the stage"

# kb/weather.py (A)
def hourly(lat: float, lng: float, date: str) -> dict[int, dict]   # {18: WeatherHour, …, 26: WeatherHour}; falls back to a fixed cold foggy night if the API fails

# kb/scoring.py (A): pure functions, no AWS
def table_scores(venue: dict, weather: dict, hour: int) -> dict[str, dict]   # tableId -> TableScore
def plumes(venue: dict, weather: dict) -> list[dict]
def warnings(venue: dict, weather: dict) -> list[dict]
def compute(venue: dict, weather: dict, hour: int) -> dict                   # full Scores
def warmth_at(x: float, y: float, venue: dict, weather: dict) -> float       # used by C for heater-move fixes

# kb/bedrock.py (B)
def ask_json(system: str, user: str, schema: dict, max_tokens: int = 2000) -> dict   # Converse API + one forced tool; retries once on bad output
def ask_text(system: str, user: str, max_tokens: int = 400) -> str

# kb/seating/fixes.py (C)
def suggest_fixes(event: dict, guests: list[dict], plan: dict, scores: dict, table_id: str,
                  counts: dict, reporter_token: str | None = None) -> list[dict]     # Fix[], easiest first
def apply_fix(event_id: str, table_id: str, fix: dict) -> dict                         # {ok, swap?, executionArn?}

# kb/seating/standby.py (C)
def standby_candidates(event: dict, guests: list[dict], plan: dict, scores: dict, table_id: str, seats: int) -> list[str]
def offer_released_seat(event_id: str, table_id: str, seats: int) -> dict | None      # creates an Offer + emails candidates
def accept_offer(offer_id: str, token: str) -> tuple[bool, str | None]              # first accept wins (conditional write)

# kb/notify.py (D)
def guest_link(token: str) -> str                   # f"{FRONTEND_URL}/g/{token}"
def send_email(to: str | None, subject: str, text: str) -> bool   # no-op False if to is None; never raises
def notify_guest(guest: dict, kind: str, **kw) -> bool            # kinds: "hold_ask", "offer", "swap", "moved", "backup_seat"; Hindi or English by guest.lang

# kb/feedback.py (D)
def record_feedback(event_id: str, table_id: str, type: str, token: str | None, ip: str | None) -> bool  # False if rate-limited
```

### Step Functions and events
- **PlanSeating** (C) input `{ eventId, planVersion, mode: "full" | "replan", reason? }`.
  Steps: **Scores** (A's `ScoresFunction` with `{ eventId, hours: [18..26] }` → `{ ok }`) → **Solve** (C's `SolverFunction` → `{ eventId, planVersion, explainGuestIds: string[] }`) → **Explain** (B's `ExplainFunction` with `{ eventId, planVersion, guestIds }` → `{ ok }`) → **Finalize** (C) → publishes EventBridge event `source: "kb.plan"`, `detail-type: "PlanReady"`, `detail: { eventId, planVersion, mode }`.
- **Replan** is the same state machine with `mode: "replan"` (C may keep one machine, `PlanSeatingStateMachine`, and a second `ReplanStateMachine` that only Explains moved guests).
- **SeatHold** (D) input `{ eventId, guestId }`. Started by D's `HoldCheckFunction` (EventBridge Scheduler at expected arrival + 30 min) or by `holds:check-now`.
- **D's ScheduleHoldsFunction** subscribes to `PlanReady` with an EventBridge rule.
- **D's AlertsFunction** consumes the DynamoDB stream, filtered to `SK` beginning with `FB#`.

---

## 11. Frontend conventions

### 11.1 Routes (D creates them all in `App.tsx`; owners build the pages)
| Route | Page | Owner | Auth |
|---|---|---|---|
| `/login` | `auth/Login.tsx` | D | public |
| `/` → `/events` | `pages/Events.tsx` (list + create wedding from a template) | A | coord |
| `/events/:eventId/venue` | `pages/VenueEditor.tsx` | A | coord |
| `/events/:eventId/guests` | `pages/Guests.tsx` | B | coord |
| `/events/:eventId/plan` | `pages/Plan.tsx` | C | coord |
| `/events/:eventId/live` | `pages/Dashboard.tsx` | D | coord |
| `/events/:eventId/rides` | `pages/Rides.tsx` | A | coord |
| `/checkin/:eventId` | `pages/Checkin.tsx` | D | coord |
| `/kiosk/:eventId` | `pages/Kiosk.tsx` | B | public |
| `/g/:token` | `pages/GuestPage.tsx` | D | public |
| `/t/:eventId/:tableId` | `pages/TablePage.tsx` | D | public |

Coordinator pages render inside `Layout` with tabs **Venue · Guests · Plan · Live · Rides** (+ links to Check-in and Kiosk). D creates every page file as a placeholder (it renders `pages/_Placeholder.tsx`). Owners **overwrite their own page file** in their PR, so nobody else ever edits `App.tsx`.

### 11.2 API client (D, `src/api/client.ts`)
```ts
export const api = {
  get<T>(path: string, opts?: { public?: boolean }): Promise<T>,
  post<T>(path: string, body?: unknown, opts?: { public?: boolean }): Promise<T>,
  put<T>(path: string, body?: unknown, opts?: { public?: boolean }): Promise<T>,
  patch<T>(path: string, body?: unknown, opts?: { public?: boolean }): Promise<T>,
  del<T>(path: string, opts?: { public?: boolean }): Promise<T>,
};
export class ApiError extends Error { status: number }
```
It attaches the Cognito **ID token** unless `public`. It reads `import.meta.env.VITE_API_URL`. If `VITE_USE_MOCKS === "true"`, it resolves requests through `src/mocks/index.ts`.

Each owner writes React Query hooks in their `src/api/<area>.ts`, e.g. `useEvent(eventId)`, `useScores(eventId, hour)`, `usePlan(eventId)` (with `refetchInterval` while `status === "solving"`).
**Query keys:** `["event", e]`, `["scores", e, hour]`, `["guests", e]`, `["rules", e]`, `["plan", e]`, `["alerts", e]`, `["holds", e]`, `["checkins", e]`, `["rides", e]`, `["guestView", token]`, `["voice", id]`.

### 11.3 Floor plan component API (A builds; C, B, D reuse)
```tsx
<FloorPlanCanvas
  venue={venue}
  scores={scores}                 // optional
  view="warmth" | "noise" | "smoke" | "none"
  editable={false}                // VenueEditor sets true
  onVenueChange={(v) => …}        // editable only
  selectedTableId={id}
  highlightTableIds={[…]}
  onTableClick={(tableId) => …}
  height={600}
>
  {/* extra Konva layers, e.g. C's <GuestLayer/> */}
</FloorPlanCanvas>
// Inside children: const { toPx, mToPx, scale } = useFloorPlan();   // metres -> pixels
<MiniMap venue={venue} tableId="T07" />   // small read-only map with a pulsing marker (guest page, kiosk)
```

### 11.4 Mocks
`src/mocks/index.ts` (D) maps `METHOD path-pattern` → handler. Each owner registers handlers in their own file (`mocks/venue.ts`, `mocks/guests.ts`, `mocks/plan.ts`, `mocks/live.ts`), backed by `data/sample_event.json`, which Vite imports (D sets the alias `@data` → `../data`).

### 11.5 Look and feel (D sets these up in Tailwind)
- Brand: deep maroon `#7A1F3D` (primary), marigold `#F2A541` (accent), cream background `#FFF8EE`.
- Warmth scale: `<10°C #3B82F6` · `10–14 #FACC15` · `>14 #F97316` (gradient). Noise: `<70 #22C55E`, `70–80 #FACC15`, `>80 #EF4444`. Smoke: grey `#6B7280` with alpha = smoke.
- Bride's side `#E11D48`, groom's side `#2563EB`.
- Font: "Poppins" for headings, system UI for body. Big touch targets (min 48 px) on guest, table and kiosk pages. **Hindi text must render** (Noto Sans Devanagari).
- Every page handles loading (skeleton), empty and error states (toast via `sonner`).

---

## 12. Coding conventions
- **Lambda handlers:** `@kb.http.handler def lambda_handler(event, context): ...`. Validate input and raise `HttpError(400, "…")` for bad input.
- **Times:** IST `"HH:MM"` strings in data; hours as integers 18–26 for scores; ISO-8601 with `+05:30` for timestamps (`datetime.now(ZoneInfo("Asia/Kolkata"))`).
- **IDs:** guests `g001…`, tables `T01…`, rules `r01…`, events `e` + 6 chars, offers `o` + 8, swaps `s` + 8, voice `v` + 10.
- **Demo mode** (`DEMO_MODE=true` or `event.demoMode`): seat-hold waits are 60 s instead of 10 min, ETA waits are divided by 10, and `holds:check-now` treats every not-yet-arrived guest as late. **The video depends on this.**
- **Logging:** `print(json.dumps({...}))` with `eventId` in every log line.
- **Tests:** `backend/tests/test_<area>_*.py`. Run with `cd backend` then `python -m pytest -q`. Pure logic (scoring, solver, grouping, fixes, lookup, rules post-processing) must have unit tests that don't need AWS. Load `data/sample_event.json` for realistic input.
- **Frontend:** strict TypeScript, no `any` in exported APIs, components in PascalCase, one page per file. `npm run build` must pass with no type errors.
- **Privacy and safety:** guests never see other guests' personal data. The guest page shows only their own info + table landmark + ride group first names. Singles table: only `singlesOptIn === true` guests are ever placed there.

---

## 13. Definition of done (every branch)
1. Your branch's tests pass locally, and `npm run build` passes if you touched the frontend.
2. Deployed to your own stack `kb-<name>`; your endpoints work with `curl`, or your page works against your stack (or mocks, if a dependency isn't merged yet).
3. PR is small, titled `<prefix>: …`, CI green, merged in the order in Section 3.
4. Team chat told: "✅ merged, next person you're up."
