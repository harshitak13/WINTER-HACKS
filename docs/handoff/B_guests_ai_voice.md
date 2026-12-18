# Person B · Guests, Bedrock AI, Dadi Voice

> **Prompt for your AI assistant:** You are implementing Person B's part of *Shaadi Sorted*. First read `docs/handoff/00_SHARED_CONTRACT.md`; it overrides anything here. Implement **one branch at a time** in the order below. Create or edit **only** the files listed for that branch, plus the `# ===== B =====` section of `backend/template.yaml`. Use the exact data shapes, endpoints and function signatures from the contract. Write the listed tests, run them, and tell me how to deploy (`sam deploy --stack-name kb-<me>`) and check the result.

**You own:** the sample wedding everyone tests with, guest import and editing (including **leaving time**), Hinglish rules via Bedrock, the "why this seat" explanations, and the **Dadi voice kiosk**.

**AWS services you set up:** Amazon Bedrock (Converse API with forced tool use), Amazon Transcribe (hi-IN), Amazon Polly (Hindi neural voice), S3 event notifications + presigned URLs, Lambda, DynamoDB.

---

## Branch 1 · `ai/sample-data` (Thu night, merge by 12:45 AM)

Everyone uses this data until real data exists. Make it realistic, deterministic and **full of demo stories**.

### Files
| File | Contents |
|---|---|
| `data/generate_guests.py` | Python 3.12, standard library only, `random.seed(42)`. Usage: `python data/generate_guests.py --venue data/venues/open_lawn_40.json --out data/sample_event.json [--demo-emails a@x.com,b@y.com,c@z.com,d@w.com]`. If the venue file isn't merged yet, use a built-in minimal 40-table grid |
| `data/sample_event.json` | Generated output: `{ "event": Event, "guests": Guest[], "rules": Rule[] }` with `event.id = "edemo1"`, `date` = today (IST), dinner 20:30–22:00, `demoMode: true` |
| `data/names_hi.json` | Dictionary of every first name and surname used → Devanagari (e.g. `"Kamla": "कमला"`), used to fill `nameHi` without Bedrock |
| `backend/tests/test_ai_sample_data.py` | Checks: exactly 400 guests; ids unique; tokens unique (22 chars); every `knows` id exists; every rule's guest ids exist; singles opt-ins all aged 21–34; at least 1 guest of each `Need`; family sizes 1–12 |

### Generator rules
- **Families:** about 110 families, sizes mostly 2–6 (a few of 8–12, ~15 single guests). `familyId` = `surname-n`. Sides ≈ 50/50. Surnames: Sharma, Verma, Agarwal, Gupta, Jain, Mathur, Saxena, Rathore, Shekhawat, Khandelwal, Joshi, Mehta, Kapoor, Malhotra, Iyer, Reddy, Rao, Das, Banerjee, Singh. Hindu/Jain/other first names by gender and age.
- **Ages:** realistic (kids 0–12 ≈ 12%, teens 5%, 18–35 30%, 36–60 33%, 61+ 20%). `traits.ageBand` from `age_band`.
- **Needs:** wheelchair ~3%, asthma ~5%, pregnant ~1%, infant (age 0–1 → `infant`) ~2%, hearing ~3% (mostly 70+), elderly_frail ~6% (75+), diet_jain for all Jain families, diet_kids for ages 3–10.
- **Traits:** city (Jaipur mostly; some Delhi, Mumbai, Bengaluru, Kota, Ajmer), work (groom's office "Infosys", bride's office "Deloitte", doctor, teacher, business, student, retired), college (a few "IIT Delhi", "MNIT Jaipur", "LSR").
- **Knows:** link 2–6 guests across families for friend groups (same office, same college, neighbours in the same Jaipur locality, cousins' friends). Make **8 "loners"** with no family at the wedding and only 0–1 known people (e.g. the groom's college friend **Rohit**, the photographer's assistant, the bride's new colleague), so the "nobody alone" rule has work to do.
- **Story characters (fixed ids, use them in demos):**
  | id | Who | Details |
  |---|---|---|
  | `g001` | **Kamla Devi (Dadi)**, bride's grandmother | 78, f, needs wheelchair + elderly_frail + hearing, `vipLock: true`, leaving after_dinner, Hindi, homeArea "Malviya Nagar, Jaipur" |
  | `g002` | **Nani (Shanti Verma)**, groom's grandmother | 81, asthma, vipLock, leaving 22:30 |
  | `g010` | **Bunty mama (Rajesh Sharma)** | 52, bride side |
  | `g011` | **Pappu chacha (Pramod Verma)** | 55, groom side; **feud with g010** |
  | `g020`–`g023` | **Sharma ji's family (Mukesh Sharma + 3)** | expectedArrival 19:30 → the "late, not coming" demo |
  | `g030` | **Rohit Kulkarni**, groom's college friend | 27, loner, `singlesOptIn: true`, from Bengaluru |
  | `g040` | **Baby Anaya** (with mother g041, father g042) | age 0, infant |
  | `g050` | **Mrs Iyer**, pregnant | 30 |
  | `g060`–`g063` | **Agarwal family**, live in Ajmer (135 km) | leaving 23:30 → fog advice demo |
