"""Gate check-in (Person D).

POST /checkin  { token }                      -> { guest, seatChanged, table }   public (the usher scans the guest's QR)
GET  /events/{e}/checkins                     -> { arrived, expected, recent }   coordinator
POST /events/{e}/checkins:simulate  { exceptGuestIds? } -> { arrived, late }     coordinator, demo

A guest who arrives while we are asking "Are you coming?" ends that question. A guest whose
seat was already released gets a backup seat: a buffer table first, the warmest one,
next to family when possible.
"""
from __future__ import annotations

import json
import random
from collections import Counter
from datetime import datetime

from kb import clients, db
from kb.geometry import landmark_text
from kb.http import HttpError, body, handler, path, require_owner
from kb.notify import notify_guest
from kb.scoring import kids_unsafe_tables
from kb.seating.facts import AWAY, is_kid, uses_wheelchair
from kb.seating.live import IST, current_plan, current_scores, move_guests, now_iso

DEMO_LATE_FAMILY = ("g020", "g021", "g022", "g023")     # the Sharma family in the sample wedding
DEMO_LATE_EXTRA = 4
RECENT = 20


# ---------- backup seat ----------
def free_seats(event: dict, guests: list[dict], plan: dict | None, offers: list[dict] | None = None) -> dict[str, int]:
    """tableId -> empty chairs right now. A seat on offer to the standby list is not free."""
    used = Counter(g.get("tableId") for g in guests
                   if g.get("tableId") and g.get("rsvp") != "no" and g.get("status") not in AWAY)
    now = datetime.now(IST)
    for o in offers or []:
        try:
            if not o.get("acceptedBy") and datetime.fromisoformat(o["expiresAt"]) > now:
                used[o["tableId"]] += int(o.get("seats") or 1)
        except (KeyError, ValueError):
            continue
    extra = (plan or {}).get("extraChairs") or {}
    return {t["id"]: t["seats"] + extra.get(t["id"], 0) - used[t["id"]] for t in event["venue"]["tables"]}


def pick_backup_table(event: dict, guests: list[dict], guest: dict, scores: dict | None,
                      rules: list[dict] | None = None, plan: dict | None = None,
                      offers: list[dict] | None = None) -> str | None:
    """A buffer table with a free seat, else any table: with family first, then the warmest."""
    venue = event["venue"]
    free = free_seats(event, guests, plan, offers)
    seated = {g["id"]: g["tableId"] for g in guests if g.get("tableId") and g.get("status") not in AWAY}
    family_at = {seated[g["id"]] for g in guests
                 if g["id"] in seated and g["id"] != guest["id"] and g.get("familyId") == guest.get("familyId")}
    feud_tables = {seated[o] for r in rules or [] if r.get("kind") == "apart" and r.get("hard")
                   and guest["id"] in r.get("guests", []) for o in r["guests"] if o != guest["id"] and o in seated}
    unsafe = set(kids_unsafe_tables(venue)) if is_kid(guest) else set()
    wheels = Counter(seated[g["id"]] for g in guests if g["id"] in seated and uses_wheelchair(g))
    warmth = {t: s.get("warmth", 0) for t, s in ((scores or {}).get("tables") or {}).items()}

    def allowed(t: dict) -> bool:
        return (free[t["id"]] >= 1 and not t.get("locked") and t["id"] not in feud_tables and t["id"] not in unsafe
                and (not t.get("singles") or guest.get("singlesOptIn") is True))

    def roomy(t: dict) -> bool:
        return not uses_wheelchair(guest) or t.get("wheelchairSlots", 0) > wheels[t["id"]]

    ok = [t for t in venue["tables"] if allowed(t)]
    for pool in ([t for t in ok if t.get("buffer") and roomy(t)], [t for t in ok if roomy(t)],
                 [t for t in ok if t.get("buffer")], ok):
        if pool:
            best = max(pool, key=lambda t: (t["id"] in family_at, warmth.get(t["id"], 0), t["id"]))
            return best["id"]
    return None


# ---------- check-in ----------
def _settle_hold(event_id: str, guest_id: str) -> dict | None:
    """The guest is here: stop asking whether they are coming."""
    pk, sk = f"EVENT#{event_id}", f"HOLD#{guest_id}"
    hold = db.get_item(pk, sk)
    if hold is None or hold.get("state") not in ("asking", "waiting_eta"):
        return hold
    if hold.get("state") == "asking" and hold.get("taskToken"):
        try:
            clients.sfn().send_task_success(taskToken=hold["taskToken"],
                                            output=json.dumps({"arrived": True, "coming": True, "etaMin": 0}))
        except Exception as exc:  # noqa: BLE001 - the question may already have timed out
            print(json.dumps({"level": "warn", "msg": "hold not told about arrival", "eventId": event_id,
                              "guestId": guest_id, "error": str(exc)[:200]}))
    # waiting_eta: the workflow sees the arrival at its next check.
    return db.update_item(pk, sk, state="arrived", taskToken=None, updatedAt=now_iso())


def _table_info(event: dict, table_id: str | None) -> dict | None:
    table = next((t for t in event["venue"]["tables"] if t["id"] == table_id), None)
    return {"id": table["id"], "landmark": landmark_text(table, event["venue"])} if table else None


