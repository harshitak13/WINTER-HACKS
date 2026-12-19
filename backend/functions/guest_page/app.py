"""Guest page (Person D). Public: the token in the link is the credential.

GET   /g/{token}                              -> GuestView
PATCH /g/{token}  { leaving?, expectedArrival? } -> GuestView (counts as a pending change)

A guest only ever sees their own details, their table's landmark and the first names
of the people in their ride.
"""
from __future__ import annotations

import json
from datetime import datetime

from kb import db
from kb.geometry import landmark_text
from kb.http import HttpError, body, handler, path
from kb.models import hhmm_to_hour
from kb.notify import table_label
from kb.seating.live import IST, current_plan

GUEST_FIELDS = ("id", "name", "nameHi", "tableId", "leaving", "expectedArrival", "status", "lang")
LEAVING_WORDS = ("after_dinner", "after_pheras", "all_night")
EDITABLE = ("leaving", "expectedArrival")


# ---------- validation ----------
def _hhmm(value, field: str) -> str:
    """"9:5" is refused, "21:05" comes back as it is."""
    if not isinstance(value, str):
        raise HttpError(400, f"{field} must be a time like 21:30")
    try:
        hhmm_to_hour(value)
    except ValueError as exc:
        raise HttpError(400, f"{field} must be a time like 21:30") from exc
    h, m = value.strip().split(":")
    return f"{int(h):02d}:{int(m):02d}"


def clean_leaving(value) -> str:
    if value in LEAVING_WORDS:
        return value
    if isinstance(value, str) and ":" in value:
        hhmm = _hhmm(value, "leaving")
        if 18 <= hhmm_to_hour(hhmm) < 32:       # 6 PM .. 8 AM next morning
            return hhmm
    raise HttpError(400, "leaving must be after_dinner, after_pheras, all_night or a time like 23:30")


# ---------- the view ----------
def _prompt(kind: str, en: str, hi: str, te: str, **extra) -> dict:
    """One banner on the guest page, in the three languages the page offers."""
    return {"type": kind, "text": en, "textHi": hi, "textTe": te, **extra}


def _prompts(guest: dict, event: dict, hold: dict | None) -> list[dict]:
    pk, gid = f"EVENT#{event['id']}", guest["id"]
    out = []
    if hold and hold.get("state") == "asking":
        t = table_label(hold.get("tableId") or guest.get("tableId"))
        out.append(_prompt("hold", f"Your warm seat at Table {t} is ready 🔥 Are you coming?",
                           f"आपकी गरम सीट टेबल {t} पर तैयार है 🔥 क्या आप आ रहे हैं?",
                           f"టేబుల్ {t} వద్ద మీ వెచ్చని సీటు సిద్ధంగా ఉంది 🔥 మీరు వస్తున్నారా?"))
    now, offered = datetime.now(IST), set()
    for offer in db.query_prefix(pk, "OFFER#"):
        if gid not in (offer.get("offeredTo") or []) or offer.get("acceptedBy"):
            continue
        # A family that stays away frees several seats at one table: one banner is enough.
        if offer.get("tableId") in offered or offer.get("tableId") == guest.get("tableId"):
            continue
        try:
            if datetime.fromisoformat(offer["expiresAt"]) < now:
                continue
        except (KeyError, ValueError):
            continue
        offered.add(offer["tableId"])
        t = table_label(offer["tableId"])
        out.append(_prompt("offer", f"A warmer seat at Table {t} just became free. Would you like it?",
                           f"टेबल {t} पर एक गरम सीट खाली हुई है। क्या आपको चाहिए?",
                           f"టేబుల్ {t} వద్ద ఒక వెచ్చని సీటు ఖాళీ అయింది. మీకు కావాలా?",
                           offerId=offer["id"], tableId=offer["tableId"]))
    for swap in db.query_prefix(pk, "SWAP#"):
        if swap.get("b") == gid and swap.get("state") == "pending":
            t = table_label(swap["fromTable"])
            out.append(_prompt("swap",
                               f"An elder guest would be more comfortable in your seat. Would you move to Table {t}? 🙏",
                               f"एक बुज़ुर्ग मेहमान को आपकी सीट पर आराम मिलेगा। क्या आप टेबल {t} पर बैठ सकते हैं? 🙏",
                               f"మీ సీటులో ఒక పెద్దవారికి మరింత సౌకర్యంగా ఉంటుంది. మీరు టేబుల్ {t}కు మారగలరా? 🙏",
                               swapId=swap["id"]))
    plan = current_plan(event) or {}
    if guest.get("tableId") and gid in (plan.get("moved") or []) and (plan.get("assign") or {}).get(gid) == guest["tableId"]:
        t = table_label(guest["tableId"])
        why = ((plan.get("explanations") or {}).get(gid) or "").strip()
        out.append(_prompt("moved", f"Your seat is now at Table {t}{': ' + why if why else ''}",
                           f"आपकी सीट अब टेबल {t} पर है{': ' + why if why else ''}",
                           f"మీ సీటు ఇప్పుడు టేబుల్ {t} వద్ద ఉంది{': ' + why if why else ''}"))
    return out


