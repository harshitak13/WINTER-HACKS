# Demo script: the wedding night (Person D)

Exact clicks for the video and for a full end-to-end test. Works two ways:

- **Deployed** (`kb-<you>` or `kb-prod`, `DemoMode=true`): everything below is real.
- **Mock mode** (`VITE_USE_MOCKS=true`, no AWS): steps 1 to 6 run in the browser from the sample
  wedding (start at **Plan → Solve**). The Step Functions scene (step 5) needs a real stack, and
  in step 7 the Table 14 alert is a fixed sample: taps on the table page do not create alerts.

In demo mode the waits are short: a guest has 60 s to answer "Are you coming?", ETA waits are
divided by 10, and a table can be reported again after 20 s.

## 0. Before recording (deployed only)

1. Deploy: `cd backend`, `sam build --use-container`,
   `sam deploy --stack-name kb-<you> --resolve-s3 --resolve-image-repos --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND --parameter-overrides Stage=dev BedrockModelId=<id> SesFrom=<verified email> FrontendUrl=<frontend url> DemoMode=true`
2. Put the stack outputs in `frontend/.env.local` (`VITE_API_URL`, `VITE_USER_POOL_ID`,
   `VITE_USER_POOL_CLIENT_ID`, `VITE_USE_MOCKS=false`), then `npm run dev`.
3. Create a Cognito user (console, or `aws cognito-idp admin-create-user`) and sign in.
4. **Events → New wedding** from the lawn template → **Guests → Load sample wedding**.
5. Set the four demo emails (SES sandbox: each address must be verified in SES):
   **Guests** → open **Mukesh Sharma (Sharma ji)** `g020`, **Kamla Devi (Dadi)** `g001`, and two
   elders you want on the standby list → fill **Email** → Save.
6. **Plan → Solve**. Wait for "400 people seated".
7. **Live → Print QR cards** → Print, or keep the dialog open to show the cards on camera.

## 1. Guest page (30 s)

1. **Live → Demo controls → Open Sharma ji's guest page** (new tab). For Dadi, copy her link from
   the Guests page; it opens in Hindi.
2. Show: greeting, the big table number, the map with the pulsing table, dinner time.
   Tap **EN / हिं / తె** at the top to switch the whole page between English, Hindi and Telugu.
3. **When are you leaving? → After pheras**. Toast: "Thanks! We'll plan your ride and seat near
   the exit". Back on **Live**, "Pending guest changes" is now 1.
4. Scroll to **My entry QR**.

## 2. Gate check-in (30 s)

1. Top bar → **Check-in** (new tab; best on a phone).
2. **Scan guest QR** → point at the QR on a guest page (second phone or the laptop screen).
   Green card: "✅ Kamla Devi (Dadi), Table N, near Heater …", with a beep. The counter goes up.
3. No second device: **Search the name** → type `kamla` → **Check in**.

## 3. Everyone arrives, a few are late (20 s)

1. **Live → Simulate arrivals**. Toast: "392 guests checked in, 8 are running late".
   "Arrived" reads 392 / 400; the guests not here yet stay bright on the floor plan.

## 4. "Are you coming?" (60 s)

1. **Live → Check late guests now**. Toast: "Asked 8 late guests". The **Late** tab lists them as
   "asked just now"; their tables get an amber ring.
2. Switch to **Sharma ji's guest page** (it refreshes every 10 s). A marigold banner appears:
   "Your warm seat at Table N is ready 🔥 Are you coming?"
3. Variant A, on another late guest's page: **Coming, 20 min** → "Seat kept until 8:45 PM 🙏"
   (in fog: "Fog on the roads, take your time"). The dashboard chip reads "coming by 8:45".
4. Variant B, on Sharma ji's page: **Not coming** → **Yes, we are not coming** (a confirm step,
   because one answer covers the whole family). The dashboard pops a notice for each of them.
5. Show the **WhatsApp** button next to a guest who is still "asked": it opens WhatsApp with the
   question and the guest's link already written, in the guest's language. Say out loud that this
   is how the question reaches people who never check email.

## 5. Step Functions console (deployed only, 20 s)

1. AWS console → Step Functions → `SeatHoldStateMachine…` → newest execution `…-g020-…`.
2. Graph view: **Inspect → Ask → Replied → Release → Done**, all green. For the family member who
   said "Coming": **ComputeWait → WaitForEta → CheckArrived**.
3. Optional: EventBridge → Scheduler → group `kb-holds-<stack>`: one schedule per guest.

## 6. The seat goes to the standby list (40 s)

1. **Live → Late**: the Sharmas read "seat released"; under "Free seats offered to the standby
   list" there is an offer for their table. The table shows a green ring.
2. Open the guest page of one of the people the seat was offered to (their name is on the offer;
   copy the link from **Guests**). Green banner: "A warmer seat at Table N just became free."
3. **Accept the warm seat** → "The seat is yours: Table N". The dashboard shows
   "✅ Accepted by …". A second guest who taps later sees "That seat was just taken".
4. Latecomer: check in one released Sharma (step 2). Amber card: "Backup seat: Table 36".

## 7. A cold table (60 s)

1. **Live → Open Table 14 QR page** on three phones (or three browser profiles; one phone counts
   once per 20 s).
2. Each taps **🥶 Bahut thand hai / Too cold** → "🙏 Hum turant madad bhej rahe hain".
3. Within a few seconds the dashboard chimes, shows "New alert at Table 14", the table pulses red
   and **Alerts** shows
   "Table 14 🥶 3" with fixes, easiest first: **Send 5 shawls**, **Move Heater H4 …**,
   **Swap … (asks them first)**.
4. **Apply** on "Send shawls" → "Table 14: alert resolved".
5. Optional: tap ♿ once on another table → alert at once: "Bring 1 chair", "Clear wheelchair space".

## Full test checklist (phone over mobile data, on the Amplify URL)

| Page | Check |
|---|---|
| `/login` | Sign in, wrong password message, sign out from the user menu |
| `/events` | List, create a wedding |
| Guests, Plan | Load sample, Solve, re-plan after a leaving-time change |
| `/g/<token>` | Hindi and English, table and map, leaving picker saves, QR renders, all four banners |
| `/checkin/<event>` | Camera permission, scan, manual search, backup seat card |
| `/t/<event>/T14` | Three buttons, thank-you, 60 s cool-down, "already reported" |
| Live | Stats move, alerts apply, late guests, arrivals, rides, warnings, print QR cards |
| `/kiosk/<event>` | Voice question, map |

Log bugs in the team chat with the owner's name.