- **Feuds:** 6 pairs (including g010–g011). Write them as `rules` of kind `apart`, `hard: true`, `outOfSight: true`, `source` in Hinglish.
- **Other sample rules:** `together` for the couple's immediate families; `prefer_near` g001 → stage; `prefer_far` g001 → main gate.
- **Singles opt-in:** 14 guests aged 22–33, mixed sides and genders, including g030.
- **VIP lock:** couple's parents and grandparents (≈ 10 guests).
- **Arrival:** expectedArrival between 19:00 and 21:00 (most 19:30–20:15).
- **Leaving:** 35% `after_dinner`, 20% a time 22:00–23:30, 25% `after_pheras`, 20% `all_night`. Elders and families with kids lean early.
- **Home:** Jaipur localities with approx lat/lng (Malviya Nagar 26.85,75.80 · Vaishali Nagar 26.91,75.74 · Mansarovar 26.87,75.76 · C-Scheme 26.91,75.80 · Raja Park 26.89,75.83 · Jagatpura 26.82,75.86 · Bani Park 26.93,75.79 · Sanganer 26.82,75.79 · Sodala 26.90,75.77 · Tonk Road 26.84,75.81), each guest offset by up to ±800 m; out-of-town families get their city's coordinates. Fill `homeLatLng` for **90%** of guests, null for the rest (so A's geocoding has work).
- `hasCar` for ~35% of adults aged 25–65. `email` null except `--demo-emails` given to g001, g020, g030, g041 (team members' verified SES emails, for the demo). `lang` "hi" for 60+, else "en". `rsvp` "yes" for all except 5 "maybe". `status` "expected", `tableId` null.

---

## Branch 2 · `ai/guest-import` (Fri AM, merge by 12 PM)

### Files
| File | Contents |
|---|---|
| `backend/layers/common/kb/bedrock.py` | `ask_json(system, user, schema, max_tokens)`: calls `bedrock_runtime().converse(modelId=BEDROCK_MODEL_ID, system=[{text}], messages=[{role:"user", content:[{text:user}]}], toolConfig={tools:[{toolSpec:{name:"output", description:"Return the result", inputSchema:{json:schema}}}], toolChoice:{tool:{name:"output"}}}, inferenceConfig={maxTokens, temperature:0})` and returns the `toolUse.input` dict. Retries once on failure or missing tool use, then raises `RuntimeError`. `ask_text(...)` returns plain text. Log token usage |
| `backend/functions/guests/app.py` | Routes from contract Section 9 (B rows for guests). **`POST guests:bulk`**: for each partial guest fill defaults (id = next free `gNNN`, `token = new_token()`, `traits.ageBand`, `status "expected"`, `rsvp "yes"`, `needs []`, `knows []`, `leaving "after_dinner"`, `tableId null`); fill missing `nameHi` with one Bedrock call per 100 names (`ask_json` schema `{names:[{name, nameHi}]}`); save with `kb.db.put_guests`. **`PATCH guests/{g}`**: allowed fields name, nameHi, familyId, side, age, needs, knows, traits, singlesOptIn, vipLock, expectedArrival, **leaving**, homeArea, homeLatLng, hasCar, email, lang, rsvp; validate `leaving` (one of the 3 words or `HH:MM`); if leaving/needs/knows/singlesOptIn changed → `kb.db.incr_event(e, "pendingChanges")`. **`POST guests:clean`**: messy text (WhatsApp list, CSV, notes) → Bedrock with `backend/prompts/clean_guests.md` → `{guests: Partial<Guest>[], warnings}` (not saved; the UI shows it for review). Also **`POST /events/{e}/guests:load-sample`** (coord): loads `sample_event.json` (copied into the function folder at build) guests + rules into this event, for demos |
| `backend/prompts/clean_guests.md` | System prompt: Indian wedding guest-list cleaner. Extract name, surname-based familyId (relations like "aur unki wife", "+2 bachche" create family members with placeholder names "Sharma ji's wife"), side if stated, approximate age from words (dadi/nani → 75, bachcha → 8), needs from words (wheelchair, asthma/saans ki taklif, pregnant, chhota baccha), city, phone/email if present. Never invent data; put doubts in `warnings` |
| `backend/template.yaml` (B section) | `GuestsFunction` (routes above, Timeout 60, policies: `DynamoDBCrudPolicy` on the table, `bedrock:InvokeModel` on `*`) |
| `frontend/src/api/guests.ts` | `useGuests(e)`, `useBulkAddGuests(e)`, `usePatchGuest(e)`, `useDeleteGuest(e)`, `useCleanGuests(e)`, `useLoadSample(e)` |
| `frontend/src/mocks/guests.ts` | Mock handlers backed by `@data/sample_event.json` |
| `frontend/src/pages/Guests.tsx` | Top bar: search, filters (side, needs, leaving, status), counts ("400 guests · 112 families · 9 wheelchair · 14 singles opt-in"). **Table** with columns: name (+ nameHi below in small text), family, side (coloured dot), age, needs (chips), **Leaving** (inline select: After dinner / After pheras / All night / custom time, which PATCHes on change and shows a toast "Re-plan to apply"), table, status. Row click → edit drawer with all editable fields (knows as a searchable multi-select, singles opt-in switch with the note "only if the guest agreed"). **Import dialog** with 3 tabs: paste text → Clean with AI → review table with warnings → Save (bulk); upload CSV (columns name,family,side,age,needs,leaving,homeArea,email; parse with `papaparse`) → bulk; "Load sample wedding (400 guests)". You may `npm install papaparse @types/papaparse` |
| `backend/tests/test_ai_guests.py` | Defaults filled correctly; invalid `leaving` → 400; `pendingChanges` increments on leaving change (moto); Bedrock is mocked (monkeypatch `kb.bedrock.ask_json`) |

### Done when
On your stack: load the sample → 400 guests in the table; change Dadi's leaving time → toast + `pendingChanges` = 1; paste "Sharma ji aur family (4), Dadi wheelchair pe, Rohit groom ka dost" → cleaned rows with warnings.

---

## Branch 3 · `ai/rules` (Fri PM, merge by 6 PM; C needs the Explain stub at 7 PM)

### Files
| File | Contents |
|---|---|
| `backend/prompts/parse_rules.md` | System prompt: turn Hinglish/English seating wishes into rules. Inputs given in the user message: the **guest roster** (one line per guest: `id | name | nameHi | familyId | side | age | relation hints`) and the **venue features** (`id | type | label`). Output kinds exactly as contract `Rule`. Mapping hints: "alag / door / mat bithana saath" → apart (hard); "ek dusre ko dikhne bhi na de" → outOfSight; "saath / ek table" → same_table; "family ko split mat karna" → together; "ke paas" → prefer_near; "se door" → prefer_far; "table X pe hi" → fixed_table. Relations like "Sunita ki saas" must be resolved via the roster; if unsure, still produce the rule with your best id and lower confidence, and list the raw name in `unmatchedNames` |
| `backend/prompts/tests/rules_cases.json` | 15 cases `{text, expect: [{kind, guests, hard, outOfSight?, feature?}]}` using sample ids, e.g. "Bunty mama aur Pappu chacha ko alag bithao, ek dusre ko dikhne bhi nahi chahiye" → apart g010 g011 hard outOfSight; "Dadi ko stage ke paas par gate se door" → prefer_near g001 stage + prefer_far g001 gate; "Sharma ji ki family ko split mat karna" → together; "Rohit ko groom ke office walon ke saath bitha do" → same_table g030 + office guests; "Nani ko DJ se door rakhna" → prefer_far g002 DJ; mixed English sentences too |
| `backend/functions/rules/app.py` | `POST rules:parse`: builds the roster (all guests) + features, calls `ask_json` (schema = `{rules: Rule[] (without id/source), unmatchedNames: string[]}`), then **post-processes**: drop unknown guest/feature ids, assign ids `r01…` continuing after existing rules, copy `source` = the sentence, default `weight` 5 (hard rules weight 10), clamp confidence. `GET/PUT rules` via `kb.db.get_rules/put_rules` |
| `backend/functions/explain/app.py` | **Stub for now:** handler `{eventId, planVersion, guestIds}` → `{ok: true}`. Real version in Branch 4 |
| `backend/template.yaml` (B section) | `RulesFunction` (routes, Timeout 60, Bedrock + DynamoDB), `ExplainFunction` (no events, Timeout 300, Bedrock + DynamoDB), Output **`ExplainFunctionArn`** |
| `backend/tests/test_ai_rules.py` | Post-processing tests with a fake Bedrock response (unknown ids removed, ids assigned, hard weight 10). Plus `test_rules_live.py` marked `@pytest.mark.live` (skipped by default) that runs all 15 cases against real Bedrock and prints a score; target ≥ 13/15 |
| `frontend/src/api/rules.ts` | `useRules(e)`, `useParseRules(e)`, `useSaveRules(e)` |
| `frontend/src/components/RulesChat.tsx` | Chat-style panel: a textarea with placeholder "Bunty mama aur Pappu chacha alag… Dadi ko stage ke paas…", **Parse with AI** button; the result appears as **chips**: ✔ red "MUST" for hard, ⭐ amber "PREFER" for soft; each chip shows a readable sentence (guest names, not ids), the original text on hover, a 👁️ "out of sight" toggle for apart rules, a must/prefer toggle, a weight slider for prefer, delete ✕; low confidence (< 0.6) shows a yellow "check this" badge; unmatched names listed in a warning. **Save rules** → PUT. Existing rules listed below. Exported for C's Plan page: `<RulesChat eventId={…} />` |
| `frontend/src/mocks/guests.ts` | Add mock handlers for the rules endpoints |

### Done when
Typing the 3 demo sentences gives correct chips; Save persists them; `test_rules_live` passes ≥ 13/15 on your stack.

---

## Branch 4 · `ai/explain` (Sat AM, merge by 1 PM)

### Files
| File | Contents |
|---|---|
| `backend/prompts/explain.md` | System prompt: write one warm, short (≤ 18 words) Hinglish line per guest explaining their seat from the given facts, e.g. "Heater ke paas sabse garam table, wheelchair ki jagah, aur beti saath mein." No invented facts. Mention a move politely if the guest moved |
| `backend/functions/explain/app.py` | Real handler: load the plan version (`kb.db.get_plan`), take `guestIds` (C sends ≤ 200: guests with needs, VIPs, rule-related, loners, moved guests), build facts per guest from `plan.reasons[g]` + table scores at 21:00 (`kb.db.get_scores(e, 21)`) + family members at the table. Call `ask_json` in **batches of 40** with schema `{items:[{guestId, text}]}`; write into `plan.explanations` with one `update_item` per batch (`SET explanations.#g = :t`). Return `{ok, count}`. Must finish < 4 min; on Bedrock errors keep going and use a template fallback ("Table T07: warm and close to family") |
| `frontend/src/components/WhySeatPanel.tsx` | Side panel props `{eventId, guestId, onClose}`: name + nameHi, age, side, needs chips, leaving, table id + **its warmth/noise/smoke at the current slider hour** (from `useScores`), the explanation (big, quoted), the solver `reasons` as bullets, family members at the same table, "moved in last re-plan" badge. Exported for C's `GuestLayer`/`Plan.tsx` |
| `backend/tests/test_ai_explain.py` | Batching (85 guests → 3 calls), fallback text on error, explanations written (moto) |

### Done when
After a Solve on your stack, clicking Dadi on C's floor plan shows a sensible Hinglish explanation.

---

## Branch 5 · `ai/voice-kiosk` (Sat PM, merge by 9 PM; after C's 6 PM merge)

Needs D's `kb.feedback.record_feedback` (merged Friday) and A's `kb.geometry.nearest_feature`.

### Files
| File | Contents |
|---|---|
| `backend/prompts/voice_intent.md` | System prompt: from a Hindi/Hinglish transcript of an elderly guest at an Indian wedding, extract `{name, relation, refPerson, intent}`. Intent ∈ table ("mera table kahan hai", "kahan baithna hai"), dinner ("khana kab"), ride ("ghar kaise jaun", "gaadi"), cold ("bahut thand", "thand lag rahi"), photo, other. Example: "Main Kamla, Sunita ki saas, mera table kahan hai" → name Kamla, relation saas, refPerson Sunita, intent table |
| `backend/functions/voice/api.py` | `POST /voice` (public): validate the event exists, create `VOICE#{id}` (status uploaded, ttl 1 day), return a presigned **PUT** URL for `voice/in/{id}.webm` (ContentType `audio/webm`, 5 min). `GET /voice/{id}`: return the item; if `done`/`ask_which`/`failed` with an audio key, add a presigned **GET** `audioUrl` (1 h). `POST /voice/{id}/choose {guestId}`: answer for that guest (same code path as below), status done |
| `backend/functions/voice/process.py` | **S3 trigger** on `voice/in/`: status → transcribing; `transcribe().start_transcription_job(TranscriptionJobName=id+"-"+timestamp, LanguageCode="hi-IN", MediaFormat="webm", Media={MediaFileUri:"s3://…"}, OutputBucketName=BUCKET_NAME, OutputKey=f"voice/tx/{id}.json")`; poll `get_transcription_job` every 1.5 s up to 40 s; read the transcript; status → thinking; `ask_json` with `voice_intent.md`; `lookup.find(...)`; one match → `answers.build(...)`; 2–3 → status `ask_which` + candidates + Hindi question "Aap kaun hain? {A} ya {B}?" (spoken too); none → "Maaf kijiye, naam samajh nahi aaya. Kripya dobara boliye." Always synthesize audio: `polly().synthesize_speech(Text=answerTextHi, VoiceId="Kajal", Engine="neural", LanguageCode="hi-IN", OutputFormat="mp3")` (fallback `VoiceId="Aditi", Engine="standard"`) → `voice/out/{id}.mp3`. Any exception → status failed + the error |
| `backend/functions/voice/lookup.py` | `find(guests, name, relation, ref_person) -> list[guest]` using `rapidfuzz.process.extract` over `name`, first name and `nameHi` (score ≥ 75). If `ref_person` is given, also fuzzy-match it and keep only candidates in the **same family** as the ref person; relation words (saas, nani, dadi, mummy, papa, beta, beti, bahu, chacha, mama, bua, mausi) narrow by age/gender where possible. Return up to 3, best first. Hint for the choice buttons: "{familyId surname} family, {age} saal" |
| `backend/functions/voice/answers.py` | `build(event, guest, intent) -> (answerText, answerTextHi)`. **table:** "{name} ji, aapka table {n} hai, {landmarkHi}." Build `landmarkHi` from `nearest_feature` with a Hindi word map (heater → हीटर, stage → स्टेज, gate → गेट, buffet → खाना, washroom → शौचालय, mandap → मंडप, dance_floor → डांस फ्लोर) and left/right/front relative to the stage. **dinner:** dinnerStart (+ "pehle bujurgon ko" if age ≥ 65). **ride:** read cached `RIDES` item (A) and find the guest's group: "Aapki gaadi {leaveAt} baje Gate {gate} se, {driver} ke saath"; if missing → "Gaadi ki jaankari coordinator denge". **cold:** `kb.feedback.record_feedback(e, tableId, "cold", guest.token, None)` → "Main abhi shawl bhijwa rahi hoon. Table {n} par." **photo/other:** polite generic answer. If `guest.tableId` is null → "Aapka table abhi tay nahi hua, kripya coordinator se milein." Use numbers as Hindi words for small numbers (teen, saat…) so Polly reads naturally |
| `backend/functions/voice/requirements.txt` | `rapidfuzz` |
| `scripts/make_filler_audio.py` | One-off: Polly → `frontend/public/audio/filler_hi.mp3` saying "Ek second, dekh rahi hoon…" and `welcome_hi.mp3` "Namaste! Button dabaiye aur apna naam aur sawaal boliye." Commit the mp3s |
| `backend/template.yaml` (B section) | `VoiceApiFunction` (public routes, S3 presign permissions), `VoiceProcessFunction` (Events: `Type: S3`, `Bucket: !Ref DataBucket`, `Events: s3:ObjectCreated:*`, filter prefix `voice/in/`; Timeout 90; policies: S3 read/write on the bucket name string, `transcribe:StartTranscriptionJob`, `transcribe:GetTranscriptionJob`, `polly:SynthesizeSpeech`, `bedrock:InvokeModel`, DynamoDB CRUD) |
| `frontend/src/api/voice.ts` | `useStartVoice()`, `useVoice(id)` (polls every 1 s until done/ask_which/failed), `useChooseVoice(id)` |
| `frontend/src/pages/Kiosk.tsx` | Full-screen, cream background, huge text (Hindi first, English small). A **giant round 🎤 button**: tap to record (MediaRecorder `audio/webm;codecs=opus`, auto-stop after 8 s or on second tap, show a live level ring), then POST /voice → PUT the blob to `uploadUrl` → play `filler_hi.mp3` → poll → play `audioUrl` automatically and show `answerTextHi` in large type + `MiniMap` with the table highlighted. `ask_which` → 2–3 big buttons with names + hints → choose. "Phir se poochiye" reset button. Plays `welcome_hi.mp3` on first tap. Works on a tablet in landscape and on a phone |
| `backend/tests/test_ai_voice.py` | `lookup.find` with the sample (Kamla + "Sunita ki saas" → g001; a common first name → multiple), `answers.build` for each intent (Hindi output contains the table number word), cold intent calls `record_feedback` (monkeypatch) |

### Done when
On your stack, at `/kiosk/edemo1`, saying "Main Kamla, mera table kahan hai?" plays a Hindi answer with the right table within ~20 s, and "Bahut thand lag rahi hai" creates a cold report for her table (visible to D's dashboard).

---

## Sunday · `ai/polish` + README + writeup
- Improve prompts using real failures; add more Hindi word mappings.
- **`README.md`**: title + one-line pitch, the problem (winter weddings, 400 guests, cold elders, feuding uncles, late guests), feature list with screenshots/GIFs, architecture diagram (from C), **AWS services and where each is used**, how to run locally and deploy (link `docs/deploy.md`), team, **AI tools used** (Claude Code and anything else the team used), license MIT.
- **Writeup** for the submission form (problem → who it's for → what we built → where AWS fits → what's next: real SMS/WhatsApp, phone calls for Dadi via Amazon Connect, photo → venue).
- Record your video scenes: Hinglish rules → chips; Dadi at the kiosk.

## What others need from you, and when
| Who | Needs | By |
|---|---|---|
| Everyone | `data/sample_event.json` | Thu 12:45 AM |
| C, D | guests API (+ leaving field editing), `kb.bedrock` | Fri 12 PM |
| C | rules API, `ExplainFunctionArn` (stub OK), `RulesChat` component | Fri 6 PM |
| C | real explanations, `WhySeatPanel` | Sat 1 PM |
| A (video), D (dashboard shows voice "cold" reports) | kiosk working | Sat 9 PM |
