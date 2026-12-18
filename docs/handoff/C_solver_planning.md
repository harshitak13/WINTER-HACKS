# Person C · Solver, Planning Workflows, Fixes & Standby

> **Prompt for your AI assistant:** You are implementing Person C's part of *Shaadi Sorted*. First read `docs/handoff/00_SHARED_CONTRACT.md`; it overrides anything here. Implement **one branch at a time** in the order below. Create or edit **only** the files listed for that branch, plus the `# ===== C =====` section of `backend/template.yaml`. Use the exact data shapes, endpoints and function signatures from the contract. Write the listed tests, run them, and tell me how to deploy (`sam deploy --stack-name kb-<me>`) and check the result.

**You own:** the brain of the app. The OR-Tools seating solver (all rules, including **nobody alone** and the singles table), the Step Functions that plan and re-plan, fewest-moves re-planning, the fixes engine for live alerts (including **♿ requests**), standby offers, and the Plan page.

**AWS services you set up:** AWS Step Functions (PlanSeating + Replan), Lambda **container image** (ECR, built by SAM), Amazon EventBridge (publishes `PlanReady`), DynamoDB conditional writes, CloudWatch logs and metrics.

---

## Branch 1 · `solver/core` (Thu night → Fri AM, merge by 12:30 PM)

Runs **locally** on `data/sample_event.json` (from B) and `kb.scoring` (from A; until it lands, use a stub score function in the test fixture).

