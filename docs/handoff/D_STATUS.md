# Person D: what was built, and what teammates should know

All six `live/` branches from `D_live_night_ui.md` are implemented. This file lists the places
where the code goes beyond, or differs from, the contract and the brief.

## Stand-ins for Person A's frontend files

`venue/editor-ui` and `venue/rides-fog` were not on `main` when the shell was built, and B's and
C's pages already import from them, so the app could not build. These files are **stand-ins
written by D**, marked at the top, with the names and props from A's brief and contract 11.3.
**A replaces them**; nothing else needs to change.

| File | Stand-in does | Missing vs A's brief |
|---|---|---|
| `frontend/src/api/venue.ts` | all seven hooks | nothing |
| `frontend/src/mocks/venue.ts` | every A endpoint, rough fake scores and rides | real scoring |
| `frontend/src/components/floorplan/FloorPlanCanvas.tsx` | read-only plan, view colours, `useFloorPlan()` | dragging (`editable`), HeatLayer legend, SmokePlume |
| `frontend/src/components/floorplan/MiniMap.tsx`, `TimeSlider.tsx` | as specified | nothing |
| `frontend/src/pages/Events.tsx` | list + "New wedding" | nothing major |
| `frontend/src/pages/VenueEditor.tsx`, `Rides.tsx` | "Coming soon" placeholders | the pages |

`GET /events/{e}/rides` does not exist on the backend yet: the dashboard's Rides tab and the guest
page's ride card show an empty state until A merges `venue/rides-fog`.

## Additions to the contract (all optional fields, nothing renamed)

| Where | Addition | Why |
|---|---|---|
| `GET /g/{token}` | `hold: {state, until, etaMin, fogExtended, attempt} \| null` | "Seat kept until 8:45 PM" on the guest page |
| `GET /g/{token}` prompts | `textHi` next to `text` | the page has an EN/हिं toggle |
| `GET /g/{token}` ride | `companions` (first names), `driverName` | guests never get other guests' ids or full names |
| `POST /checkin` | `table: {id, landmark} \| null` | the usher's card says "near Heater H2" |
| `POST /events/{e}/tables/{t}/feedback` | body `device` (random id kept on the phone) | three phones on one Wi-Fi share an IP; without this they count as one report |
| `checkins:simulate`, `holds:check-now` | `late` in the response | toasts |
| Hold item | `fogExtended`, `backupTableId` | dashboard chips |

## Three languages: English, हिन्दी, తెలుగు

Every screen D owns has a language switch (EN / हिं / తె): guest page, table QR page, check-in,
live dashboard, QR cards, login, the top bar and tabs. The choice is remembered on the device.

- Strings live in `frontend/src/i18n/en.ts`, `hi.ts`, `te.ts` (274 keys each). `en.ts` is the
  source; the build fails if `hi.ts` or `te.ts` misses a key. Use `const { t } = useLang()` and
  `t("g.keptUntil", { time })`. To add a language: copy `en.ts`, add it to `LANGS` and `DICT` in
  `i18n/index.tsx`.
- A guest whose `lang` is `hi` gets the guest page in Hindi until they pick another language.
  The table page repeats each line in a second language, because a table is shared.
- `GET /g/{token}` prompts now carry `textTe` next to `text` and `textHi`.
- Table landmarks ("near Heater H2, left of the stage") and gate names are worded on the device
  in Hindi and Telugu (`lib/venue.ts`, same rule as `kb.geometry.landmark_text`); English uses
  the server's text. Fix suggestions use C's `text` / `textHi`; the Telugu line is built from the
  fix's own `params`.
- The guest's map is zoomed in on their table (`components/live/SeatMap.tsx`, `cropVenue`), with
  one tap for the whole venue. It only uses the contract's `<MiniMap venue tableId />`.
- **Not translated**, because the text comes from other people's code or data: B's Guests and
  Kiosk pages, C's Plan page, venue labels on the floor plan, weather warnings, guest names,
  ride-home fog advice, server error messages, and emails
  (`kb.notify` stays Hinglish or English by `guest.lang`). B and C can adopt `useLang()` in their
  pages; the provider already wraps the whole app.
- The Hindi and Telugu wording was written by an AI assistant. **Have a native speaker read
  `hi.ts` and `te.ts` before the demo.**

## Look and feel

- One decorative motif, a marigold and mango-leaf toran (`components/brand/Toran.tsx`): top of the
  guest page, the login page and the printed table cards.
- Guest page: framed table number, entry QR as a ticket. Table cards print in all three languages.
- Dashboard: arrivals ring, the alerts card turns red when something is open, and a table's ring
  grows into place when a seat is held, released or offered.
- Motion is `animate-enter` (something new appeared) and `animate-pop` (the answer to a tap) in
  `tailwind.config.js`; everything stops under `prefers-reduced-motion`.

## Closing the gaps before the pitch

- **Guests do not read email at a wedding.** Each late guest on the dashboard has a WhatsApp
  button: it opens WhatsApp with "Are you coming?" and the guest's link already written, in the
  guest's language (no WhatsApp API, the coordinator picks the contact).
- **"Not coming" asks once more** before giving up the family's seats.
- **The dashboard speaks up:** a chime and a notice for a new alert (bell on the alerts card to
  mute), and a notice when a late guest answers or arrives.
- **A released seat is not a lost seat:** the Late tab says so, and check-in gives a backup seat.
- **A new wedding opens on Guests** (the Venue tab is a placeholder until A's editor lands), and
  the guest page links to directions in Maps.
- **Known and accepted for the hackathon:** the entry QR is the guest's own link, so anyone who
  photographs it can open that guest's page. A real product would put a separate short-lived
  code in the QR.
- **B's and C's pages were not touched.** To match, the kiosk needs two lines:
  `import { Toran } from "@/components/brand/Toran";` and `<Toran className="absolute inset-x-0 top-0" />`
  inside a `relative` `<main>`; Guests and Plan can use `useLang()` from `@/i18n`.

## Behaviour worth knowing

- **`holds:check-now` in demo mode refuses (409) when more than 40 guests have not arrived.**
  Press "Simulate arrivals" first; otherwise one misclick would start 400 workflows and emails.
- **Schedules for times already past** are created `DISABLED` in demo mode (visible in the
  console, can never fire) and skipped otherwise.
- **Feedback rate limit** does not rely on DynamoDB TTL deletes (they can lag by hours): an
  expired limit item is overwritten.
- **Alerts** count the last 10 minutes; after a fix is applied, only newer reports count.
- **Released seats**: every release calls C's `offer_released_seat(e, table, 1)`. A backup seat
  never takes a seat that is on offer.
- **Check-in** gives a backup seat to anyone without a table once a plan exists (released guests
  and walk-ins): buffer table first, with family if possible, then the warmest; never a VIP
  table, the singles table (unless opted in), a table with a feuding guest, or a kids-unsafe one.
- `kb.notify` texts are Hinglish (`lang: "hi"`) or English and always end with the guest link.

## Run it

```
cd backend && python -m pytest -q tests/test_live_*.py      # 51 tests, moto, no AWS
cd frontend && npm install && npm run build
cp .env.example .env.local && npm run dev                    # mock mode, no AWS
```

Mock mode: `/events/edemo1/live`, guest pages at `/g/<token from data/sample_event.json>`.
The live mock state is kept in `localStorage`, so the dashboard and a guest page can run in two
tabs; "Reset demo" on the dashboard clears it. Demo clicks: `docs/demo-script.md`.