def _ride(guest: dict, event_id: str) -> dict | None:
    """The guest's group from A's rides cache, with first names only."""
    cache = db.get_item(f"EVENT#{event_id}", "RIDES") or {}
    ride = next((r for r in cache.get("rides") or [] if guest["id"] in (r.get("guests") or [])), None)
    if ride is None:
        return None
    first = {}
    for gid in ride["guests"]:
        other = guest if gid == guest["id"] else db.get_guest(event_id, gid)
        if other:
            first[gid] = (other.get("name") or "").split(" ")[0]
    return {**ride, "companions": [first[g] for g in ride["guests"] if g in first and g != guest["id"]],
            "driverName": first.get(ride.get("driverId"))}


def build_view(guest: dict) -> dict:
    event = db.get_event(guest["eventId"])
    if event is None:
        raise HttpError(404, "this wedding no longer exists")
    venue = event["venue"]
    table = next((t for t in venue["tables"] if t["id"] == guest.get("tableId")), None)
    hold = db.get_item(f"EVENT#{event['id']}", f"HOLD#{guest['id']}")
    return {
        "guest": {k: guest.get(k) for k in GUEST_FIELDS},
        "event": {"id": event["id"], "name": event["name"], "date": event["date"], "venueName": venue["name"],
                  "dinnerStart": event["dinnerStart"]},
        "table": {"id": table["id"], "x": table["x"], "y": table["y"], "landmark": landmark_text(table, venue)}
                 if table else None,
        "venue": venue,
        "ride": _ride(guest, event["id"]),
        "prompts": _prompts(guest, event, hold),
        # Not in the contract's GuestView, but the page needs "seat kept until 8:45 PM". Never the task token.
        "hold": {k: hold.get(k) for k in ("state", "until", "etaMin", "fogExtended", "attempt")} if hold else None,
    }


def _guest(event) -> dict:
    guest = db.get_guest_by_token(path(event, "token"))
    if guest is None:
        raise HttpError(404, "We could not find this invitation link")
    return guest


def patch(event) -> dict:
    guest, data = _guest(event), body(event)
    unknown = sorted(set(data) - set(EDITABLE))
    if unknown:
        raise HttpError(400, f"only {' and '.join(EDITABLE)} can be changed here")
    wanted = {}
    if "leaving" in data:
        wanted["leaving"] = clean_leaving(data["leaving"])
    if "expectedArrival" in data:
        wanted["expectedArrival"] = _hhmm(data["expectedArrival"], "expectedArrival")
    changes = {k: v for k, v in wanted.items() if guest.get(k) != v}
    if changes:
        guest = db.update_guest(guest["eventId"], guest["id"], **changes)
        db.incr_event(guest["eventId"], "pendingChanges")
        print(json.dumps({"msg": "guest changed own plans", "eventId": guest["eventId"], "guestId": guest["id"],
                          "fields": sorted(changes)}))
    return build_view(guest)


@handler
def lambda_handler(event, context):
    route = event["routeKey"]
    if route == "GET /g/{token}":
        return build_view(_guest(event))
    if route == "PATCH /g/{token}":
        return patch(event)
    raise HttpError(404, "not found")
