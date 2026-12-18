# Person D · UI Shell + Live Night (guest page, check-in, seat holds, feedback, dashboard)

> **Prompt for your AI assistant:** You are implementing Person D's part of *Shaadi Sorted*. First read `docs/handoff/00_SHARED_CONTRACT.md`; it overrides anything here. Implement **one branch at a time** in the order below. Create or edit **only** the files listed for that branch, plus the `# ===== D =====` section of `backend/template.yaml`. Use the exact data shapes, endpoints and function signatures from the contract. Write the listed tests, run them, and tell me how to deploy (`sam deploy --stack-name kb-<me>`) and check the result.

**You own:** the frontend foundation every page plugs into (project setup, routing, layout, login, shared components, API client, mocks), and everything that happens **on the wedding night**: the guest page (including **setting your leaving time**), gate check-in, the **seat-hold workflow** for late guests, table QR feedback alerts, and the coordinator's live dashboard.

**AWS services you set up:** Step Functions **callback pattern** (`waitForTaskToken`), EventBridge **Scheduler** (one-time schedules per guest), EventBridge rule (`PlanReady`), Amazon SES, DynamoDB **Streams with event filtering** + TTL, Lambda, Cognito (frontend sign-in).

---

## Branch 1 · `live/ui-shell` (Thu night, merge by 12:15 AM, right after A)

### Files
| File | Contents |
|---|---|
| `frontend/package.json` | React 18, react-dom, react-router-dom 6, @tanstack/react-query 5, aws-amplify 6, @aws-amplify/ui-react 6, konva, react-konva, sonner, qrcode.react, html5-qrcode, clsx, tailwind-merge, lucide-react; dev: vite 5, @vitejs/plugin-react, typescript 5, tailwindcss 3, postcss, autoprefixer, @types/react, @types/react-dom. Scripts `dev`, `build` (`tsc -b && vite build`), `preview` |
| `frontend/vite.config.ts` | React plugin; alias `@` → `src`, `@data` → `../data`; `server.fs.allow: [".."]` so the sample data can be imported |
| `frontend/tsconfig.json`, `tsconfig.app.json`, `tsconfig.node.json` | Strict mode, `resolveJsonModule`, paths for `@/*` and `@data/*` |
| `frontend/tailwind.config.js`, `postcss.config.js` | Colours from contract 11.5 as theme tokens (`maroon`, `marigold`, `cream`, `warm-*`, `bride`, `groom`), fonts Poppins + Noto Sans Devanagari |
| `frontend/index.html` | Title "Shaadi Sorted", Google Fonts link (Poppins, Noto Sans Devanagari), favicon 🪔 (SVG data URI) |
| `frontend/.env.example` | `VITE_API_URL=`, `VITE_USER_POOL_ID=`, `VITE_USER_POOL_CLIENT_ID=`, `VITE_USE_MOCKS=true` |
| `frontend/src/index.css` | Tailwind layers, cream background, focus rings, `.pulse-ring` keyframes (used for alerts and moved guests) |
| `frontend/src/main.tsx` | `Amplify.configure({ Auth: { Cognito: { userPoolId, userPoolClientId } } })` (skip if mocks), `QueryClientProvider`, `BrowserRouter`, `<Toaster richColors />` |
| `frontend/src/App.tsx` | All routes from contract 11.1. Coordinator routes are wrapped in `RequireAuth` + `Layout`. Each page imported from its file; until the owner merges, the file is a **placeholder** you create (`pages/_Placeholder.tsx` re-exported as `Events.tsx`, `VenueEditor.tsx`, `Guests.tsx`, `Plan.tsx`, `Rides.tsx`, `Kiosk.tsx`, `Dashboard.tsx`, `GuestPage.tsx`, `TablePage.tsx`, `Checkin.tsx`) that says "Coming soon: owned by Person X". Owners overwrite their own placeholder file, so **App.tsx never needs editing by others** |
| `frontend/src/pages/_Placeholder.tsx` | `export default function Placeholder({ owner }: { owner: string })` |
| `frontend/src/api/client.ts` | Exactly as contract 11.2: base URL from env, `fetchAuthSession()` → `tokens.idToken.toString()` for non-public calls, JSON in/out, `ApiError` with status and message, mock routing when `VITE_USE_MOCKS === "true"` |
| `frontend/src/mocks/index.ts` | Tiny router: `registerMock(method, pattern, handler)` where pattern supports `{param}` segments; `resolveMock(method, path, body)` with a 300 ms fake delay; imports `./venue`, `./guests`, `./plan`, `./live` (create empty files for the others so imports work; owners fill them) |
| `frontend/src/types.ts` | Copy the contract Section 7 TypeScript block **as-is** so everyone can compile from day one (A takes ownership of this file in `venue/editor-ui`) |
| `frontend/src/auth/Login.tsx` | `@aws-amplify/ui-react` `Authenticator` (email sign-in, hide sign-up if `VITE_ALLOW_SIGNUP !== "true"`), styled with brand colours, logo "🪔 Shaadi Sorted", tagline "400 guests. Zero drama." with the subline "Winter wedding seating that keeps everyone warm" |
| `frontend/src/auth/RequireAuth.tsx` | Redirects to `/login` when not signed in (skipped in mock mode) |
| `frontend/src/components/Layout.tsx` | Top bar: logo, current wedding name (from `/events/:eventId`), tabs **Venue · Guests · Plan · Live · Rides**, buttons "Check-in" and "Kiosk" (open in new tab), user menu with Sign out. Responsive: tabs scroll horizontally on mobile |
| `frontend/src/components/ui/*` | Small shadcn-style components with Tailwind: `Button` (variants primary/secondary/ghost/danger, sizes sm/md/lg/xl), `Card`, `Badge`, `Dialog`, `Drawer` (right side), `Tabs`, `Input`, `Select`, `Switch`, `Slider`, `Skeleton`, `Stat` (big number card with label, delta and colour), `EmptyState`, `cn()` helper |

