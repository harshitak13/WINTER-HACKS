"""SeatHold workflow steps (Person D). One handler, dispatched on event["step"].

inspect       who is this, is the seat a VIP one, have they arrived
ask           "Are you coming?" - stores the task token; the workflow waits for the reply
compute_wait  how long to keep the seat: ETA + 10 min, + 20 min in fog
check_arrived did they make it
locked        VIP: the seat is kept, whatever happens
release       free the seat and offer it to the standby list (Person C)
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

from botocore.exceptions import ClientError

from hold_common import NOT_LATE, get_hold, hold_keys, set_hold
from kb import clients, db
from kb.notify import notify_guest
from kb.seating.live import IST, current_scores, is_demo, now_iso

ASK_TIMEOUT_S, ASK_TIMEOUT_DEMO_S = 600, 60
BUFFER_MIN, FOG_EXTRA_MIN, FOG_VIS_M = 10, 20, 200
DEMO_SPEEDUP, DEMO_MIN_WAIT_S = 10, 20
DEFAULT_ETA_MIN, MAX_ETA_MIN = 30, 240


def wait_seconds(eta_min: float, visibility_m: float | None, demo: bool) -> tuple[int, bool]:
    """(seconds to keep the seat, whether fog added time). Pure."""
    fog = visibility_m is not None and visibility_m < FOG_VIS_M
    wait = (eta_min + BUFFER_MIN + (FOG_EXTRA_MIN if fog else 0)) * 60
    if demo:
        wait = max(DEMO_MIN_WAIT_S, wait / DEMO_SPEEDUP)
    return int(round(wait)), fog


def _table(event: dict, table_id: str | None) -> dict | None:
    return next((t for t in event["venue"]["tables"] if t["id"] == table_id), None)


def _already_here(task_token: str) -> None:
    clients.sfn().send_task_success(taskToken=task_token,
                                    output=json.dumps({"arrived": True, "coming": True, "etaMin": 0}))


# ---------- steps ----------
def inspect(e: str, g: str, **_) -> dict:
    event, guest = db.get_event(e), db.get_guest(e, g)
    out = {"eventId": e, "guestId": g, "familyId": None, "tableId": None, "locked": False, "arrived": True,
           "askTimeout": ASK_TIMEOUT_S, "attempt": 1}
    if event is None or guest is None:
        db.delete_item(*hold_keys(e, g))
        return out
    table = _table(event, guest.get("tableId"))
    here = guest.get("status") == "arrived"
    out.update(
        familyId=guest.get("familyId"), tableId=guest.get("tableId"),
        locked=bool(guest.get("vipLock") or (table or {}).get("locked")),
        # Nothing to hold for someone who is here, has no seat, or was already released.
        arrived=here or table is None or guest.get("status") in NOT_LATE,
        askTimeout=ASK_TIMEOUT_DEMO_S if is_demo(event) else ASK_TIMEOUT_S,
    )
    if out["arrived"]:
        set_hold(e, g, state="arrived" if here else "released")
    return out


def ask(e: str, g: str, attempt: int = 1, taskToken: str = "", executionArn: str = "", **_) -> dict:
    guest = db.get_guest(e, g)
    if guest is None or guest.get("status") in NOT_LATE:
        # Checked in (or released with the family) between two steps: answer for them.
        _already_here(taskToken)
        return {"asked": False}
    fields = {"state": "asking", "attempt": int(attempt), "taskToken": taskToken, "executionArn": executionArn,
              "tableId": guest.get("tableId"), "guestId": g, "familyId": guest.get("familyId") or g,
              # The guest answers with the token from their link (contract Section 8).
              "GSI1PK": f"HOLDTOKEN#{guest['token']}", "GSI1SK": "HOLD"}
    if set_hold(e, g, **fields) is None:       # started by hand from the console: no item yet
        db.put_item(*hold_keys(e, g), {**fields, "updatedAt": now_iso()})
    if guest.get("status") != "held":
        db.update_guest(e, g, status="held")
    notify_guest(guest, "hold_ask", tableId=guest.get("tableId"), attempt=attempt)
    return {"asked": True}


def compute_wait(e: str, g: str, reply: dict | None = None, **_) -> dict:
    event = db.get_event(e) or {}
    try:
        eta = float((reply or {}).get("etaMin") or DEFAULT_ETA_MIN)
    except (TypeError, ValueError):
        eta = DEFAULT_ETA_MIN
    eta = min(max(eta, 0), MAX_ETA_MIN)
    try:
        visibility = current_scores(event)["weather"]["vis"]
    except Exception:  # noqa: BLE001 - no weather is no reason to drop a seat
        visibility = None
    seconds, fog = wait_seconds(eta, visibility, is_demo(event))
    until = (datetime.now(IST) + timedelta(seconds=seconds)).isoformat(timespec="seconds")
    set_hold(e, g, state="waiting_eta", etaMin=int(eta), until=until, fogExtended=fog, taskToken=None)
    print(json.dumps({"msg": "seat kept", "eventId": e, "guestId": g, "waitSeconds": seconds, "fogExtended": fog}))
    return {"waitSeconds": seconds, "until": until, "fogExtended": fog}


def check_arrived(e: str, g: str, **_) -> dict:
    guest = db.get_guest(e, g)
    arrived = guest is None or guest.get("status") == "arrived"
    if arrived:
        set_hold(e, g, state="arrived")
    return {"arrived": arrived}


def locked(e: str, g: str, **_) -> dict:
    set_hold(e, g, state="locked", taskToken=None)
    return {"locked": True}


def _unassign(event: dict, guest_id: str) -> None:
    """Take the guest out of the plan in force."""
    version = event.get("planVersion") or (db.get_plan(event["id"]) or {}).get("version")
    if not version:
        return
    try:
        clients.table().update_item(
            Key={"PK": f"EVENT#{event['id']}", "SK": f"PLAN#{int(version):04d}"},
            UpdateExpression="REMOVE #a.#g, #x.#g",
            ConditionExpression="attribute_exists(#a)",
            ExpressionAttributeNames={"#a": "assign", "#x": "explanations", "#g": guest_id})
    except ClientError as exc:
        print(json.dumps({"level": "warn", "msg": "plan not updated on release", "eventId": event["id"],
                          "guestId": guest_id, "error": str(exc)[:200]}))


def release(e: str, g: str, **_) -> dict:
    event, guest = db.get_event(e), db.get_guest(e, g)
    none = {"released": False, "tableId": None, "offerId": None}
    if event is None or guest is None:
        return none
    if guest.get("status") == "arrived":
        set_hold(e, g, state="arrived", taskToken=None)
        return none
    if guest.get("vipLock"):
        set_hold(e, g, state="locked", taskToken=None)
        return none
    table_id = guest.get("tableId") or (get_hold(e, g) or {}).get("tableId")
    db.update_guest(e, g, status="released", tableId=None)
    _unassign(event, g)
    set_hold(e, g, state="released", taskToken=None)
    offer = None
    if table_id:
        try:
            from kb.seating.standby import offer_released_seat     # Person C
            offer = offer_released_seat(e, table_id, 1)
        except Exception as exc:  # noqa: BLE001 - the seat is free either way; it stays a backup seat
            print(json.dumps({"level": "warn", "msg": "released seat not offered", "eventId": e, "tableId": table_id,
                              "error": str(exc)[:200]}))
    print(json.dumps({"msg": "seat released", "eventId": e, "guestId": g, "tableId": table_id,
                      "offerId": (offer or {}).get("id")}))
    return {"released": True, "tableId": table_id, "offerId": (offer or {}).get("id")}


STEPS = {"inspect": inspect, "ask": ask, "compute_wait": compute_wait, "check_arrived": check_arrived,
         "locked": locked, "release": release}


def lambda_handler(event, context=None):
    step = STEPS.get(event.get("step"))
    if step is None:
        raise ValueError(f"unknown step {event.get('step')!r}")
    args = {k: v for k, v in event.items() if k not in ("step", "eventId", "guestId")}
    return step(event["eventId"], event["guestId"], **args)
