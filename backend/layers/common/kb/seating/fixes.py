"""The smallest fix for a table that is cold, loud, or needs a chair / wheelchair space (Person C).

suggest_fixes()  called by D's AlertsFunction when a table reports a problem
apply_fix()      called by the alerts API when the coordinator presses Apply
"""
from __future__ import annotations

import json
from collections import Counter

from kb import db
from kb.geometry import dist, feature_distance
from kb.http import HttpError
from kb.models import new_id
from kb.scoring import kids_unsafe_tables, warmth_at
from kb.seating.facts import SeatRules, cold_prio, is_kid, quiet_need, seats_now, uses_wheelchair
from kb.seating.live import change_state, check_idle, move_guests, notify, now_iso, start_plan

ENOUGH_REPORTS = 3
HEATER_RANGE_M = 12.0
MIN_GAIN_C, MAX_LOSS_C = 1.5, 1.0
WARMER_C, QUIETER_DB = 2.0, 8.0
CLEAR_OF_TABLE_M = 1.2


def _name(g: dict) -> str:
    return g.get("name") or g["id"]


def _name_hi(g: dict) -> str:
    return g.get("nameHi") or _name(g)


def _fix(fid: str, kind: str, effort: int, text: str, text_hi: str, consent: bool = False, **params) -> dict:
    # The id is built from what the fix does, so it stays valid when the alert is refreshed.
    return {"id": fid, "kind": kind, "text": text, "textHi": text_hi, "params": params, "effort": effort,
            "needsConsent": consent}


# ---------- suggestions ----------
def suggest_fixes(event: dict, guests: list[dict], plan: dict, scores: dict, table_id: str, counts: dict,
                  reporter_token: str | None = None, *, rules: list[dict] | None = None) -> list[dict]:
    """Fix[], easiest first. `scores` are the current hour's. `rules` are loaded when not given."""
    table = next((t for t in event["venue"]["tables"] if t["id"] == table_id), None)
    if table is None:
        return []
    ctx = _Context(event, guests, plan, scores, table, db.get_rules(event["id"]) if rules is None else rules)
    fixes: list[dict | None] = []
    if counts.get("cold", 0) >= ENOUGH_REPORTS:
        n = max(1, min(len(ctx.here) or 1, counts["cold"] + 2))
        fixes.append(_fix(f"shawls-{table_id}", "shawls", 1, f"Send {n} shawl{'s' if n > 1 else ''} to {table_id}",
                          f"{table_id} पर {n} शॉल भेजें", count=n))
        fixes.append(_heater_move(ctx))
        fixes.append(_swap(ctx, "warmth", WARMER_C, cold_prio, 3))
    if counts.get("loud", 0) >= ENOUGH_REPORTS:
        swap = _swap(ctx, "noise", -QUIETER_DB, quiet_need, 2)
        fixes.append(swap or _quieter_table(ctx))
    if counts.get("access", 0) >= 1:
        fixes += _access(ctx, reporter_token)
    unique = {f["id"]: f for f in fixes if f}
    return sorted(unique.values(), key=lambda f: f["effort"])


class _Context:
    def __init__(self, event, guests, plan, scores, table, rules):
        self.event, self.venue, self.table = event, event["venue"], table
        self.weather, self.scores = scores.get("weather"), scores["tables"]
        self.seats = seats_now(guests, plan)
        self.guests = {g["id"]: g for g in guests}
        self.here = [g for g in guests if self.seats.get(g["id"]) == table["id"]]
        self.tables = {t["id"]: t for t in self.venue["tables"]}
        self.rules = SeatRules(event, guests, rules)


