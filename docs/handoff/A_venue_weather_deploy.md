# Person A · Venue, Weather, Rides + AWS base & Deployment

> **Prompt for your AI assistant:** You are implementing Person A's part of *Shaadi Sorted*. First read `docs/handoff/00_SHARED_CONTRACT.md`; it overrides anything here. Implement **one branch at a time** in the order below. Create or edit **only** the files listed for that branch. Use the exact data shapes, endpoints and function signatures from the contract. Write the listed tests, run them, and tell me the commands to deploy and check the result.

**You own:** the AWS foundation everyone builds on (SAM template base, DynamoDB, S3, Cognito, HTTP API, shared `kb` layer), the venue and weather scoring, rides home, the base floor-plan canvas, and **production deployment (CI + Amplify)**.

**AWS services you set up:** SAM/CloudFormation, API Gateway HTTP API, DynamoDB (+ stream, TTL, GSI), S3, Cognito, Lambda layer, Amazon Location Service, Amplify Hosting, IAM OIDC for GitHub Actions, AWS Budgets (console).

---

## Branch 1 · `venue/setup-infra` (Thu night, merge by 11:30 PM, **first in the team**)

### Files
| File | Contents |
|---|---|
| `.gitignore` | `.env*` (but not `.env.example`), `.aws-sam/`, `node_modules/`, `dist/`, `__pycache__/`, `.pytest_cache/`, `*.pyc`, `samconfig.local.toml`, `.DS_Store` |
| `CODEOWNERS` | Folder → owner GitHub handles per the contract's Section 4 (use placeholders `@person-a` etc.; the team replaces them) |
| `docs/handoff/*` | Commit the contract + all four briefs + README exactly as given |
| `docs/api.md` | Copy of contract Section 9 as a table; you keep it updated |
| `backend/template.yaml` | See "Template base" below |
| `backend/samconfig.toml` | `[default.deploy.parameters]` region `ap-south-1`, `capabilities = "CAPABILITY_IAM CAPABILITY_AUTO_EXPAND"`, `resolve_s3 = true`, `confirm_changeset = false`, `parameter_overrides` placeholders for `BedrockModelId`, `SesFrom`, `FrontendUrl`, `DemoMode=true`. `[default.build.parameters] use_container = true` |
| `backend/requirements-dev.txt` | `pytest`, `moto[dynamodb,s3]>=5`, `boto3` |
| `backend/layers/common/requirements.txt` | empty (boto3 comes with the runtime) |
| `backend/layers/common/kb/__init__.py` | empty |
| `backend/layers/common/kb/clients.py` | Cached boto3 clients per the contract (`functools.lru_cache`), region from env |
| `backend/layers/common/kb/models.py` | TypedDicts for every type in contract Section 7 + helpers `age_band`, `new_id`, `new_token`, `hhmm_to_hour`, `leaving_to_hour` |
| `backend/layers/common/kb/db.py` | Every function in contract Section 10 `kb/db.py`. Float↔Decimal conversion both ways (recursive). `put_guests` uses `batch_writer` and sets `GSI1PK=TOKEN#{token}`, `GSI1SK=GUEST`. `put_event` sets `GSI1PK=OWNER#{ownerSub}`. `get_plan(e, None)` queries `PLAN#` descending, limit 1. `next_plan_version` uses `UpdateExpression ADD planVersionCounter :1` on META |
| `backend/layers/common/kb/http.py` | `handler` decorator, `HttpError`, `ok`, `body`, `path`, `query`, `user_sub` (from `event.requestContext.authorizer.jwt.claims.sub`), `require_owner`, `client_ip`. Responses include `Content-Type: application/json` |
| `backend/layers/common/kb/geometry.py` | All geometry functions in contract Section 10. Coordinates in metres; y grows downward on screen but treat +y as "south" for bearings: **bearing 0 = up/north (−y)**, clockwise. Document this in the docstring |
| `backend/functions/health/app.py` | `GET /health` (public) → `{ ok: true, stage }`, a smoke test for deploys |
| `backend/tests/test_venue_models.py` | Tests for `age_band`, `hhmm_to_hour("01:30") == 25.5`, `leaving_to_hour` for all 4 forms |
| `backend/tests/test_venue_geometry.py` | Tests for `dist`, `bearing` (N/E/S/W), `segment_hits_rect`, `segment_hits_circle`, `tables_see` (blocked by stage, too far, clear) |
| `backend/tests/conftest.py` | Adds `layers/common` and `functions/*` to `sys.path`; fixture `sample_event` loading `../data/sample_event.json` if present |

