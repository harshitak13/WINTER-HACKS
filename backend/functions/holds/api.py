"""Seat-hold API (Person D).

POST /hold/{token}/reply  { coming, etaMin? } -> { state }           public: the guest answers "Are you coming?"
GET  /events/{e}/holds                        -> { holds, offers }   coordinator
POST /events/{e}/holds:check-now              -> { started, late }   coordinator: start holds for late guests now
"""
from __future__ import annotations

import json
from datetime import datetime

from hold_common import hold_check_time, is_late_candidate, public_hold, start_hold
from kb import clients, db
from kb.http import HttpError, body, handler, path, require_owner
from kb.seating.live import IST, is_demo, now_iso

DEFAULT_ETA_MIN, MAX_ETA_MIN = 30, 240
MAX_STARTS = 100        # per press of the button
DEMO_MAX_LATE = 40      # in demo mode everybody who is not here counts as late


def _answer(hold: dict, output: dict) -> bool:
    """Give the waiting workflow its answer, once. False if somebody already answered or it gave up waiting."""
    claimed = db.update_item(
        hold["PK"], hold["SK"], condition="attribute_exists(#taskToken) AND #taskToken <> :null",
        taskToken=None, state="waiting_eta" if output["coming"] else "released", etaMin=output["etaMin"],
        updatedAt=now_iso())
    if claimed is None:
        return False
    try:
        clients.sfn().send_task_success(taskToken=hold["taskToken"], output=json.dumps(output))
        return True
    except Exception as exc:  # noqa: BLE001 - TaskTimedOut / TaskDoesNotExist: the workflow has moved on
        print(json.dumps({"level": "warn", "msg": "hold reply came too late", "guestId": hold.get("guestId"),
                          "error": str(exc)[:200]}))
        return False


def reply(event) -> dict:
    token, data = path(event, "token"), body(event)
    coming, eta = data.get("coming"), data.get("etaMin")
    if not isinstance(coming, bool):
        raise HttpError(400, "coming must be true or false")
    if eta is not None and (isinstance(eta, bool) or not isinstance(eta, (int, float)) or not 0 <= eta <= MAX_ETA_MIN):
        raise HttpError(400, f"etaMin must be a number of minutes, 0 to {MAX_ETA_MIN}")
    hold = next((i for i in db.query_gsi1(f"HOLDTOKEN#{token}") if i.get("GSI1SK") == "HOLD"), None)
    if hold is None:
        raise HttpError(404, "nobody is asking about this seat")
    if hold.get("state") != "asking" or not hold.get("taskToken"):
        raise HttpError(409, "this question has already been answered")
    output = {"coming": coming, "etaMin": int(eta) if eta else DEFAULT_ETA_MIN, "arrived": False}
    if not _answer(hold, output):
        raise HttpError(409, "this question has expired, we will ask again")
    # One answer speaks for the family: nobody has to tap four times.
    family = 0
    for other in db.query_prefix(hold["PK"], "HOLD#"):
        if (other["SK"] != hold["SK"] and other.get("familyId") == hold.get("familyId")
                and other.get("state") == "asking" and other.get("taskToken")):
            family += _answer(other, output)
    print(json.dumps({"msg": "hold reply", "eventId": hold["PK"].split("#", 1)[1], "guestId": hold.get("guestId"),
                      "coming": coming, "etaMin": output["etaMin"], "familyAnswered": family}))
    return {"state": "waiting_eta" if coming else "released"}


def list_holds(event) -> dict:
    e = path(event, "e")
    require_owner(event, e)
    pk = f"EVENT#{e}"
    holds = sorted((public_hold(h) for h in db.query_prefix(pk, "HOLD#")),
                   key=lambda h: h.get("updatedAt", ""), reverse=True)
    offers = sorted(({k: v for k, v in o.items() if k not in db.INTERNAL_KEYS} for o in db.query_prefix(pk, "OFFER#")),
                    key=lambda o: o.get("createdAt", ""), reverse=True)
    return {"holds": holds, "offers": offers}


def _is_late(guest: dict, ev: dict, now: datetime, demo: bool) -> bool:
    if guest.get("status") != "expected" or not is_late_candidate(guest):
        return False
    if demo:
        return True
    try:
        return hold_check_time(ev["date"], guest.get("expectedArrival") or "") <= now
    except ValueError:
        return False


def check_now(event) -> dict:
    e = path(event, "e")
    ev = require_owner(event, e)
    demo, now = is_demo(ev), datetime.now(IST)
    late = sorted((g for g in db.list_guests(e) if _is_late(g, ev, now, demo)),
                  key=lambda g: (g.get("expectedArrival") or "", g["id"]))
    if demo and len(late) > DEMO_MAX_LATE:
        raise HttpError(409, f"{len(late)} guests have not arrived yet. Press Simulate arrivals first, "
                             "so only a few guests are late.")
    started = sum(start_hold(e, g) for g in late[:MAX_STARTS])
    print(json.dumps({"msg": "late guests checked", "eventId": e, "late": len(late), "started": started}))
    return {"started": started, "late": len(late)}


ROUTES = {
    "POST /hold/{token}/reply": reply,
    "GET /events/{e}/holds": list_holds,
    "POST /events/{e}/holds:check-now": check_now,
}


@handler
def lambda_handler(event, context):
    route = ROUTES.get(event["routeKey"])
    if route is None:
        raise HttpError(404, "not found")
    return route(event)