def check_in(guest: dict, event: dict | None = None) -> dict:
    """-> { guest, seatChanged: {tableId} | None, table: {id, landmark} | None }"""
    e, gid = guest["eventId"], guest["id"]
    event = event or db.get_event(e)
    if event is None:
        raise HttpError(404, "this wedding no longer exists")
    if guest.get("status") == "arrived":
        return {"guest": guest, "seatChanged": None, "table": _table_info(event, guest.get("tableId"))}

    guest = db.update_guest(e, gid, status="arrived")
    db.put_item(f"EVENT#{e}", f"CHECKIN#{gid}", {"guestId": gid, "name": guest["name"], "at": now_iso()})
    hold = _settle_hold(e, gid)

    seat_changed = None
    if not guest.get("tableId") and event.get("planVersion"):
        pk = f"EVENT#{e}"
        table_id = pick_backup_table(event, db.list_guests(e), guest, current_scores(event), db.get_rules(e),
                                     current_plan(event), db.query_prefix(pk, "OFFER#"))
        if table_id:
            try:
                move_guests(event, {gid: table_id}, "backup seat after arriving late")
            except Exception as exc:  # noqa: BLE001 - the guest still has the seat; only the plan copy is behind
                db.update_guest(e, gid, tableId=table_id)
                print(json.dumps({"level": "warn", "msg": "plan not updated with backup seat", "eventId": e,
                                  "guestId": gid, "error": str(exc)[:200]}))
            guest["tableId"] = table_id
            seat_changed = {"tableId": table_id}
            if hold and hold.get("state") == "released":
                db.update_item(pk, f"HOLD#{gid}", backupTableId=table_id, updatedAt=now_iso())
            notify_guest(guest, "backup_seat", tableId=table_id)
    print(json.dumps({"msg": "checked in", "eventId": e, "guestId": gid, "tableId": guest.get("tableId"),
                      "backupSeat": bool(seat_changed)}))
    return {"guest": guest, "seatChanged": seat_changed, "table": _table_info(event, guest.get("tableId"))}


def post_checkin(event) -> dict:
    token = body(event).get("token")
    if not isinstance(token, str) or not token.strip():
        raise HttpError(400, "token is required")
    guest = db.get_guest_by_token(token.strip())
    if guest is None:
        raise HttpError(404, "This QR code is not on the guest list")
    if guest.get("rsvp") == "no":
        db.update_guest(guest["eventId"], guest["id"], rsvp="yes")     # they came after all
        guest["rsvp"] = "yes"
    return check_in(guest)


# ---------- coordinator ----------
def list_checkins(event) -> dict:
    e = path(event, "e")
    require_owner(event, e)
    coming = [g for g in db.list_guests(e) if g.get("rsvp") != "no"]
    log = sorted(db.query_prefix(f"EVENT#{e}", "CHECKIN#"), key=lambda c: c.get("at", ""), reverse=True)
    return {
        "arrived": sum(g.get("status") == "arrived" for g in coming),
        "expected": len(coming),
        "recent": [{"guestId": c["guestId"], "name": c.get("name", c["guestId"]), "at": c["at"]} for c in log[:RECENT]],
    }


def default_late(guests: list[dict]) -> list[str]:
    """Who stays away in the demo: the Sharma family and a few other adults (never a VIP)."""
    waiting = {g["id"]: g for g in guests if g.get("status") == "expected" and g.get("rsvp") != "no"}
    late = [g for g in DEMO_LATE_FAMILY if g in waiting]
    others = [g for g in waiting.values() if g["id"] not in late and not g.get("vipLock") and g.get("tableId")
              and (g.get("age") or 0) >= 18]
    return late + [g["id"] for g in random.sample(others, min(DEMO_LATE_EXTRA, len(others)))]


def simulate(event) -> dict:
    e = path(event, "e")
    ev = require_owner(event, e)
    guests = db.list_guests(e)
    wanted = body(event).get("exceptGuestIds")
    if wanted is not None and (not isinstance(wanted, list) or not all(isinstance(g, str) for g in wanted)):
        raise HttpError(400, "exceptGuestIds must be a list of guest ids")
    late = set(default_late(guests) if wanted is None else wanted)
    at = now_iso()
    arriving = [g for g in guests if g["id"] not in late and g.get("rsvp") != "no" and g.get("status") == "expected"]
    # Guests in the middle of a seat hold go through the real check-in, so their question is closed properly.
    for g in guests:
        if g["id"] not in late and g.get("status") in ("held", "released") and g.get("rsvp") != "no":
            check_in(g, ev)
    db.put_guests([{**g, "status": "arrived"} for g in arriving])
    with clients.table().batch_writer(overwrite_by_pkeys=["PK", "SK"]) as bw:
        for g in arriving:
            bw.put_item(Item={"PK": f"EVENT#{e}", "SK": f"CHECKIN#{g['id']}", "guestId": g["id"],
                              "name": g["name"], "at": at})
    print(json.dumps({"msg": "arrivals simulated", "eventId": e, "arrived": len(arriving), "late": sorted(late)}))
    return {"arrived": len(arriving), "late": sorted(late)}


ROUTES = {
    "POST /checkin": post_checkin,
    "GET /events/{e}/checkins": list_checkins,
    "POST /events/{e}/checkins:simulate": simulate,
}


@handler
def lambda_handler(event, context):
    route = ROUTES.get(event["routeKey"])
    if route is None:
        raise HttpError(404, "not found")
    return route(event)