### Template base (`backend/template.yaml`)
- `Transform: AWS::Serverless-2016-10-31`
- **Parameters:** `Stage` (default `dev`), `BedrockModelId`, `SesFrom`, `FrontendUrl` (default `http://localhost:5173`), `DemoMode` (default `"true"`).
- **Globals.Function:** `Runtime: python3.12`, `Architectures: [arm64]`, `Timeout: 30`, `MemorySize: 512`, **no `Layers` in Globals** (C's solver is a container image, which can't use layers; every zip function lists `Layers: [!Ref CommonLayer]` itself), `Environment.Variables`: `TABLE_NAME: !Ref DataTable`, `BUCKET_NAME: !Sub "kb-data-${AWS::StackName}-${AWS::AccountId}"`, `BEDROCK_MODEL_ID`, `SES_FROM`, `FRONTEND_URL`, `DEMO_MODE`, `PLACE_INDEX: !Ref PlaceIndex`, `EVENT_BUS: default`, `STAGE`.
- **CommonLayer:** `AWS::Serverless::LayerVersion`, `ContentUri: layers/common/`, `CompatibleRuntimes: [python3.12]`, `CompatibleArchitectures: [arm64, x86_64]`, `Metadata: BuildMethod: python3.12` (SAM puts the `kb` package under `python/`).
- **HttpApi:** `AWS::Serverless::HttpApi` with `CorsConfiguration` (AllowOrigins: `!Ref FrontendUrl`, `http://localhost:5173`; AllowHeaders `authorization, content-type`; AllowMethods `GET, POST, PUT, PATCH, DELETE, OPTIONS`), `Auth.Authorizers.CognitoJwt` (JWT, `IdentitySource: $request.header.Authorization`, issuer `https://cognito-idp.${AWS::Region}.amazonaws.com/${UserPool}`, audience `[UserPoolClient]`), `DefaultAuthorizer: CognitoJwt`.
- **UserPool** (email sign-in, auto-verify email, password min 8) + **UserPoolClient** (no secret, `ALLOW_USER_SRP_AUTH`, `ALLOW_REFRESH_TOKEN_AUTH`).
- **DataTable:** `AWS::DynamoDB::Table`, PAY_PER_REQUEST, keys `PK`/`SK` (S), GSI `GSI1` (`GSI1PK`/`GSI1SK`, projection ALL), `TimeToLiveSpecification: ttl`, `StreamSpecification: NEW_AND_OLD_IMAGES`.
- **DataBucket:** S3 with **explicit name** `!Sub "kb-data-${AWS::StackName}-${AWS::AccountId}"`, CORS (PUT, GET from the frontend origins), lifecycle: expire `voice/` after 3 days, block public access. **Important:** in Globals, set `BUCKET_NAME` with the same `!Sub` string, **not** `!Ref DataBucket`. B's voice function has an S3 trigger on this bucket, and `!Ref` would create a circular dependency. Others grant S3 access with `S3CrudPolicy: { BucketName: !Sub "kb-data-${AWS::StackName}-${AWS::AccountId}" }`.
- **PlaceIndex:** `AWS::Location::PlaceIndex`, `DataSource: Here`, `PricingPlan: RequestBasedUsage`.
- **HealthFunction** (public `GET /health`).
- Then three empty marked sections, each with a comment telling the owner to add only their resources there:
```yaml
  # ===== B (guests, AI, voice) =====
  # ===== C (solver, planning) =====
  # ===== D (live night) =====
```
- **Outputs:** `ApiUrl` (`https://${HttpApi}.execute-api.${AWS::Region}.amazonaws.com`), `UserPoolId`, `UserPoolClientId`, `BucketName`, `TableName`.

