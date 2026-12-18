# Team handoff: Shaadi Sorted 🪔

Commit this folder to the repo as **`docs/handoff/`** (Person A, in the first branch).

| File | For |
|---|---|
| `00_SHARED_CONTRACT.md` | **Everyone.** Data shapes, API, shared code, AWS rules, schedule. It wins over the briefs. |
| `A_venue_weather_deploy.md` | Person A: venue, weather scores, rides, AWS base + **deployment** |
| `B_guests_ai_voice.md` | Person B: sample data, guests (+ leaving time), Bedrock rules and explanations, Dadi voice kiosk |
| `C_solver_planning.md` | Person C: OR-Tools solver (nobody alone, singles, out of sight), Step Functions planning, fixes (incl. ♿), standby |
| `D_live_night_ui.md` | Person D: **UI shell**, guest page (incl. leaving picker), check-in, seat holds, table QR feedback, dashboard |

## How each person uses it with their AI assistant
Open the repo in your AI coding tool and paste:

> Read `docs/handoff/00_SHARED_CONTRACT.md` and `docs/handoff/<YOUR FILE>.md`. Implement only the branch `<BRANCH NAME>` exactly as specified. Only create or edit files listed as mine (and my marked section of `backend/template.yaml`). Use the shapes, endpoints and function signatures from the contract exactly. Write the listed tests and run them. Then tell me how to deploy to my stack `kb-<my name>` and check it works.

Do **one branch at a time**, in the order in your brief. Merge in the order in contract Section 3, and post "✅ merged, next person you're up" in the team chat.

## Order tonight
1. **A:** `venue/setup-infra` (AWS + template + shared `kb` layer + these docs)
2. **D:** `live/ui-shell` (frontend skeleton everyone plugs into)
3. **B:** `ai/sample-data` (the 400-guest wedding everyone tests with)
4. **C:** `solver/core` (runs locally on B's data)

Always check what the AI wrote before you merge: run the tests, deploy to your own stack, click through your pages.