def _heater_move(ctx: _Context) -> dict | None:
    """The best small move of one portable heater, weighted by how much each table needs warmth."""
    if not ctx.weather:
        return None
    venue, table = ctx.venue, ctx.table
    need = Counter()
    for g, t in ctx.seats.items():
        if t in ctx.tables:
            need[t] += cold_prio(ctx.guests[g])
    people = [ctx.tables[t] for t in need if t != table["id"]] + [table]
    kids_at = {t for g, t in ctx.seats.items() if is_kid(ctx.guests[g])}
    before = {t["id"]: warmth_at(t["x"], t["y"], venue, ctx.weather) for t in people}
    best = None
    for h in venue.get("features", []):
        if h["type"] != "heater" or not h.get("portable") or dist(h["x"], h["y"], table["x"], table["y"]) > HEATER_RANGE_M:
            continue
        for dx, dy in ((dx, dy) for dx in range(-2, 3) for dy in range(-2, 3) if dx or dy):
            spot = {**h, "x": h["x"] + dx, "y": h["y"] + dy}
            if not _free_spot(venue, h, spot["x"], spot["y"]):
                continue
            moved = {**venue, "features": [spot if f is h else f for f in venue["features"]]}
            change = {t["id"]: warmth_at(t["x"], t["y"], moved, ctx.weather) - before[t["id"]] for t in people}
            gain = change[table["id"]]
            if gain < MIN_GAIN_C or min(change.values()) < -MAX_LOSS_C:
                continue
            if h.get("kind") in ("gas", "coal") and kids_at & (set(kids_unsafe_tables(moved)) - set(kids_unsafe_tables(venue))):
                continue
            total = sum(need[t] * c for t, c in change.items())
            if best is None or total > best[0]:
                best = (total, h, dx, dy, gain)
    if best is None:
        return None
    _, h, dx, dy, gain = best
    way = " and ".join(f"{abs(n)} m {word}" for n, word in
                       ((dx, "right" if dx > 0 else "left"), (dy, "down" if dy > 0 else "up")) if n)
    way_hi = " और ".join(f"{abs(n)} मीटर {word}" for n, word in
                        ((dx, "दाएं" if dx > 0 else "बाएं"), (dy, "नीचे" if dy > 0 else "ऊपर")) if n)
    tid = table["id"]
    return _fix(f"heater_move-{h['id']}-{dx}-{dy}", "heater_move", 2,
                f"Move Heater {h['id']} {way} on the plan: {tid} +{gain:.1f}°C",
                f"हीटर {h['id']} को नक्शे में {way_hi} खिसकाएं: {tid} +{gain:.1f}°C",
                featureId=h["id"], dx=dx, dy=dy, gainC=round(gain, 1))


def _free_spot(venue: dict, heater: dict, x: float, y: float) -> bool:
    size = venue["size"]
    return (0 <= x <= size["w"] and 0 <= y <= size["h"]
            and all(dist(x, y, t["x"], t["y"]) >= CLEAR_OF_TABLE_M for t in venue["tables"])
            and all(feature_distance(x, y, f) >= 0.5 for f in venue["features"]
                    if f is not heater and f["type"] != "open_side"))


def _swap(ctx: _Context, metric: str, better_by: float, need, effort: int) -> dict | None:
    """The neediest adult here trades places with someone at a better table who won't mind.

    better_by > 0: the other table must score that much higher; < 0: that much lower.
    """
    tid = ctx.table["id"]
    here = ctx.scores.get(tid, {}).get(metric)
    if here is None or ctx.table.get("locked"):
        return None
    sign = 1 if better_by > 0 else -1
    better = {t for t, s in ctx.scores.items()
              if sign * (s[metric] - here) >= abs(better_by) and t in ctx.tables and not ctx.tables[t].get("locked")}
    # Children stay with their parents; nobody is asked to give up a reserved seat.
    movers = sorted((g for g in ctx.here if (g.get("age") or 35) >= 18 and need(g) > (0.5 if metric == "warmth" else 0)),
                    key=lambda g: (-need(g), -(g.get("age") or 0), g["id"]))
    others = [g for gid, t in ctx.seats.items() if t in better for g in (ctx.guests[gid],)
              if (g.get("age") or 35) >= 18 and cold_prio(g) <= 0.5 and not g.get("needs") and not quiet_need(g)
              and not g.get("vipLock") and g.get("status") in ("arrived", "expected")]
    others.sort(key=lambda g: (g.get("status") != "arrived", -sign * ctx.scores[ctx.seats[g["id"]]][metric], g["id"]))
    for a in movers:
        for b in others:
            to = ctx.seats[b["id"]]
            if ctx.rules.allows(ctx.seats, {a["id"]: to, b["id"]: tid}):
                place, place_hi = ("warmer", "ज़्यादा गर्म") if metric == "warmth" else ("quieter", "ज़्यादा शांत")
                return _fix(f"swap-{a['id']}-{b['id']}", "swap", effort,
                            f"Swap {_name(a)} with {_name(b)} at {place} {to} (asks {_name(b)} first)",
                            f"{_name_hi(a)} को {place_hi} {to} पर {_name_hi(b)} से बदलें (पहले {_name_hi(b)} से पूछेंगे)",
                            consent=True, a=a["id"], b=b["id"], fromTable=tid, toTable=to)
    return None