### Console setup (you, once, tonight)
1. AWS account → region ap-south-1 → **Budget alarm $10**.
2. IAM Identity Center (or IAM users with MFA) for B, C, D with AdministratorAccess for the hackathon. **Nobody uses root or shares keys.**
3. Bedrock → Model access → enable a Claude model; copy the model or inference-profile ID into the team chat (everyone uses it for `BedrockModelId`).
4. SES → verify the 4 team emails (sandbox) and pick one as `SesFrom`.
5. GitHub repo: public, add collaborators, protect `main` (PR required, status checks once CI exists).

### Done when
`sam build && sam deploy --stack-name kb-<you>` works, `curl <ApiUrl>/health` returns `{ok:true}`, and `pytest` passes.

---

## Branch 2 · `venue/venue-api` (Fri AM, merge by 11 AM)

### Files
| File | Contents |
|---|---|
| `data/venues/open_lawn_40.json` | A full `Venue`: Jaipur lawn 60×40 m, type `open_lawn`, `location {lat:26.9124,lng:75.7873,city:"Jaipur"}`, eventStart 19:00, pheraMuhurat 01:30, **40 tables** of 10 in a grid (x 8–52, y 8–34), wheelchairSlots 1 on 8 tables near the ramp, 2 `buffer` tables, 1 `singles` table near the dance floor, 2 `locked` tables near the stage. Features: 2 gates (G1 west main, G2 south), open_side east edge, stage (north centre), mandap (south-east), DJ speaker + dance floor (north-east), buffet with main/jain/kids counters (south-west), 4 portable electric heaters, 2 angithis (coal), 1 bonfire, 2 washrooms, 1 ramp at G1, 3 pillars, 1 entrance_kiosk at G1 |
| `data/venues/tent_25.json` | Same idea, type `tent`, 25 tables, one **gas** heater (so the CO warning triggers) |
| `backend/functions/venue/templates/` | Copies of the two JSONs, packaged with the function (copy them at build time: keep a tiny `make_templates.py` or just commit the copies) |
| `backend/functions/venue/app.py` | Routes: `GET /venue-templates`, `GET /venue-templates/{id}`, `POST /events` (creates an Event from a template, `planVersion 0`, `pendingChanges 0`, `demoMode` from env, dinnerStart default 20:30, dinnerEnd 22:00), `GET /events`, `GET /events/{e}`, `PUT /events/{e}/venue` (validate: unique ids, tables inside the venue size, seats 1–12; then delete cached `SCORE#H*` items). One function with a small router on `event["routeKey"]` |
| `backend/template.yaml` | Add `VenueFunction` (A section) with the 6 routes |
| `backend/tests/test_venue_api.py` | moto: create event → get → put venue → list events for owner; validation errors give 400 |

### Done when
With your stack and a Cognito user (create one in the console), you can create a wedding from `open_lawn_40` and read it back.

---

## Branch 3 · `venue/weather-scores` (Fri PM, merge by 4 PM; C needs it at 7 PM)

