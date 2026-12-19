"""Table QR feedback (Person D). Public: anyone at the table can tap.

POST /events/{e}/tables/{t}/feedback  { type, token?, device? } -> { ok: true }  or 429

type: cold | loud | access. `token` is the guest's link token when they came from their own page.
`device` is a random id the page keeps on the phone: three guests behind the venue's one Wi-Fi
address are three reports, while one phone tapping again is still one.
"""
from __future__ import annotations

import json
import re

from kb import db
from kb.feedback import TYPES, record_feedback
from kb.http import HttpError, body, client_ip, handler, path

_DEVICE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


@handler
def lambda_handler(event, context):
    e, t, data = path(event, "e"), path(event, "t"), body(event)
    kind = data.get("type")
    if kind not in TYPES:
        raise HttpError(400, f"type must be one of {', '.join(TYPES)}")
    ev = db.get_event(e)
    if ev is None or not any(tb["id"] == t for tb in ev["venue"]["tables"]):
        raise HttpError(404, "table not found")
    token = data.get("token")
    if token is not None and (not isinstance(token, str) or not 8 <= len(token) <= 64):
        raise HttpError(400, "token must be the guest's link token")
    device = data.get("device")
    who = f"dev-{device}" if isinstance(device, str) and _DEVICE.match(device) else client_ip(event)
    if not record_feedback(e, t, kind, token or None, who):
        raise HttpError(429, "Thanks! We already got your report")
    print(json.dumps({"msg": "feedback", "eventId": e, "tableId": t, "type": kind}))
    return {"ok": True}
