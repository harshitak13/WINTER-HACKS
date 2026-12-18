# Shaadi Sorted API

Base URL = SAM stack output `ApiUrl`. Source of truth: `docs/handoff/00_SHARED_CONTRACT.md` Section 9. Person A keeps this file in sync.

Extra route (smoke test for deploys): `GET /health` · public · A · → `{ ok: true, stage }`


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
