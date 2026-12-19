"""Planning API (Person C).

POST /events/{e}/solve               -> { executionArn, planVersion }  full plan
POST /events/{e}/replan  { reason }  -> { executionArn, planVersion }  arrived guests and VIPs stay put
POST /events/{e}/rsvp    { guests }  -> { executionArn, planVersion }  adds late guests, then re-plans
GET  /events/{e}/plan[?version=n]    -> Plan

finalize_handler is the last step of both state machines: it announces PlanReady, or marks
the plan as failed when an earlier step broke.
"""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from kb import clients, db
from kb.http import HttpError, body, handler, path, query, require_owner
from kb.models import age_band, hhmm_to_hour, new_token

IST = ZoneInfo("Asia/Kolkata")
NEEDS = {"wheelchair", "asthma", "pregnant", "infant", "hearing", "elderly_frail", "diet_jain", "diet_kids"}
MAX_LATE_GUESTS = 50
SOLVING_FOR_AT_MOST = 180       # seconds; after this a "solving" plan is considered dead


# ---------- starting a plan ----------
def _check_idle(e: str) -> None:
    """Two solves at once would fight over the same guests."""
    plan = db.get_plan(e)
    if plan and plan.get("status") == "solving":
        age = datetime.now(IST) - datetime.fromisoformat(plan["createdAt"])
        if age.total_seconds() < SOLVING_FOR_AT_MOST:
            raise HttpError(409, "a plan is already being made, try again in a minute")


def start_plan(e: str, mode: str, reason: str | None = None) -> dict:
    version = db.next_plan_version(e)
    placeholder = {
        "version": version, "status": "solving", "mode": mode, "relaxed": False, "assign": {}, "moved": [],
        "metrics": {"knowsNobody": 0, "warmSeatsToPriorityPct": 0, "feudsSeparated": 0, "solveSeconds": 0,
                    "objective": 0},
        "reasons": {}, "explanations": {}, "createdAt": datetime.now(IST).isoformat(timespec="seconds"),
    }
    db.put_plan(e, placeholder)
    payload = {"eventId": e, "planVersion": version, "mode": mode}
    if reason:
        payload["reason"] = reason
    try:
        arn = clients.sfn().start_execution(
            stateMachineArn=os.environ["PLAN_SM_ARN" if mode == "full" else "REPLAN_SM_ARN"],
            name=f"{e}-v{version}-{int(time.time())}", input=json.dumps(payload))["executionArn"]
    except Exception:
        db.put_plan(e, {**placeholder, "status": "failed", "error": "could not start planning"})
        raise
    print(json.dumps({"msg": "plan started", "eventId": e, "planVersion": version, "mode": mode, "reason": reason}))
    return {"executionArn": arn, "planVersion": version}


# ---------- late guests ----------
def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _late_guest(e: str, p, row: int, gid: str, known: set[str]) -> dict:
    """Partial<Guest> -> full Guest. The Hindi name falls back to the Latin one."""
    def bad(what):
        raise HttpError(400, f"guest {row}: {what}")

    if not isinstance(p, dict):
        bad("must be an object")
    name = p.get("name")
    if not isinstance(name, str) or not name.strip():
        bad("name is required")
    name = name.strip()[:120]
    age = 35 if p.get("age") is None else p["age"]
    if isinstance(age, bool) or not isinstance(age, int) or not 0 <= age <= 120:
        bad("age must be a whole number 0-120")
    side = p.get("side") or "bride"
    if side not in ("bride", "groom"):
        bad("side must be bride or groom")
    needs, knows = p.get("needs") or [], p.get("knows") or []
    if not isinstance(needs, list) or not all(isinstance(n, str) and n in NEEDS for n in needs):
        bad(f"needs must be a list from {', '.join(sorted(NEEDS))}")
    if not isinstance(knows, list) or not all(isinstance(k, str) for k in knows):
        bad("knows must be a list of guest ids")
    leaving = p.get("leaving") or "after_dinner"
    arrival = p.get("expectedArrival") or datetime.now(IST).strftime("%H:%M")
    try:
        if leaving not in ("after_dinner", "after_pheras", "all_night") and not 18 <= hhmm_to_hour(leaving) < 32:
            raise ValueError
        hhmm_to_hour(arrival)
    except ValueError:
        bad("leaving must be after_dinner, after_pheras, all_night or HH:MM; expectedArrival must be HH:MM")
    traits = p.get("traits") or {}
    if not isinstance(traits, dict):
        bad("traits must be an object")
    family = p.get("familyId") or ""
    if not isinstance(family, str):
        bad("familyId must be text")
    return {
        "id": gid, "token": new_token(), "eventId": e, "name": name, "nameHi": p.get("nameHi") or name,
        "familyId": _slug(family) or f"late-{gid}", "side": side, "age": age, "gender": p.get("gender") or "o",
        "needs": list(dict.fromkeys(needs)), "knows": [k for k in dict.fromkeys(knows) if k in known],
        "traits": {**{k: traits.get(k) for k in ("city", "work", "college")}, "ageBand": age_band(age)},
        "singlesOptIn": p.get("singlesOptIn") is True and age >= 18, "vipLock": p.get("vipLock") is True,
        "expectedArrival": arrival, "leaving": leaving, "homeArea": p.get("homeArea"),
        "homeLatLng": p.get("homeLatLng"), "hasCar": p.get("hasCar") is True, "email": p.get("email"),
        "lang": p.get("lang") or ("hi" if age >= 60 else "en"), "rsvp": "yes", "tableId": None, "status": "expected",
    }