def _quieter_table(ctx: _Context) -> dict | None:
    tid = ctx.table["id"]
    movers = sorted((g for g in ctx.here if quiet_need(g) and (g.get("age") or 35) >= 18),
                    key=lambda g: (-(g.get("age") or 0), g["id"]))
    noise = {t: s["noise"] for t, s in ctx.scores.items() if t in ctx.tables}
    quiet = {t for t, n in noise.items() if n <= noise.get(tid, 0) - QUIETER_DB and not ctx.tables[t].get("buffer")}
    if not movers or not quiet:
        return None
    g = movers[0]
    return _fix(f"replan_guest-{g['id']}", "replan_guest", 3,
                f"Move {_name(g)} and family to a quieter table (re-plan, fewest moves)",
                f"{_name_hi(g)} और परिवार को शांत टेबल पर ले जाएं", guestId=g["id"],
                avoidTables=sorted(set(ctx.tables) - quiet))


def _access(ctx: _Context, token: str | None) -> list[dict]:
    tid = ctx.table["id"]
    used = Counter(t for g, t in ctx.seats.items() if uses_wheelchair(ctx.guests[g]))
    free = {t["id"] for t in ctx.venue["tables"]
            if not t.get("buffer") and t.get("wheelchairSlots", 0) > used[t["id"]]}
    fixes = [_fix(f"chair-{tid}", "chair", 1, f"Bring 1 chair to {tid}", f"{tid} पर 1 कुर्सी लाएं", count=1)]
    if tid in free:
        fixes.append(_fix(f"wheelchair_space-{tid}", "wheelchair_space", 1,
                          f"Clear wheelchair space at {tid} (move 1 chair aside)",
                          f"{tid} पर व्हीलचेयर की जगह बनाएं (1 कुर्सी हटाएं)"))
        return fixes
    reporter = next((g for g in ctx.here if token and g.get("token") == token), None)
    if reporter and not uses_wheelchair(reporter) and free:
        fixes.append(_fix(f"replan_guest-{reporter['id']}", "replan_guest", 3,
                          f"Move {_name(reporter)} and family to a wheelchair-accessible table (re-plan, fewest moves)",
                          f"{_name_hi(reporter)} और परिवार को व्हीलचेयर वाली टेबल पर ले जाएं",
                          guestId=reporter["id"], wheelchair=True, avoidTables=[tid]))
    return fixes


# ---------- applying ----------
def _close_alert(event_id: str, table_id: str) -> None:
    """Open -> resolved, once. A second click on Apply gets a 409 instead of a second heater move."""
    pk, sk = f"EVENT#{event_id}", f"ALERT#{table_id}"
    if not change_state(pk, sk, "status", "open", "resolved", updatedAt=now_iso()) and db.get_item(pk, sk):
        raise HttpError(409, "this alert has already been handled")