### Files
| File | Contents |
|---|---|
| `backend/layers/common/kb/weather.py` | `hourly(lat, lng, date)`: calls `https://api.open-meteo.com/v1/forecast?latitude=…&longitude=…&hourly=temperature_2m,wind_speed_10m,wind_direction_10m,visibility,relative_humidity_2m&timezone=Asia%2FKolkata&start_date={date}&end_date={date+1}` with `urllib.request` (no extra packages), maps hours 18–23 of `date` and 00–02 of the next day to keys 18–26. If the call fails or the date is out of range, return a **fallback cold foggy night**: t from 9°C at 18 down to 4°C at 26, wind 8 km/h from 300°, visibility 2000 m at 18 down to 150 m from 24, humidity 85–95% |
| `backend/layers/common/kb/scoring.py` | Pure functions from contract Section 10, using the formulas below |
| `backend/functions/scores/app.py` | Two handlers. (1) **API** `GET /events/{e}/scores?hour=` → cached `SCORE#H{hour}` or compute + cache. (2) **`compute_handler`** for Step Functions: input `{eventId, hours:[…]}` → computes all hours, caches them, returns `{ok:true, warnings:[…]}` |
| `backend/template.yaml` | `ScoresFunction` (API route) and `ScoresComputeFunction` (no events; output `ScoresComputeFunctionArn` for C's state machine) |
| `backend/tests/test_venue_scoring.py` | Heater raises warmth near it; a table by an open side that faces the wind is colder; noise decreases with distance (−6 dB per doubling); a table straight downwind of an angithi within 15 m has smoke > 0.3, upwind = 0; tent + gas heater → `CO_RISK`; visibility < 300 m → `FOG`; a table within 3 m of an open flame → `KIDS_NEAR_FLAME` with that `tableId` |

### Scoring formulas (implement exactly; tune constants only if results look silly)
- **Exposure by venue type:** open_lawn 1.0, rooftop 1.2, farmhouse 0.9, tent 0.5, banquet_hall 0.15.
- **Warmth (°C feels-like) at point (x, y):**
  `T = t_air + Σ_heat B·exp(−d/r) − exposure · wind_kmh · 0.12 · draught`
  - heat sources: electric heater B=6, r=4 · gas heater B=7, r=4 · coal heater/angithi B=5, r=3 · bonfire B=8, r=5
  - `draught = max over gates (open=true) and open_sides: exp(−d/8) · max(0, cos(angle_diff(windFrom, bearing(point → opening))))`. Use `point_segment_distance` for open sides.
  - Indoor venues (tent/hall) add +4°C base (shelter), and heaters count fully.
- **Noise (dB):** `L = 10·log10(Σ 10^((L_s − 20·log10(max(d,1)))/10))` over dj_speakers (L_s = db or 105) and the dance floor centre (95).
- **Smoke (0..1):** for each angithi, coal heater and bonfire: `dirTo = (windFrom + 180) % 360`, `θ = angle_diff(bearing(source → table), dirTo)`, `d = dist`; if `θ ≤ 30` and `d ≤ 15` → `(1 − d/15) · cos(radians(θ·3))`. Sum and clip to 1. In tent/hall, smoke ×1.5 (it lingers).
- **Plumes:** one per smoke source `{source, x, y, dirTo, len: 15, halfAngle: 30}`.
- **Warnings:** `CO_RISK` if venue type is tent/banquet_hall and any heater kind gas/coal, angithi or bonfire exists ("Carbon monoxide risk: use electric heaters indoors or keep tent sides open"); `FOG` if visibility < 300 m at that hour; `HIGH_WIND` if wind > 25 km/h; `KIDS_NEAR_FLAME` (one per table) if a table centre is within 3 m of an angithi, coal/gas heater or bonfire ("Table T12 is within 3 m of an open flame: the solver will keep kids away"). C's solver uses the same 3 m rule as a hard constraint.

### Done when
`GET /events/{e}/scores?hour=22` returns sensible numbers for the lawn template, with the real Jaipur forecast if the date is within 16 days, otherwise the fallback.

---

## Branch 4 · `venue/editor-ui` (Fri PM, merge by 8 PM)

Needs D's `live/ui-shell` (merged Thursday night).

### Files
| File | Contents |
|---|---|
| `frontend/src/types.ts` | **Every TypeScript type in contract Section 7, copied exactly.** (If B, C or D need types before this lands, they copy the same block; whoever lands later deletes the duplicate) |
| `frontend/src/api/venue.ts` | Hooks: `useVenueTemplates()`, `useEvents()`, `useEvent(e)`, `useCreateEvent()`, `useSaveVenue(e)`, `useScores(e, hour)` (staleTime 5 min), `useRides(e)` |
| `frontend/src/mocks/venue.ts` | Mock handlers for every A endpoint using `@data/venues/open_lawn_40.json` and a fake scores generator |
| `frontend/src/components/floorplan/FloorPlanCanvas.tsx` | react-konva `Stage` that auto-fits the venue size to its container width (keeps aspect ratio). Draws background (lawn green-ish, tent beige, hall grey), features with icons/emoji labels (🚪 gate, 🎤 DJ, 🔥 heater, 🪔 angithi, 🚻 washroom, ♿ ramp, ⛩️ mandap, 🎭 stage, 🍛 buffet, 💃 dance floor, ⚫ pillar), open sides as a dashed line, tables as circles labelled with the id, coloured by the selected `view` via `HeatLayer`. Props and `useFloorPlan()` context exactly as contract 11.3. `editable` → drag tables and features (snap to 0.5 m), right-click/long-press menu to delete; `onVenueChange` fires on drag end. Renders `children` as extra layers |
| `frontend/src/components/floorplan/HeatLayer.tsx` | Colours table fills by view (contract 11.5 scales) + a legend box in the corner |
| `frontend/src/components/floorplan/SmokePlume.tsx` | Translucent grey wedges from `scores.plumes` (Konva `Wedge`, rotation from `dirTo`, bearing convention from geometry.py) |
| `frontend/src/components/floorplan/TimeSlider.tsx` | Slider 18–26 with labels "6 PM … 2 AM", play ▶ button that steps hourly every 1.2 s; calls `onChange(hour)` |
| `frontend/src/components/floorplan/MiniMap.tsx` | Read-only small `FloorPlanCanvas` (view none) with a pulsing marker on `tableId` |
| `frontend/src/pages/Events.tsx` | List of my weddings (cards) + "New wedding" dialog: name, date (default today), template picker → create → go to `/events/:id/venue` |
| `frontend/src/pages/VenueEditor.tsx` | Left toolbar: add table / add feature (type select) / delete; venue type and name fields; view toggle Warmth/Noise/Smoke/None; `TimeSlider`; weather chip ("10 PM · 6°C · wind 9 km/h from NW · visibility 900 m"); warnings banner (red for CO_RISK); Save button (`PUT venue`) with a dirty-state indicator |
| (no `App.tsx` change) | `Events.tsx` and `VenueEditor.tsx` already exist as placeholders from D; overwrite them |

### Done when
On the deployed or local frontend you can create a wedding, drag the heater and see table colours change after Save (scores recomputed), toggle the three views, play the time slider, and see the smoke wedge rotate with the wind.

---

## Branch 5 · `venue/rides-fog` (Sat AM, merge by 12:30 PM)

### Files
| File | Contents |
|---|---|
| `backend/functions/rides/grouping.py` | Pure function `group_rides(event, guests, weather_by_hour, venue) -> {rides, advice}`. Only guests with `rsvp yes` and status not `no_show`/`released`. (1) departure hour = `leaving_to_hour`; bucket by 20-min windows. (2) Within a bucket, direction = 8-way from `bearing(venue.location → homeLatLng)` (use lat/lng→approx metres: dx = Δlng·111·cos(lat), dy = Δlat·111 km) and `distanceKm`. (3) Sort by distance, pack groups ≤ 4; **keep families together when possible**; every group with someone aged ≥ 65 must include someone aged 18–60 (swap between groups in the same bucket if needed). (4) Driver = a `hasCar` guest in the group, else `null` ("book 1 cab"). (5) Gate = the nearest open gate to the group's tables (most common). (6) `fogAdvice`: if visibility at the departure hour < 300 m and distanceKm > 20 → "Fog after {h}: leave by {last hour with vis ≥ 500 m} or stay"; null otherwise. Guests without `homeLatLng` go in an "unknown area" list in `advice` |
| `backend/functions/rides/app.py` | `GET /events/{e}/rides`: loads guests; geocodes missing `homeLatLng` from `homeArea` with Location Service `search_place_index_for_text(IndexName=PLACE_INDEX, Text=homeArea, BiasPosition=[lng,lat], MaxResults=1)` and **saves** the result to the guest (`update_guest`); then `group_rides`; returns `{rides, advice}`. Cache the result for 2 min in a `RIDES` item |
| `frontend/src/pages/Rides.tsx` | Fog banner (from advice), groups as cards: leave time, gate, area + direction arrow, guests (first names + ages), driver or "🚕 book 1 cab"; filter by leaving time |
| `backend/template.yaml` | `RidesFunction` + IAM `geo:SearchPlaceIndexForText` on the PlaceIndex |
| `backend/tests/test_venue_rides.py` | Groups never exceed 4; an elder is always grouped with an 18–60 guest; fog advice appears when visibility is low and the guest lives far away; no driver → `driverId null` |

### Done when
The Rides page shows sensible groups for the sample wedding (B's generator gives `homeLatLng` for most guests, so geocoding is only for new ones).

---

## Branch 6 · `venue/ci-deploy` (Sat PM, merge by 8 PM)

### Files
| File | Contents |
|---|---|
| `.github/workflows/ci.yml` | On `pull_request` to main: job `backend` (setup-python 3.12, `pip install -r backend/requirements-dev.txt -r backend/functions/solver/requirements.txt` if present, `cd backend && python -m pytest -q`), job `frontend` (setup-node 20, `cd frontend && npm ci && npm run build`) |
| `.github/workflows/deploy-backend.yml` | On `push` to main (paths `backend/**`): `permissions: id-token: write, contents: read`; `aws-actions/configure-aws-credentials@v4` with `role-to-assume: ${{ secrets.AWS_DEPLOY_ROLE_ARN }}`, region ap-south-1; `aws-actions/setup-sam@v2`; `sam build --use-container`; `sam deploy --stack-name kb-prod --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides Stage=prod BedrockModelId=${{ vars.BEDROCK_MODEL_ID }} SesFrom=${{ vars.SES_FROM }} FrontendUrl=${{ vars.FRONTEND_URL }} DemoMode=true` |
| `amplify.yml` | `appRoot: frontend`, preBuild `npm ci`, build `npm run build`, artifacts `dist/**/*`, cache `node_modules` |
| `docs/deploy.md` | Step-by-step for the team (below) |

### One-time console steps (write them in `docs/deploy.md`, then do them)
1. **GitHub OIDC:** IAM → Identity providers → add `token.actions.githubusercontent.com` (audience `sts.amazonaws.com`). Role `kb-github-deploy` that trusts `repo:<org>/shaadi-sorted:ref:refs/heads/main`, with AdministratorAccess for the hackathon. Put its ARN in GitHub secret `AWS_DEPLOY_ROLE_ARN`; set repo variables `BEDROCK_MODEL_ID`, `SES_FROM`, `FRONTEND_URL`.
2. **Amplify Hosting:** connect the GitHub repo, branch `main`, monorepo app root `frontend`. Environment variables from the `kb-prod` outputs: `VITE_API_URL`, `VITE_USER_POOL_ID`, `VITE_USER_POOL_CLIENT_ID`, `VITE_USE_MOCKS=false`. Rewrites: `</^[^.]+$|\.(?!(css|gif|ico|jpg|jpeg|js|png|txt|svg|woff|woff2|ttf|map|json|webp|mp3|webm)$)([^.]+$)/>` → `/index.html` (200).
3. Put the Amplify URL into the `FRONTEND_URL` variable and redeploy (so CORS and email links use it).
4. Create the demo coordinator user in the `kb-prod` Cognito pool.

### Done when
Merging any PR redeploys `kb-prod` automatically, the Amplify URL serves the app, you can log in, and the app works end to end.

---

## Sunday · `venue/polish` + video
- Fix bugs reported by D's full test; make sure the lawn template looks great on video.
- **Video editing and submission** (D gives you the demo data, B the script text, C the console clips). Your scenes: venue editor → weather views → smoke cone → time slider to 11 PM fog → rides page.
- Upload to YouTube (unlisted), **check it opens in a signed-out browser**, submit the form by 10 PM.

## What others need from you, and when
| Who | Needs | By |
|---|---|---|
| Everyone | template base, `kb` layer (db/http/models/geometry), deployed health check | Thu 11:30 PM |
| C | `kb.scoring`, `ScoresComputeFunctionArn`, venue templates | Fri 4 PM |
| C, D, B | `FloorPlanCanvas` + `MiniMap` + `types.ts` | Fri 8 PM |
| D | `Rides` data for the dashboard | Sat 12:30 PM |
| Everyone | `kb-prod` + Amplify auto-deploy | Sat 8 PM |
