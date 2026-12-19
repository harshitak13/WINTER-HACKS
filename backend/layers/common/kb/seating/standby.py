"""A released seat goes to whoever it helps most; the first to accept gets it (Person C)."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta

from kb import db
from kb.models import new_id
from kb.seating.facts import AWAY, SeatRules, cold_prio, seats_now
from kb.seating.live import IST, current_plan, current_scores, is_demo, move_guests, notify, now_iso

WARMER_C = 2.0
MAX_OFFERED = 3


def standby_candidates(event: dict, guests: list[dict], plan: dict, scores: dict, table_id: str, seats: int,
                       *, rules: list[dict] | None = None) -> list[str]:
    """Up to 3 guest ids, best first: people at the venue who feel the cold, or have no seat at all."""
    warmth = {t: s["warmth"] for t, s in scores["tables"].items()}
    if seats < 1 or table_id not in warmth:
        return []
    now = seats_now(guests, plan)
    check = SeatRules(event, guests, db.get_rules(event["id"]) if rules is None else rules)
    coldest = min(warmth.values())
    ranked = []
    for g in guests:
        if g.get("status") != "arrived" or g.get("rsvp") == "no":
            continue
        mine = now.get(g["id"])
        # Without a seat, any table is better than the coldest one.
        gain = warmth[table_id] - warmth.get(mine, coldest)
        if mine and (mine == table_id or gain < WARMER_C or cold_prio(g) < 2):
            continue
        if (g.get("age") or 35) < 18 or not check.allows(now, {g["id"]: table_id}):
            continue        # children are not moved on their own
        ranked.append((-cold_prio(g) * gain, g["id"]))
    return [gid for _, gid in sorted(ranked)[:MAX_OFFERED]]


def offer_released_seat(event_id: str, table_id: str, seats: int) -> dict | None:
    """Creates an Offer and tells the candidates. None when nobody would benefit."""
    event = db.get_event(event_id)
    if event is None:
        return None
    guests = db.list_guests(event_id)
    ids = standby_candidates(event, guests, current_plan(event) or {}, current_scores(event), table_id, seats)
    if not ids:
        return None
    offer = {
        "id": new_id("o"), "tableId": table_id, "seats": seats, "offeredTo": ids, "acceptedBy": None,
        "createdAt": now_iso(),
        "expiresAt": (datetime.now(IST) + timedelta(minutes=2 if is_demo(event) else 10)).isoformat(timespec="seconds"),
    }
    db.put_item(f"EVENT#{event_id}", f"OFFER#{offer['id']}", offer, gsi1=(f"OFFER#{offer['id']}", "OFFER"))
    by_id = {g["id"]: g for g in guests}
    for gid in ids:
        notify(by_id[gid], "offer", tableId=table_id, offerId=offer["id"])
    print(json.dumps({"msg": "seat offered", "eventId": event_id, "tableId": table_id, "offeredTo": ids}))
    return offer


def accept_offer(offer_id: str, token: str) -> tuple[bool, str | None]:
    """(True, tableId) for the first candidate who accepts, (False, None) for everyone else."""
    offer = next((i for i in db.query_gsi1(f"OFFER#{offer_id}") if i["SK"].startswith("OFFER#")), None)
    guest = db.get_guest_by_token(token) if offer and token else None
    if guest is None or offer["PK"] != f"EVENT#{guest['eventId']}" or guest["id"] not in offer["offeredTo"]:
        return False, None
    table_id = offer["tableId"]
    if offer.get("acceptedBy"):
        return (True, table_id) if offer["acceptedBy"] == guest["id"] else (False, None)
    if datetime.fromisoformat(offer["expiresAt"]) < datetime.now(IST):
        return False, None
    event = db.get_event(guest["eventId"])
    if not _has_room(event, table_id):
        return False, None
    won = db.update_item(offer["PK"], offer["SK"], acceptedBy=guest["id"],
                         condition="attribute_not_exists(#acceptedBy) OR #acceptedBy = :null")
    if won is None:
        return False, None
    move_guests(event, {guest["id"]: table_id}, "took a free seat at a better table")
    print(json.dumps({"msg": "offer accepted", "eventId": event["id"], "tableId": table_id, "guestId": guest["id"]}))
    return True, table_id


def _has_room(event: dict, table_id: str) -> bool:
    """A re-plan may have filled the seat since it was offered."""
    table = next((t for t in event["venue"]["tables"] if t["id"] == table_id), None)
    if table is None:
        return False
    chairs = table["seats"] + ((current_plan(event) or {}).get("extraChairs") or {}).get(table_id, 0)
    sitting = Counter(g.get("tableId") for g in db.list_guests(event["id"]) if g.get("status") not in AWAY)
    return sitting[table_id] < chairs