### Done when
`npm run dev` with mocks shows the login (or skips it in mock mode), the layout with tabs, and placeholders; `npm run build` passes. Post the component list in the team chat.

---

## Branch 2 · `live/guest-page` (Fri AM, merge by 1 PM)

### Files
| File | Contents |
|---|---|
| `backend/layers/common/kb/notify.py` | Contract signatures. `send_email` uses SES `send_email(Source=SES_FROM, …)`, catches **all** errors (sandbox rejections) and logs them. `notify_guest(guest, kind, **kw)` builds Hindi or English text by `guest.lang`: `hold_ask` ("Sharma ji, aapki garam seat Table 3 par taiyaar hai 🔥 Kya aap aa rahe hain? {link}"), `offer` ("Ek garam seat Table {t} par khaali hui hai, chahiye? {link}"), `swap`, `moved` ("Aapki seat ab Table {t} par hai: {reason}"), `backup_seat` ("Swagat hai! Aapki seat Table {t} par hai"). Every message includes `guest_link(token)` |
| `backend/functions/guest_page/app.py` | `GET /g/{token}` → `GuestView`: load guest by token (404 if unknown), event, table (+ `landmark` via `kb.geometry.landmark_text`), venue, ride (from the `RIDES` cache item if present: find the group containing the guest, else null), **prompts**: hold (if `HOLD#{g}` state `asking`), offer (any `OFFER#` with the guest in `offeredTo`, not accepted, not expired), swap (`SWAP#` where `b` = guest and state pending), moved (guest in the latest plan's `moved`, text includes `plan.explanations[g]` if present). **`PATCH /g/{token}`** → allowed fields `leaving` (validated: `after_dinner`/`after_pheras`/`all_night`/`HH:MM`) and `expectedArrival` (`HH:MM`); saves via `kb.db.update_guest`; if anything changed → `kb.db.incr_event(e, "pendingChanges")`; returns the new `GuestView` |
| `backend/template.yaml` (D section) | `GuestPageFunction` (public routes `GET /g/{token}`, `PATCH /g/{token}`, `Auth: { Authorizer: NONE }`) |
| `backend/tests/test_live_guest_page.py` | moto: view has the right table and landmark; invalid leaving → 400; valid leaving updates the guest and increments `pendingChanges`; prompts appear for a hold/offer/swap item |
| `frontend/src/api/live.ts` | `useGuestView(token)` (refetch every 10 s, so prompts appear live), `usePatchGuestSelf(token)`, plus hooks added in later branches |
| `frontend/src/mocks/live.ts` | Mock `GET/PATCH /g/{token}` from the sample data (use g001's token from the sample file) |
| `frontend/src/pages/GuestPage.tsx` | **Mobile-first**, big text, Hindi first if `lang === "hi"` with an EN/हिं toggle. Sections: (1) greeting "Namaste Kamla ji 🙏" + wedding name/date; (2) **Your table** card: big "Table 3", landmark text, A's `MiniMap` with the table pulsing; (3) dinner time; (4) **"When are you leaving?"** picker (gap 1): four big options "After dinner (~10 PM)", "After pheras (~2:30 AM)", "Staying all night", "Pick a time" (time input 21:00–03:00) → `PATCH /g/{token}` → toast "Thanks! We'll plan your ride and seat near the exit"; (5) **Your ride home** card (leave time, gate, driver or "book a cab", fog advice in amber) or "We'll share your ride group closer to the time"; (6) **Prompt banners** at the top, sticky, colourful: hold → buttons "Coming, 20 min", "Coming, 45+ min", "Not coming"; offer → "Accept the warm seat"; swap → "Yes, happy to swap 🙏" / "No"; moved → info. Hook the buttons up in later branches (hold → seat-hold branch; offer/swap → call C's endpoints `POST /offers/{o}/accept`, `POST /swaps/{s}/reply` with `{token, …}`); (7) **My entry QR**: `qrcode.react` of the page URL, "Show this at the gate" |

### Done when
On your stack, `/g/<Dadi's token>` shows her table, the map, and the leaving picker saves.

---

## Branch 3 · `live/checkin` (Fri PM, merge by 9 PM)

### Files
| File | Contents |
|---|---|
| `backend/layers/common/kb/feedback.py` | `record_feedback(event_id, table_id, type, token, ip)`: rate-limit with `put_item_if_absent(EVENT#e, f"FBRL#{token or ip}#{table_id}", ttl_seconds=300)` (in demo mode use 20 s) → False if limited; else `put_item(EVENT#e, f"FB#{table_id}#{iso_now}", {tableId, type, token, ts}, ttl_seconds=1800)` → True. **B's voice uses this on Saturday, so merge it now** |
| `backend/functions/checkin/app.py` | `POST /checkin {token}` (public): load guest; if already arrived → return as is. Set `status: "arrived"`, write `CHECKIN#{g}` `{at}`. If a hold is `asking` → `sfn().send_task_success(taskToken, json({arrived: True}))` and mark the hold `arrived`; if `waiting_eta` → mark `arrived` (the workflow sees it at its next check). **If the guest was `released`** → give a **backup seat**: choose a `buffer` table with free seats (seats − guests with that tableId), else any table with free seats, picking the warmest at the current hour (`kb.db.get_scores`), prefer one with a family member; update `guest.tableId` and the latest plan (`SET assign.#g = :t`); `notify_guest(g, "backup_seat", tableId=…)`; return `seatChanged: {tableId}`. `GET /events/{e}/checkins` (coord): counts + last 20. **`POST /events/{e}/checkins:simulate`** (coord, demo): marks every guest arrived **except** `body.exceptGuestIds` (default: the Sharma family g020–g023 plus 4 random guests), so the demo has a few late guests |
| `backend/template.yaml` (D section) | `CheckinFunction` (routes; policies DynamoDB CRUD, `states:SendTaskSuccess` on `*`, `ses:SendEmail`) |
| `backend/tests/test_live_checkin.py` | Arrival sets status; released guest gets a buffer-table seat; simulate leaves the except list unarrived; feedback rate-limit returns False the second time within the window |
| `frontend/src/pages/Checkin.tsx` | Usher page (coordinator login): camera scanner with `html5-qrcode` (back camera; reads the guest-page URL from the QR and extracts the token) → `POST /checkin` → big green card "✅ Kamla Devi: Table 3, near Heater H2" (or amber "Backup seat: Table 38"); manual fallback: search box over `GET /events/{e}/guests` (B's API) with a "Check in" button per row; counter "Arrived 312 / 400" at the top; sound/vibration on success |
| `frontend/src/api/live.ts` | Add `useCheckin()`, `useCheckins(e)`, `useSimulateArrivals(e)` |

### Done when
Scanning a guest QR from your phone (or the manual search) checks them in and the counter goes up.

---

## Branch 4 · `live/seat-hold` (Sat AM, merge by 2 PM)

Needs C's `PlanReady` event (Fri 7 PM).

### How it works
1. When a plan is ready, **ScheduleHolds** creates one **EventBridge Scheduler** one-time schedule per guest (not VIP-locked, status expected, with a table) at `expectedArrival + 30 min` (IST, on the event date; skip times already past unless demo), named `kb-{eventId}-{guestId}`, group `kb-holds-<stack>`, `ActionAfterCompletion: DELETE`. Re-plans update existing schedules (`ConflictException` → `update_schedule`).
2. The schedule (or the demo button **"Check late guests now"**) invokes **HoldCheck** → if the guest isn't arrived/released/no_show and has no hold yet → starts **SeatHold**.
3. **SeatHold** asks the guest, waits for the reply (task token), keeps the seat until ETA (longer in fog), asks again once, then releases the seat to C's standby offers.

### Files
| File | Contents |
|---|---|
| `backend/functions/holds/schedule.py` | EventBridge rule target for `PlanReady`. Creates/updates schedules as above: `scheduler().create_schedule(Name, GroupName, ScheduleExpression=f"at({date}T{hh}:{mm}:00)", ScheduleExpressionTimezone="Asia/Kolkata", FlexibleTimeWindow={"Mode":"OFF"}, Target={"Arn": HOLD_CHECK_ARN, "RoleArn": SCHEDULER_ROLE_ARN, "Input": json({eventId, guestId})}, ActionAfterCompletion="DELETE")`. Times after midnight roll to the next date. Logs how many were created |
| `backend/functions/holds/hold_check.py` | `lambda_handler({eventId, guestId})`: guard checks, then `sfn().start_execution(stateMachineArn=SEATHOLD_SM_ARN, name=f"{e}-{g}-{epoch}", input=json({eventId, guestId}))` |
| `backend/functions/holds/steps.py` | One handler dispatching on `event["step"]`. **`inspect`** → `{eventId, guestId, familyId, tableId, locked: guest.vipLock or table.locked, arrived: status == "arrived", askTimeout: 60 if demo else 600, attempt: 1}`. **`ask`** (called with `taskToken`) → store `HOLD#{g}` `{state:"asking", attempt, taskToken, executionArn}` with GSI1 `HOLDTOKEN#{guest.token}`; set guest status `held`; `notify_guest(g, "hold_ask")`; return immediately (the state machine keeps waiting). **`compute_wait`** → `etaMin` from the reply; `wait = (etaMin + 10) * 60`, `+ 20 min` if visibility at the current hour < 200 m ("fog on the roads, take your time"); demo mode → `max(20, wait / 10)`; store hold `waiting_eta`, `until`; return `{waitSeconds, until, fogExtended}`. **`check_arrived`** → `{arrived: bool}`. **`locked`** → store hold `locked` (dashboard shows "VIP late, seat kept"). **`release`** → (also covers family members whose own holds are already released at the same table) set guest status `released`, `tableId: null`, remove from the latest plan's `assign`, hold `released`; then `from kb.seating.standby import offer_released_seat` (C, Sat 6 PM; wrap the import in try/except so it works before C merges) → `offer_released_seat(e, tableId, 1)`; return `{offerId}` |
| `backend/functions/holds/api.py` | `POST /hold/{token}/reply {coming, etaMin}` (public): find the hold via GSI1 `HOLDTOKEN#{token}`; must be `asking` with a token (else 409); `sfn().send_task_success(taskToken=…, output=json({coming, etaMin: etaMin or 30, arrived: False}))`; clear the taskToken; **family:** for every other family member with a hold in `asking`, send the same reply. Return `{state}`. `GET /events/{e}/holds` (coord) → `{holds, offers}` (query `HOLD#` and `OFFER#`). `POST /events/{e}/holds:check-now` (coord) → invokes HoldCheck logic directly for every `expected` guest with a table whose expectedArrival + 30 min has passed, **or all of them in demo mode**; returns `{started}` |
| `backend/statemachines/seat_hold.asl.json` | `Inspect` (Task lambda:invoke `${HoldStepsFunctionArn}` Payload `{step:"inspect", eventId.$, guestId.$}`, ResultSelector `$.Payload`) → Choice: `arrived` → `Done`; `locked` → `MarkLocked` → `Done`. → **`Ask`**: Task `arn:aws:states:::lambda:invoke.waitForTaskToken`, Payload `{step:"ask", eventId.$, guestId.$, attempt.$, taskToken.$: "$$.Task.Token"}`, `TimeoutSecondsPath: "$.askTimeout"`, `ResultPath: "$.reply"`, Catch `States.Timeout` → `AfterNoReply`. → Choice on `$.reply`: `arrived == true` → `Done`; `coming == false` → `Release`; else → `ComputeWait` (ResultPath `$.wait`) → `WaitForEta` (Wait, `SecondsPath: "$.wait.waitSeconds"`) → `CheckArrived` (ResultPath `$.check`) → Choice: arrived → `Done`; `attempt == 1` → `NextAttempt` → `Ask`; else → `Release`. `AfterNoReply`: Choice `attempt == 1` → `NextAttempt` (Pass with `"attempt.$": "States.MathAdd($.attempt, 1)"` keeping other fields via `Parameters`) → `Ask`; else → `Release`. `Release` → `Done` (Succeed). Retry on Lambda service errors for every Task |
| `backend/template.yaml` (D section) | `HoldScheduleGroup` (`AWS::Scheduler::ScheduleGroup`, Name `!Sub kb-holds-${AWS::StackName}`); `SchedulerRole` (trust `scheduler.amazonaws.com`, allow `lambda:InvokeFunction` on HoldCheckFunction); `ScheduleHoldsFunction` (Events: `Type: EventBridgeRule`, Pattern `{source: ["kb.plan"], detail-type: ["PlanReady"]}`; env `SCHEDULER_ROLE_ARN`, `HOLD_CHECK_ARN`, `SCHEDULE_GROUP`; policies `scheduler:CreateSchedule`, `scheduler:UpdateSchedule`, `scheduler:DeleteSchedule`, `iam:PassRole` on SchedulerRole); `HoldCheckFunction` (env `SEATHOLD_SM_ARN`, `StepFunctionsExecutionPolicy`); `HoldStepsFunction` (DynamoDB, SES); `HoldApiFunction` (routes; `states:SendTaskSuccess`, `states:StartExecution`, invoke HoldCheck code in-process); `SeatHoldStateMachine` (`AWS::Serverless::StateMachine`, STANDARD, `DefinitionUri`, `DefinitionSubstitutions: {HoldStepsFunctionArn: !GetAtt HoldStepsFunction.Arn}`, `LambdaInvokePolicy`); Output `SeatHoldStateMachineArn` |
| `backend/tests/test_live_holds.py` | `compute_wait`: 20-min ETA → 30 min; with visibility 150 m → 50 min; demo → divided by 10 with a 20 s floor. `inspect` marks VIPs locked. `reply` sends the task token for the whole family (mock sfn). `release` sets the guest released and clears the plan assignment |
| `frontend/src/pages/GuestPage.tsx` | Wire the hold buttons to `POST /hold/{token}/reply` (`useHoldReply`); after replying show "Seat kept until 8:45 PM 🙏" or "Thanks for letting us know" |
| `frontend/src/api/live.ts` | Add `useHoldReply(token)`, `useHolds(e)`, `useCheckNow(e)` |

### Done when
On your stack (demo mode): Solve → Simulate arrivals → "Check late guests now" → Sharma ji's guest page shows "Are you coming?" → tap "Not coming" → the Step Functions graph shows Ask → Release in green, the hold is released, and (after C's merge) an offer is created for a standby elder.

---

## Branch 5 · `live/feedback-alerts` (Sat PM, merge by 9:30 PM, after C's 6 PM merge)

### Files
| File | Contents |
|---|---|
| `backend/functions/feedback/app.py` | `POST /events/{e}/tables/{t}/feedback {type, token?}` (public): validate type ∈ cold/loud/access and that the table exists; `kb.feedback.record_feedback(e, t, type, token, client_ip)` → 200 `{ok:true}` or 429 `{error:"Thanks! We already got your report"}` |
| `backend/functions/feedback/alerts.py` | **DynamoDB stream** handler (INSERT events filtered to `SK` prefix `FB#`): for each distinct (event, table) in the batch: query `FB#{t}#` items from the last 10 minutes, count by type; if `cold ≥ 3` or `loud ≥ 3` or `access ≥ 1` → load event, guests, latest plan, current-hour scores → `kb.seating.fixes.suggest_fixes(event, guests, plan, scores, t, counts, reporter_token=<latest access report's token>)` → `put_item(EVENT#e, ALERT#t, {tableId, counts, fixes, status:"open", updatedAt})`. Below threshold → update counts only if an alert already exists |
| `backend/template.yaml` (D section) | `FeedbackFunction` (public route); `AlertsFunction` with `Events: Stream: Type: DynamoDB, Stream: !GetAtt DataTable.StreamArn, StartingPosition: LATEST, BatchSize: 25, MaximumBatchingWindowInSeconds: 2, FilterCriteria: { Filters: [ { Pattern: '{"eventName":["INSERT"],"dynamodb":{"Keys":{"SK":{"S":[{"prefix":"FB#"}]}}}}' } ] }`; policies DynamoDB CRUD + stream read |
| `backend/tests/test_live_feedback.py` | 3 cold reports in 10 min → alert with fixes (monkeypatch `suggest_fixes`); 2 reports → no alert; 1 access report → alert; old reports (> 10 min) not counted |
| `frontend/src/pages/TablePage.tsx` | Public page from the table QR: header "Table 14 · Sharma–Verma Wedding", three **huge** buttons (min 120 px tall, full width): 🥶 "Bahut thand hai / Too cold", 🔊 "Bahut shor hai / Too loud", ♿ "Kursi ya wheelchair ki jagah chahiye / Need a chair or wheelchair space". If the URL has `?token=` (from the guest page link), send it. After tapping: big thank-you "🙏 Hum turant madad bhej rahe hain" ("We're sending help right away") and the buttons are disabled for 60 s. 429 → friendly "already reported" message |
| `frontend/src/pages/GuestPage.tsx` | Add a small "Uncomfortable at your table?" link → `/t/{eventId}/{tableId}?token={token}` |
| `frontend/src/api/live.ts` | Add `useSendFeedback()` |

### Done when
Three phones tapping 🥶 on Table 14 create an alert within a few seconds with "Send 5 shawls", a heater move and a swap suggestion.

---

## Branch 6 · `live/dashboard` (Sat PM, merge by 11 PM)

### Files
| File | Contents |
|---|---|
| `frontend/src/pages/Dashboard.tsx` | The coordinator's live screen (refresh every 5 s). **Top stats** (`Stat` cards): Arrived / Expected, Seats on hold, Open alerts, Ride groups leaving next hour, Pending guest changes (with a "Re-plan" button calling C's `useReplan`). **Left:** `FloorPlanCanvas` (view warmth, current hour) + C's `GuestLayer`, alert tables **pulsing red**, held seats amber, released seats grey dashed, offered seats green. **Right column, tabs:** (1) **Alerts**: one card per open alert (table, 🥶 n 🔊 n ♿ n, time), fixes listed easiest first with effort dots and Hindi text below, **Apply** button → C's `POST /events/{e}/alerts/{t}/apply` (swap shows "waiting for {B}'s yes"); (2) **Late guests**: holds with state chips (asking → "asked 2 min ago", waiting_eta → "coming by 8:45 (fog +20 min)", released, locked VIP), and offers (offered to whom, accepted by whom); (3) **Arrivals**: recent check-ins; (4) **Rides**: next departures from A's `useRides` (leave time, gate, group size, fog advice); (5) **Warnings** from scores (CO risk, fog). **Demo controls** (only when `event.demoMode`): "Simulate arrivals" (`checkins:simulate`), "Check late guests now" (`holds:check-now`), "Open Sharma ji's guest page" link, "Open Table 14 QR page" link. **Print QR cards** dialog: grid of table cards (Table number, "Scan if you're uncomfortable", QR of `${origin}/t/${eventId}/${tableId}`) with a Print button (print CSS: 2×3 per A4 page) |
| `frontend/src/api/live.ts` | Make sure all live hooks exist; alerts hooks come from C's `api/alerts.ts` |
| `frontend/src/mocks/live.ts` | Mocks for holds, checkins, alerts (2 sample alerts), so the dashboard can be built before the backend is ready |

