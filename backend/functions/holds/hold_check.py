"""EventBridge Scheduler target (Person D): {eventId, guestId}, 30 min after the guest's expected arrival.

Starts the SeatHold workflow when the guest still has a seat and has not arrived.
"""
from __future__ import annotations

import json

from hold_common import start_hold
from kb import db


def lambda_handler(event, context=None):
    e, g = event["eventId"], event["guestId"]
    guest = db.get_guest(e, g)
    started = bool(guest) and start_hold(e, guest)
    print(json.dumps({"msg": "hold check", "eventId": e, "guestId": g, "started": started,
                      "status": (guest or {}).get("status")}))
    return {"started": started}