### Files
| File | Contents |
|---|---|
| `backend/functions/solver/requirements.txt` | `ortools>=9.10,<10` |
| `backend/functions/solver/units.py` | `build_units(guests, rules) -> list[Unit]`. A **unit** = guests seated together: each family, **except** split into chunks of ≤ table size if larger (chunks get a `same_family_group` link so the solver keeps them at **neighbouring tables**: centres ≤ 6 m apart). Hard `together` rules merge families into one group; hard `same_table` rules merge units when the combined size fits a table, otherwise they become soft. Each unit has: `id`, `guestIds`, `size`, `wheelchair` (count), aggregated flags: `coldPrio` (max over members: age ≥ 70 or infant/pregnant/elderly_frail → 3; 60–69 → 2; else 0.5), `quietNeed` (hearing, infant, age ≥ 70 → 1), `smokeSensitive` (asthma, infant, pregnant → 1), `kids` (any age ≤ 12), `leaveHour` (earliest member via `leaving_to_hour`), `staysForPheras`, `elderly`, `diet` (jain/kids), `singles` (all members singlesOptIn and size 1), `vip` (any vipLock), `side`, `ages`. Also `known_people(u, v)`: count of people in v known to someone in u (from `knows`, both directions, outside their own family); `shares_trait(u, v)`: True if any member pair shares city (non-Jaipur, i.e. both out-of-town from the same city), work, college, or (same side **and** same ageBand) |
| `backend/functions/solver/model.py` | `build_model(event, units, rules, scores_by_hour, prev_plan=None, fixed=None) -> (CpModel, vars)`. Boolean `x[u,t]` for every unit and non-buffer table (singles tables only for singles units). **Hard constraints:** (1) each unit at exactly one table; (2) capacity `Σ size·x ≤ seats` (buffer tables excluded entirely, so they stay empty); (3) wheelchair `Σ wheelchair·x ≤ wheelchairSlots`; (4) hard `apart` pairs never at the same table; (5) chunks of the same family at tables ≤ 6 m apart (`x[a,t1] + x[b,t2] ≤ 1` for far pairs); (6) **kids units never at a table within 3 m of an open flame** (angithi, coal/gas heater, bonfire); (7) `fixed_table` rules and `fixed` dict (arrived/locked guests) pinned; (8) locked tables: only units already assigned there in `prev_plan` or with a fixed_table rule |
| `backend/functions/solver/objective.py` | `add_objective(model, vars, units, tables, scores, venue, rules)`. Normalise each table metric to 0..1 across tables. Terms (maximise): `+10·coldPrio·warmthNorm` (use the score at the unit's main hour: min(leaveHour, 22)), `−8·quietNeed·noiseNorm`, `−15·smokeSensitive·smoke`, `−4·[leaveHour ≤ 22.5]·exitDistNorm` (**early leavers near an open gate**), `−4·staysForPheras·mandapDistNorm`, `−3·elderly·washroomDistNorm`, `−2·diet·counterDistNorm`, soft rules (`prefer_near`/`prefer_far` with weight on the feature distance norm; soft `apart`/`same_table` with weight), and **nobody alone** (below). Use integer coefficients (scale by 100) |
| `backend/functions/solver/nobody_alone.py` | For each unit `u` that is **not** a big family (only units with size ≤ 2, or flagged loners) and each table `t`: `known(u,t) = Σ_v known_people(u,v)·x[v,t]`, `trait(u,t) = Σ_v shares_trait(u,v)·x[v,t]`. New bools `k[u,t]`, `m[u,t]`: `known(u,t) ≥ 2·k[u,t]`, `trait(u,t) ≥ m[u,t]`, and `x[u,t] ≤ k[u,t] + m[u,t] + alone[u]`. Objective `−50·alone[u]`. This is the exact rule: **≥ 2 known people outside their own family at the table, or ≥ 1 person with something in common**. For units of size ≥ 3 the family itself is company, so skip them. Export `count_alone(assign, units) -> int` for metrics (computed from the solution, not the slack) |
| `backend/functions/solver/solve.py` | `solve(event, guests, rules, scores_by_hour, prev_plan=None, fixed=None, time_limit=20) -> dict` returning a `Plan`-shaped dict (without version): `assign` (guestId → tableId), `moved`, `metrics` (knowsNobody, warmSeatsToPriorityPct = share of coldPrio-3 guests at tables in the warmest third, feudsSeparated, solveSeconds, objective), `reasons` (per guest, 1–3 facts in English, e.g. "warmest table with wheelchair space", "upwind of the angithi", "near Gate 1 for your 10:30 exit", "sits with 2 colleagues from Infosys", "next to family"), `relaxed`. Solver params: `max_time_in_seconds = time_limit`, `num_search_workers = 8`. If INFEASIBLE or UNKNOWN with no solution → retry **relaxed** (drop nobody-alone and soft rules, make neighbour-chunk a soft penalty) → if still nothing, raise |
| `backend/functions/solver/run_local.py` | `python -m solver.run_local data/sample_event.json` prints metrics + per-table summary |
| `backend/tests/test_solver_core.py` | With the sample data: solves in ≤ 25 s locally; every guest assigned once; no table over capacity; g010 and g011 at different tables; wheelchair guests only at wheelchair tables within slots; buffer tables empty; kids never within 3 m of a flame; singles table has only opt-in guests; `knowsNobody` == 0 (or ≤ 1 if impossible); Rohit (g030) has ≥ 2 known people or a shared-trait match at his table |

### Done when
`run_local` prints a full plan in ≤ 20 s with knowsNobody 0 and every hard rule satisfied.

---

## Branch 2 · `solver/plan-stepfn` (Fri PM, merge by 7 PM)

Needs A's `ScoresComputeFunctionArn` (4 PM) and B's `ExplainFunctionArn` stub (6 PM).

### Files
| File | Contents |
|---|---|
| `backend/functions/solver/Dockerfile` | `FROM public.ecr.aws/lambda/python:3.12` · `COPY functions/solver/requirements.txt .` · `RUN pip install -r requirements.txt` · `COPY layers/common/kb ${LAMBDA_TASK_ROOT}/kb` · `COPY functions/solver/ ${LAMBDA_TASK_ROOT}/solver/` · `CMD ["solver.app.lambda_handler"]` (the container can't use the layer, so it copies `kb`) |
| `backend/functions/solver/app.py` | Step Functions handler. Input `{eventId, planVersion, mode, reason?}`. Load event, guests (rsvp ≠ "no", status ≠ "no_show"/"released"), rules, scores for hours 18–26 (`kb.db.get_scores`). For `mode: "replan"` load the previous plan and fixed guests (status `arrived`, or vipLock with a table). Call `solve`. Save with `kb.db.put_plan(e, {version, status:"done", mode, …})`, update each guest's `tableId` (batch), set `event.planVersion` and `pendingChanges = 0`. Return `{eventId, planVersion, explainGuestIds}` where explainGuestIds = guests with needs, VIPs, rule-related, loners, singles and moved guests (max 200). On exception: save the plan as `failed` with `error`, then re-raise |
| `backend/functions/plan_api/app.py` | `POST /events/{e}/solve`: `require_owner`; `version = next_plan_version(e)`; save a placeholder plan `{version, status:"solving", mode:"full"}`; `sfn().start_execution(stateMachineArn=PLAN_SM_ARN, name=f"{e}-v{version}-{ts}", input=…)`; return `{executionArn, planVersion}`. `GET /events/{e}/plan[?version]` → plan or 404. `POST /events/{e}/rsvp`: hands the new guests to B's bulk logic **by writing them directly** with `kb.db.put_guests` after filling defaults (reuse a small `fill_defaults` you copy from the contract rules: id, token, ageBand, status), then starts **Replan** (`mode:"replan"`, reason "late RSVP"). `POST /events/{e}/replan {reason}` → starts Replan. Also a **`finalize_handler`** for the last step: publishes `events().put_events(Entries=[{Source:"kb.plan", DetailType:"PlanReady", Detail: json({eventId, planVersion, mode}), EventBusName:"default"}])` |
| `backend/statemachines/plan_seating.asl.json` | `Scores` (Task `lambda:invoke` `${ScoresComputeFunctionArn}` with `{eventId, hours:[18,…,26]}`, Retry 2) → `Solve` (`${SolverFunctionArn}`, TimeoutSeconds 120, Catch → `MarkFailed`) → `Explain` (`${ExplainFunctionArn}` with `{eventId, planVersion, guestIds.$: $.explainGuestIds}`, Catch → continue to Finalize, since explanations are optional) → `Finalize` (`${FinalizeFunctionArn}`) → Succeed. `MarkFailed` → Fail. Use `ResultPath`/`OutputPath` so `eventId` and `planVersion` flow through |
| `backend/statemachines/replan.asl.json` | Same as above but **skips `Scores`** (uses cached scores) and Explain only gets moved guests |
| `backend/template.yaml` (C section) | `SolverFunction` (`PackageType: Image`, `Architectures: [x86_64]`, `MemorySize: 2048`, `Timeout: 120`, `Metadata: {DockerContext: ., Dockerfile: functions/solver/Dockerfile, DockerTag: python3.12-v1}`, **no Layers**, env from Globals, DynamoDB CRUD). Image functions can't use layers, which is why Globals has **no** `Layers` and every zip function lists `Layers: [!Ref CommonLayer]` itself (A's template already does this). Also: `PlanApiFunction` (routes), `FinalizeFunction`, `PlanSeatingStateMachine` and `ReplanStateMachine` (`AWS::Serverless::StateMachine`, `Type: STANDARD`, `DefinitionUri`, `DefinitionSubstitutions` with the 4 ARNs (`!GetAtt ScoresComputeFunction.Arn`, `!GetAtt SolverFunction.Arn`, `!GetAtt ExplainFunction.Arn`, `!GetAtt FinalizeFunction.Arn`), `Policies: LambdaInvokePolicy` for each). `PlanApiFunction` env `PLAN_SM_ARN`, `REPLAN_SM_ARN` + `StepFunctionsExecutionPolicy`. `FinalizeFunction` policy `events:PutEvents`. Outputs `PlanSeatingStateMachineArn`, `ReplanStateMachineArn` |
| `backend/tests/test_solver_app.py` | `app.lambda_handler` with moto DynamoDB + the sample data: saves plan version 1 with status done and updates guest tableIds; `finalize_handler` calls put_events (monkeypatch) |

### Done when
`POST /events/edemo1/solve` on your stack → the Step Functions graph in the console goes green → `GET /plan` returns status done in ≤ 60 s.

---

## Branch 3 · `solver/plan-ui` (Fri PM, merge by 9 PM; after A's editor-ui at 8 PM)

### Files
| File | Contents |
|---|---|
| `frontend/src/api/plan.ts` | `usePlan(e, version?)` (refetchInterval 2000 while `status === "solving"`), `useSolve(e)`, `useReplan(e)`, `useRsvp(e)` |
| `frontend/src/mocks/plan.ts` | Mock solve that returns a plan after 3 s, built by assigning sample families to tables in order |
| `frontend/src/components/floorplan/GuestLayer.tsx` | Konva layer for `FloorPlanCanvas` children: for each table, guests as small dots around the circle (up to 12 positions), colour by side (bride `#E11D48`, groom `#2563EB`), icon overlay for needs (♿, 👶, 🫁 asthma, 🤰), gold ring for VIP, 💘 for singles; hover tooltip with name; click → `onGuestClick(guestId)`. Props `{guests, plan, highlightGuestIds?, onGuestClick}`. Uses `useFloorPlan().toPx` |
| `frontend/src/components/floorplan/MovedHighlight.tsx` | Pulsing ring animation on moved guests' dots + a dashed arrow from the old table to the new one (previous plan version) |
| `frontend/src/pages/Plan.tsx` | Layout: left = `FloorPlanCanvas` (view toggle + A's `TimeSlider`) with `GuestLayer` and `MovedHighlight` inside; right = tabs **Rules** (B's `RulesChat`), **Metrics**, **Late RSVP**. Top bar: **Solve** button (disabled while solving; shows a step progress Scores → Solve → Explain → Done using plan status + elapsed time), a "pending changes: N, Re-plan" banner when `event.pendingChanges > 0`, plan version selector. **Metrics cards:** "👥 Guests who know nobody at their table" (big number, green when 0, with the previous value crossed out, e.g. ~~37~~ → 0, computed for an unsolved/random baseline), "🔥 Warm seats to elders & infants %", "⚔️ Feuds separated & out of sight", "⏱️ Solved in N s", "relaxed" warning if set. **Late RSVP tab:** small form (name, family, side, age, needs, leaving) + "Add family of N" → `useRsvp` → after done, toast "Only N guests moved" and highlight them. Clicking a guest opens B's `WhySeatPanel`. Clicking a table shows its guests and scores |

### Done when
The core demo works on the deployed site: open Plan → Solve → progress → floor plan fills with coloured dots → "knows nobody 0" → click Dadi → explanation (stub text until B's Saturday merge).

---

## Branch 4 · `solver/replan-sight-singles` (Sat AM, merge by 1:30 PM)

### Files
| File | Contents |
|---|---|
| `backend/functions/solver/replan.py` | `add_min_moves(model, vars, units, prev_assign, fixed)`: for each unit with a previous table `p`, `moved[u] = 1 − x[u,p]`; objective `−100·Σ size(u)·moved[u]` (moving a family of 5 costs more than moving 1). Guests with status `arrived` are **hard-fixed** to their current table; VIPs too. New guests (no prev) are free. `moved` list in the plan = guests whose table changed |
| `backend/functions/solver/sight_singles.py` | **Out of sight:** for every hard `apart` rule with `outOfSight` (and every feud in the sample), precompute `sees[t1][t2] = kb.geometry.tables_see(t1, t2, venue)` once per solve and add `x[a,t1] + x[b,t2] ≤ 1` for every visible pair. **Singles:** tables with `singles: true` only accept singles units (already in model.py); add soft terms `−5·|brideCount − groomCount|` and `−3·(maxAge − minAge)` per singles table (via helper int vars), and prefer it near the dance floor. If fewer than 4 singles opt in, leave the singles table out (set its seats to 0) so nobody sits alone there |
| `backend/functions/solver/solve.py` | Wire in `replan` and `sight_singles`; add reasons "can't see Bunty mama from here 😄" style facts in English ("out of sight of a feuding relative"), "singles table near the dance floor" |
| `backend/tests/test_solver_replan.py` | Adding a 6-person family moves ≤ 10 existing guests; arrived guests never move; g010 and g011 are not visible from each other (use `tables_see`); the singles table only has opt-ins, with both sides represented |

### Done when
On the Plan page, Late RSVP of a 6-person family → "Only N guests moved" with N ≤ 10, highlighted with arrows.

---

## Branch 5 · `solver/fixes-standby` (Sat PM, **merge by 6 PM, before D's feedback branch**)

### Files
| File | Contents |
|---|---|
| `backend/layers/common/kb/seating/__init__.py` | empty |
| `backend/layers/common/kb/seating/fixes.py` | `suggest_fixes(event, guests, plan, scores, table_id, counts, reporter_token=None) -> list[Fix]`, easiest first. **Cold** (counts.cold ≥ 3): (1) `shawls` effort 1: "Send {n} shawls to {T}" where n = min(guests at table, counts.cold + 2); (2) `heater_move` effort 2: for every portable heater within 12 m, try moves of ±1/±2 m in x and y, compute `Σ coldPrio · Δwarmth` over all tables with `kb.scoring.warmth_at` using the current hour's weather, keep the best move with gain at this table ≥ 1.5°C and no other table losing > 1°C: "Move Heater {id} {2 m left}: {T} +{g}°C"; (3) `swap` effort 3, needsConsent: pick guest A at T with the highest coldPrio and guest B at a warmer table (warmth ≥ T's + 2°C) with coldPrio ≤ 0.5 and no needs, where the swap breaks no hard rule (apart, family chunk, wheelchair, kids flame) → "Swap {A} with {B} (asks {B} first)". **Loud** (counts.loud ≥ 3): (1) `swap` effort 2, needsConsent: move the most noise-sensitive guest at T (highest quietNeed, then age) to a table ≥ 8 dB quieter, swapping with a willing guest there who has quietNeed 0 and no needs, breaking no hard rule; (2) if no such swap exists, `replan_guest` effort 3 for that guest ("Move {name} to a quieter table (re-plan, fewest moves)"). **Access (♿)** (counts.access ≥ 1): (1) `chair` effort 1: "Bring 1 chair to {T}"; (2) `wheelchair_space` effort 1 if `table.wheelchairSlots > 0`: "Clear wheelchair space at {T} (move 1 chair aside)"; (3) if `reporter_token` belongs to a guest at T without `wheelchair` in needs and T has no free wheelchair slot → `replan_guest` effort 3: "Move {name} to a wheelchair-accessible table (re-plan, fewest moves)" with `params.guestId`. Each fix gets `textHi` for usher-friendly display (simple Hindi) |
| | `apply_fix(event_id, table_id, fix) -> dict`: `shawls`/`chair`/`wheelchair_space` → mark the alert `resolved`; `heater_move` → update that feature's x/y in the venue (`kb.db.update_event`), delete cached scores so they recompute, resolve; `swap` → create `SWAP#{s}` (state pending, GSI1 `SWAP#{s}`), `kb.notify.notify_guest(B, "swap", …)` (D's notify; if not merged yet, skip), return `{ok, swap}`; `replan_guest` → add `wheelchair` to the guest's needs, start Replan (reason "wheelchair request"), return `{ok, executionArn}` |
| `backend/layers/common/kb/seating/standby.py` | `standby_candidates(...)`: guests who are `arrived` and either at a table colder than the released one by ≥ 2°C with coldPrio ≥ 2, or have no table (walk-ins / `tableId null`), fitting the seat count and breaking no hard rule; ranked by `coldPrio × warmth gain`; top 3. `offer_released_seat(event_id, table_id, seats)`: compute candidates; none → None; else create `OFFER#{o}` (`expiresAt` +10 min, or +2 min in demo mode), GSI1 `OFFER#{o}`, notify each candidate (`kb.notify.notify_guest(g, "offer", tableId=…)` if available). `accept_offer(offer_id, token)`: load the offer via GSI1, check the token's guest is in `offeredTo`, `update_item(..., condition="attribute_not_exists(acceptedBy) OR acceptedBy = :null", acceptedBy=guestId)`; on success move the guest: update `guest.tableId` and `plan.assign` in the latest plan (`SET assign.#g = :t`); return `(True, tableId)`; on condition failure `(False, None)` |
| `backend/functions/fixes_api/app.py` | `GET /events/{e}/alerts` (query `ALERT#`), `POST /events/{e}/alerts/{t}/apply {fixId}` → `apply_fix`, `POST /offers/{o}/accept {token}` → 200 `{ok, tableId}` or 409 `{error:"Seat already taken"}`, `POST /swaps/{s}/reply {token, yes}` → only guest B may reply; yes → swap the two guests' tables in guests + latest plan, state accepted, notify A ("moved"); no → declined |
| `frontend/src/api/alerts.ts` | `useAlerts(e)` (refetch every 5 s), `useApplyFix(e)`, `useAcceptOffer()`, `useSwapReply()`, used by D's Dashboard and GuestPage |
| `frontend/src/mocks/plan.ts` | Add mock alerts (one cold alert on T14 with 3 fixes) and offer/swap handlers |
| `backend/template.yaml` (C section) | `FixesApiFunction` (routes; policies DynamoDB CRUD, `states:StartExecution` on ReplanStateMachine, `ses:SendEmail`), env `REPLAN_SM_ARN` |
| `backend/tests/test_solver_fixes.py` | Cold alert returns shawls first; heater move improves the cold table and doesn't hurt others > 1°C; a swap never breaks a feud or a family chunk; access alert returns chair + wheelchair_space (when slots exist) and replan_guest when the reporter needs it; `accept_offer` second caller gets `False` (moto conditional write) |