### Done when
The full live demo runs from the dashboard alone: Simulate arrivals → Check late guests now → a hold appears → reply "Not coming" on the guest page → offer appears → accept on Dadi's guest page → 🥶 taps → alert → Apply "Send shawls" → alert resolved.

---

## Sunday · `live/polish` + demo data + full test
- **Demo story data:** create the `kb-prod` demo wedding (from the lawn template + "Load sample wedding"), solve it, print/show the QR cards, set the 4 demo emails, and write `docs/demo-script.md` with exact clicks for the video.
- **Full end-to-end test** on the Amplify URL from a phone over mobile data: every page, every button. Log bugs in the team chat with the owner's name.
- Mobile polish on the guest page, table page and check-in (big targets, Hindi rendering).
- Record your scenes: late guest → "Are you coming?" → Not coming → **SeatHold graph in the Step Functions console** → seat offered → accepted; table QR 🥶 → alert → shawls/heater/swap.

## What others need from you, and when
| Who | Needs | By |
|---|---|---|
| A, B, C | UI shell: routes, Layout, ui components, `api/client.ts`, mocks, placeholders | **Thu 12:15 AM** |
| B | `kb.feedback.record_feedback` (voice "cold" intent) | Fri 9 PM |
| C | `kb.notify.notify_guest` (swap/offer messages) | Fri 1 PM |
| A (video) | Dashboard + guest page working on `kb-prod` | Sat 11 PM |
