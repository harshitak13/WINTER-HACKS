"""Seat holds: helpers shared by the scheduler target, the workflow steps and the API (Person D).

One HOLD#{guestId} item per late guest:
  asking -> waiting_eta -> arrived | released        (or locked for VIPs: never released)
"""
from __future__ import annotations

import json
import os
import time
from datetime import date, datetime, timedelta

from kb import clients, db
from kb.seating.live import IST, now_iso

OPEN_STATES = ("asking", "waiting_eta")
STALE_AFTER = timedelta(hours=2)        # a question nobody is waiting on any more
NOT_LATE = ("arrived", "released", "no_show")
GRACE_MIN = 30
SECRET = ("taskToken",)


def hold_check_time(event_date: str, expected_arrival: str) -> datetime:
    """Expected arrival + 30 min on the wedding night, IST. "00:20" is after midnight: the next date."""
    h, m = (int(x) for x in expected_arrival.split(":"))
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"bad time {expected_arrival!r}")
    day = date.fromisoformat(event_date)
    if h < 12:
        day += timedelta(days=1)
    return datetime(day.year, day.month, day.day, h, m, tzinfo=IST) + timedelta(minutes=GRACE_MIN)


def hold_keys(event_id: str, guest_id: str) -> tuple[str, str]:
    return f"EVENT#{event_id}", f"HOLD#{guest_id}"


def get_hold(event_id: str, guest_id: str) -> dict | None:
    return db.get_item(*hold_keys(event_id, guest_id))


def public_hold(item: dict) -> dict:
    """What the coordinator sees: no DynamoDB keys and never the task token."""
    return {k: v for k, v in item.items() if k not in db.INTERNAL_KEYS and k not in SECRET}


def set_hold(event_id: str, guest_id: str, **fields) -> dict | None:
    return db.update_item(*hold_keys(event_id, guest_id), condition="attribute_exists(PK)",
                          updatedAt=now_iso(), **fields)


def _in_progress(hold: dict) -> bool:
    if hold.get("state") == "locked":
        return True
    if hold.get("state") not in OPEN_STATES:
        return False        # arrived / released: over. The guest may be seated again by a new plan.
    try:
        return datetime.now(IST) - datetime.fromisoformat(hold["updatedAt"]) < STALE_AFTER
    except (KeyError, ValueError):
        return False


def is_late_candidate(guest: dict) -> bool:
    return bool(guest.get("tableId")) and guest.get("rsvp") != "no" and guest.get("status") not in NOT_LATE


def start_hold(event_id: str, guest: dict) -> bool:
    """Start the SeatHold workflow for one guest, once. False if there is nothing to do."""
    if not is_late_candidate(guest):
        return False
    pk, sk = hold_keys(event_id, guest["id"])
    hold = {
        "guestId": guest["id"], "familyId": guest.get("familyId") or guest["id"], "tableId": guest["tableId"],
        "state": "asking", "attempt": 0, "executionArn": "", "updatedAt": now_iso(),
        # The guest answers with the token from their link (contract Section 8).
        "GSI1PK": f"HOLDTOKEN#{guest['token']}", "GSI1SK": "HOLD",
    }
    existing = db.get_item(pk, sk)
    if existing is None:
        if not db.put_item_if_absent(pk, sk, hold):
            return False            # another check started it a moment ago
    elif _in_progress(existing):
        return False
    else:
        db.put_item(pk, sk, hold)   # an old night's hold, or a guest who was seated again
    try:
        arn = clients.sfn().start_execution(
            stateMachineArn=os.environ["SEATHOLD_SM_ARN"],
            name=f"{event_id}-{guest['id']}-{int(time.time())}",
            input=json.dumps({"eventId": event_id, "guestId": guest["id"]}),
        )["executionArn"]
    except Exception:
        db.delete_item(pk, sk)
        raise
    set_hold(event_id, guest["id"], executionArn=arn)
    print(json.dumps({"msg": "seat hold started", "eventId": event_id, "guestId": guest["id"], "executionArn": arn}))
    return True