### Done when
D can import `kb.seating.fixes` and `kb.seating.standby` from the layer; on your stack, `apply_fix` for a heater move changes the venue and the floor-plan colours; two parallel `accept` calls → one 200, one 409.

---

## Sunday · `solver/polish` + architecture diagram
- Tune weights so the demo looks great (Dadi warm, by the washroom, upwind of the angithi; Bunty and Pappu on opposite sides of the stage).
- Make the solve take ≤ 15 s for the video.
- **`docs/architecture.png`**: diagram of Amplify → API Gateway → Lambdas; Step Functions (PlanSeating, Replan, SeatHold); DynamoDB (+ stream); S3; Bedrock, Transcribe, Polly; EventBridge (PlanReady + Scheduler); Location Service; SES; Cognito. Draw it in draw.io/Excalidraw with the official AWS icons, export PNG.
- Record your scenes: Solve with Step Functions graph in the console → "knows nobody 37 → 0" → feuding uncles out of sight → Late RSVP "only N moved".

## What others need from you, and when
| Who | Needs | By |
|---|---|---|
| B | explainGuestIds + `plan.reasons` format | Fri 1 PM |
| D | `PlanReady` EventBridge event, `plan.assign`, plan API | Fri 7 PM |
| D | `kb.seating.fixes`, `kb.seating.standby`, offers/swaps API | **Sat 6 PM** |