def apply_fix(event_id: str, table_id: str, fix: dict) -> dict:
    """Do it -> {ok, swap?, executionArn?}. A swap stays open until the other guest says yes."""
    kind, p = fix["kind"], fix.get("params") or {}
    event = db.get_event(event_id)
    if event is None:
        raise HttpError(404, "event not found")
    result: dict = {"ok": True}
    if kind in ("shawls", "chair", "wheelchair_space"):
        _close_alert(event_id, table_id)
    elif kind == "heater_move":
        venue = event["venue"]
        heater = next((f for f in venue["features"] if f["id"] == p["featureId"]), None)
        if heater is None:
            raise HttpError(409, "that heater is no longer on the plan")
        _close_alert(event_id, table_id)
        heater["x"] = min(max(heater["x"] + p["dx"], 0), venue["size"]["w"])
        heater["y"] = min(max(heater["y"] + p["dy"], 0), venue["size"]["h"])
        db.update_event(event_id, venue=venue)
        db.delete_scores(event_id)      # recomputed on the next read
    elif kind == "swap":
        result["swap"] = _ask_swap(event_id, p)
    elif kind == "replan_guest":
        guest = db.get_guest(event_id, p["guestId"])
        if guest is None:
            raise HttpError(409, "that guest is no longer on the list")
        check_idle(event_id)
        _close_alert(event_id, table_id)
        if p.get("wheelchair") and not uses_wheelchair(guest):
            db.update_guest(event_id, guest["id"], needs=[*(guest.get("needs") or []), "wheelchair"])
        started = start_plan(event_id, "replan", "wheelchair request" if p.get("wheelchair") else "quieter table",
                             move_guest={"guestId": guest["id"], "avoidTables": p.get("avoidTables") or []})
        result["executionArn"] = started["executionArn"]
    else:
        raise HttpError(400, f"unknown fix {kind}")
    print(json.dumps({"msg": "fix applied", "eventId": event_id, "tableId": table_id, "kind": kind}))
    return result


def _clean_swap(item: dict) -> dict:
    return {k: v for k, v in item.items() if k not in db.INTERNAL_KEYS}


def _ask_swap(event_id: str, p: dict) -> dict:
    pk, people = f"EVENT#{event_id}", {p["a"], p["b"]}
    for old in db.query_prefix(pk, "SWAP#"):
        if old["state"] == "pending" and people & {old["a"], old["b"]}:
            if people == {old["a"], old["b"]}:
                return _clean_swap(old)         # pressed twice: still waiting for the same answer
            raise HttpError(409, "one of these guests is already being asked about another swap")
    a, b = db.get_guest(event_id, p["a"]), db.get_guest(event_id, p["b"])
    if not a or not b or a.get("tableId") != p["fromTable"] or b.get("tableId") != p["toTable"]:
        raise HttpError(409, "these guests have changed seats, wait for a new suggestion")
    swap = {"id": new_id("s"), "a": p["a"], "b": p["b"], "fromTable": p["fromTable"], "toTable": p["toTable"],
            "state": "pending", "createdAt": now_iso()}
    db.put_item(pk, f"SWAP#{swap['id']}", swap, gsi1=(f"SWAP#{swap['id']}", "SWAP"))
    notify(b, "swap", tableId=p["fromTable"], swapId=swap["id"])
    return swap


def reply_swap(swap_id: str, token: str, yes: bool) -> str:
    """Guest b answers -> the new state. Raises HttpError for anyone else."""
    item = next((i for i in db.query_gsi1(f"SWAP#{swap_id}") if i["SK"].startswith("SWAP#")), None)
    if item is None:
        raise HttpError(404, "swap not found")
    event_id = item["PK"].split("#", 1)[1]
    b = db.get_guest(event_id, item["b"])
    if b is None or not token or b.get("token") != token:
        raise HttpError(403, "only the guest who was asked can answer")
    if item["state"] != "pending":
        return item["state"]
    a, event = db.get_guest(event_id, item["a"]), db.get_event(event_id)
    if yes and (a is None or a.get("tableId") != item["fromTable"] or b.get("tableId") != item["toTable"]):
        change_state(item["PK"], item["SK"], "state", "pending", "declined")
        raise HttpError(409, "the seats have changed in the meantime, no swap needed")
    state = "accepted" if yes else "declined"
    if not change_state(item["PK"], item["SK"], "state", "pending", state):
        return db.get_item(item["PK"], item["SK"])["state"]
    if yes:
        move_guests(event, {a["id"]: item["toTable"], b["id"]: item["fromTable"]}, "swapped seats during the evening")
        change_state(item["PK"], f"ALERT#{item['fromTable']}", "status", "open", "resolved", updatedAt=now_iso())
        notify(a, "moved", tableId=item["toTable"], reason="a guest offered you a more comfortable seat")
    return state
