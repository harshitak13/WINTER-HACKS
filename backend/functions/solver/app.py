"""Solve step of the PlanSeating and Replan state machines (Person C). Not an HTTP function.

{eventId, planVersion, mode, reason?, moveGuest?} -> {eventId, planVersion, explainGuestIds}

Saves the plan, then copies each guest's table onto the guest. If anything fails the plan
is saved as "failed" with the reason, and the error is raised so the state machine stops.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from kb import db, scoring, weather
from solver.nobody_alone import needs_company
from solver.solve import solve
from solver.units import build_units

HOURS = range(18, 27)
NOT_COMING = {"no_show", "released"}
MAX_EXPLAIN = 200


def lambda_handler(event, context=None):
    e, version, mode = event["eventId"], int(event["planVersion"]), event.get("mode") or "full"
    try:
        return _plan(e, version, mode, event.get("moveGuest"))
    except Exception as exc:
        print(json.dumps({"level": "error", "msg": "solve failed", "eventId": e, "planVersion": version,
                          "error": str(exc)[:500]}))
        db.update_item(f"EVENT#{e}", f"PLAN#{version:04d}", version=version, status="failed", mode=mode,
                       error=str(exc)[:500] or type(exc).__name__)
        raise


def _plan(e: str, version: int, mode: str, move: dict | None = None) -> dict:
    ev = db.get_event(e)
    if ev is None:
        raise ValueError(f"event {e} not found")
    everyone = db.list_guests(e)
    guests = [g for g in everyone if g.get("rsvp") != "no" and g.get("status") not in NOT_COMING]
    rules = db.get_rules(e)
    prev = latest_done(e, version) if mode == "replan" else None
    fixed = {}
    if prev:
        # `tableId` is the live seat: it already includes swaps and accepted standby offers.
        for g in guests:
            if g.get("tableId"):
                prev["assign"][g["id"]] = g["tableId"]
                if g.get("status") == "arrived" or g.get("vipLock"):
                    fixed[g["id"]] = g["tableId"]

    barred = {}
    if move:
        # A fix asked for another table: this guest, with the family at their table, may move even after arriving.
        who = next((g for g in guests if g["id"] == move["guestId"]), None)
        for g in guests if who else []:
            if g["familyId"] == who["familyId"] and g.get("tableId") == who.get("tableId"):
                fixed.pop(g["id"], None)
                barred[g["id"]] = set(move.get("avoidTables") or [])

    result = solve(ev, guests, rules, load_scores(ev), prev_plan=prev, fixed=fixed,
                   time_limit=float(os.environ.get("SOLVE_SECONDS", "20")),
                   workers=int(os.environ.get("SOLVER_WORKERS") or min(8, max(2, os.cpu_count() or 2))),
                   barred=barred)

    # Someone who did not move keeps the explanation they already had.
    moved = set(result["moved"])
    kept = {g: text for g, text in ((prev or {}).get("explanations") or {}).items()
            if g in result["assign"] and g not in moved}
    plan = {"version": version, "status": "done", "mode": mode, **result, "explanations": kept,
            "createdAt": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")}
    db.put_plan(e, plan)

    latest = db.get_event(e) or ev
    if version > latest.get("planVersion", 0):      # a slower, older solve must not undo a newer plan
        save_tables(e, everyone, result["assign"])
        # Only clear the changes this solve has seen; edits made meanwhile still count.
        left = max(0, latest.get("pendingChanges", 0) - ev.get("pendingChanges", 0))
        db.update_event(e, planVersion=version, pendingChanges=left)

    explain = explain_ids(guests, rules, result, ev, None if prev is None else set(kept))
    print(json.dumps({"msg": "plan saved", "eventId": e, "planVersion": version, "mode": mode,
                      "moved": len(moved), "explain": len(explain)}))
    return {"eventId": e, "planVersion": version, "explainGuestIds": explain}


def latest_done(e: str, before: int) -> dict | None:
    """The newest finished plan older than `before` (the placeholder for this run is newer)."""
    for v in range(before - 1, 0, -1):
        plan = db.get_plan(e, v)
        if plan and plan.get("status") == "done":
            return plan
    return None


def load_scores(ev: dict) -> dict[int, dict]:
    """Cached scores; computed here when expired or cleared (a re-plan has no Scores step)."""
    out = {}
    for h in HOURS:
        item = db.get_item(f"EVENT#{ev['id']}", f"SCORE#H{h}")
        if item and item.get("ttl", time.time() + 1) > time.time():
            out[h] = item
    missing = [h for h in HOURS if h not in out]
    if missing:
        loc = ev["venue"]["location"]
        wx = weather.hourly(loc["lat"], loc["lng"], ev["date"])
        out.update({h: scoring.compute(ev["venue"], wx, h) for h in missing})
    return out


def save_tables(e: str, guests: list[dict], assign: dict[str, str]) -> None:
    """One field per guest: rewriting whole guests would undo a check-in made during the solve."""
    for g in guests:
        table = assign.get(g["id"])
        if g.get("tableId") != table:
            try:
                db.update_guest(e, g["id"], tableId=table)
            except KeyError:
                pass        # deleted while we were solving


def explain_ids(guests: list[dict], rules: list[dict], result: dict, ev: dict,
                explained: set[str] | None) -> list[str]:
    """Who gets a personal explanation, most interesting first. `explained` is set on a re-plan."""
    if explained is not None:
        moved = result["moved"]
        new = [g["id"] for g in guests if g["id"] not in explained and g.get("tableId") is None]
        return list(dict.fromkeys(moved + new))[:MAX_EXPLAIN]
    small = [g for u in build_units(guests, rules, ev) if needs_company(u) and u.size == 1 for g in u.guestIds]
    ids = ([g["id"] for g in guests if g.get("vipLock")]
           + [g for r in rules for g in r.get("guests") or []]
           + [g["id"] for g in guests if g.get("singlesOptIn")] + small
           + [g["id"] for g in guests if g.get("needs")])
    return [g for g in dict.fromkeys(ids) if g in result["assign"]][:MAX_EXPLAIN]