def fill_defaults(e: str, partials: list, existing: list[dict]) -> list[dict]:
    known = {g["id"] for g in existing}
    number = max((int(m.group(1)) for g in known if (m := re.match(r"^g(\d+)$", g))), default=0)
    return [_late_guest(e, p, i, f"g{number + i:03d}", known) for i, p in enumerate(partials, 1)]


def rsvp(event, e: str) -> dict:
    partials = body(event).get("guests")
    if not isinstance(partials, list) or not 1 <= len(partials) <= MAX_LATE_GUESTS:
        raise HttpError(400, f"guests must be a list of 1 to {MAX_LATE_GUESTS}")
    guests = fill_defaults(e, partials, db.list_guests(e))
    _check_idle(e)      # before saving, so a refused request adds nobody
    db.put_guests(guests)
    return start_plan(e, "replan", "late RSVP")


# ---------- routes ----------
def get_plan(event, e: str) -> dict:
    raw = query(event, "version")
    if raw is not None and not re.fullmatch(r"\d{1,4}", raw):
        raise HttpError(400, "version must be a number")
    plan = db.get_plan(e, int(raw) if raw is not None else None)
    if plan is None:
        raise HttpError(404, "no plan yet")
    return plan


@handler
def lambda_handler(event, context):
    e = path(event, "e")
    require_owner(event, e)
    route = event["routeKey"]
    if route == "GET /events/{e}/plan":
        return get_plan(event, e)
    if route == "POST /events/{e}/rsvp":
        return rsvp(event, e)
    if route == "POST /events/{e}/solve":
        _check_idle(e)
        return start_plan(e, "full")
    if route == "POST /events/{e}/replan":
        _check_idle(e)
        return start_plan(e, "replan", str(body(event).get("reason") or "manual")[:200])
    raise HttpError(404, "not found")


# ---------- last step of the state machines ----------
def _error_text(error) -> str:
    """Step Functions gives {Error, Cause}; only the kind of error is fit for the coordinator."""
    kind = (error or {}).get("Error", "") if isinstance(error, dict) else ""
    return "planning took too long" if "Timeout" in kind else f"planning failed ({kind or 'unknown error'})"


def finalize_handler(event, context=None):
    e, version, mode = event["eventId"], int(event["planVersion"]), event.get("mode") or "full"
    if event.get("failed"):
        # The solver saves its own errors; this covers timeouts, crashes and the Scores step.
        plan = db.get_plan(e, version) or {}
        if plan.get("status") != "done" and not plan.get("error"):
            db.update_item(f"EVENT#{e}", f"PLAN#{version:04d}", version=version, mode=mode, status="failed",
                           error=_error_text(event.get("error")))
        print(json.dumps({"level": "error", "msg": "plan failed", "eventId": e, "planVersion": version}))
        return {"ok": True}
    result = clients.events().put_events(Entries=[{
        "Source": "kb.plan", "DetailType": "PlanReady", "EventBusName": os.environ.get("EVENT_BUS", "default"),
        "Detail": json.dumps({"eventId": e, "planVersion": version, "mode": mode}),
    }])
    if result.get("FailedEntryCount"):
        raise RuntimeError(f"PlanReady was not published: {result['Entries']}")
    print(json.dumps({"msg": "plan ready", "eventId": e, "planVersion": version, "mode": mode}))
    return {"ok": True}
