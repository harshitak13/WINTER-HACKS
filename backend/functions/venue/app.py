"""Venue + events API (Person A). One function, routed on event["routeKey"].

GET  /venue-templates            -> { templates: {id,name,type,tables}[] }
GET  /venue-templates/{id}       -> Venue
POST /events                     -> Event (201)
GET  /events                     -> { events: Event[] }
GET  /events/{e}                 -> Event
PUT  /events/{e}/venue           -> Event (also invalidates cached scores + rides)
"""
from __future__ import annotations

import copy
import json
import os
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from kb import db
from kb.http import HttpError, body, handler, ok, path, require_owner, user_sub
from kb.models import new_id

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
IST = ZoneInfo("Asia/Kolkata")

VENUE_TYPES = {"open_lawn", "tent", "banquet_hall", "farmhouse", "rooftop"}
FEATURE_TYPES = {"gate", "open_side", "stage", "mandap", "dj_speaker", "dance_floor", "buffet",
                 "heater", "angithi", "bonfire", "washroom", "ramp", "pillar", "entrance_kiosk"}
RECT_TYPES = {"stage", "mandap", "dance_floor", "buffet"}
HEATER_KINDS = {"electric", "gas", "coal"}
COUNTERS = {"main", "jain", "kids"}
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,20}$")


# ---------- templates ----------
@lru_cache(maxsize=None)
def _templates() -> dict[str, dict]:
    out = {}
    for f in sorted(TEMPLATES_DIR.glob("*.json")):
        out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    return out


def list_templates() -> dict:
    return {"templates": [
        {"id": tid, "name": v["name"], "type": v["type"], "tables": len(v["tables"])}
        for tid, v in _templates().items()
    ]}


def get_template(tid: str) -> dict:
    t = _templates().get(tid)
    if t is None:
        raise HttpError(404, f"unknown venue template {tid}")
    return copy.deepcopy(t)


# ---------- validation ----------
def _num(v, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise HttpError(400, f"{what} must be a number")
    return v


def _hhmm(v, what: str) -> str:
    if not isinstance(v, str) or not _HHMM.match(v):
        raise HttpError(400, f"{what} must be HH:MM")
    return v


def validate_venue(v) -> dict:
    """Check a Venue and fill harmless defaults. Raises HttpError(400) on bad input."""
    if not isinstance(v, dict):
        raise HttpError(400, "venue must be an object")
    if not isinstance(v.get("name"), str) or not v["name"].strip():
        raise HttpError(400, "venue.name is required")
    if v.get("type") not in VENUE_TYPES:
        raise HttpError(400, f"venue.type must be one of {sorted(VENUE_TYPES)}")
    size = v.get("size") or {}
    w, h = _num(size.get("w"), "size.w"), _num(size.get("h"), "size.h")
    if w <= 0 or h <= 0 or w > 500 or h > 500:
        raise HttpError(400, "venue size must be between 0 and 500 m")
    loc = v.get("location") or {}
    lat, lng = _num(loc.get("lat"), "location.lat"), _num(loc.get("lng"), "location.lng")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise HttpError(400, "location lat/lng out of range")
    loc.setdefault("city", "")
    _hhmm(v.get("eventStart"), "eventStart")
    _hhmm(v.get("pheraMuhurat"), "pheraMuhurat")

    tables, features = v.get("tables"), v.get("features")
    if not isinstance(tables, list) or not isinstance(features, list):
        raise HttpError(400, "tables and features must be lists")
    if len(tables) > 200 or len(features) > 300:
        raise HttpError(400, "too many tables or features")

    seen: set[str] = set()

    def _unique(item_id, what):
        if not isinstance(item_id, str) or not _ID.match(item_id):
            raise HttpError(400, f"{what} needs an id (letters, digits, - or _)")
        if item_id in seen:
            raise HttpError(400, f"duplicate id {item_id}")
        seen.add(item_id)

    for t in tables:
        if not isinstance(t, dict):
            raise HttpError(400, "each table must be an object")
        _unique(t.get("id"), "table")
        x, y = _num(t.get("x"), f"{t['id']}.x"), _num(t.get("y"), f"{t['id']}.y")
        if not (0 <= x <= w and 0 <= y <= h):
            raise HttpError(400, f"table {t['id']} is outside the venue")
        seats = t.get("seats")
        if isinstance(seats, bool) or not isinstance(seats, int) or not 1 <= seats <= 12:
            raise HttpError(400, f"table {t['id']} seats must be 1-12")
        wc = t.setdefault("wheelchairSlots", 0)
        if isinstance(wc, bool) or not isinstance(wc, int) or not 0 <= wc <= seats:
            raise HttpError(400, f"table {t['id']} wheelchairSlots must be 0..seats")
        for flag in ("locked", "buffer", "singles"):
            t[flag] = bool(t.get(flag, False))

    for f in features:
        if not isinstance(f, dict):
            raise HttpError(400, "each feature must be an object")
        _unique(f.get("id"), "feature")
        ftype = f.get("type")
        if ftype not in FEATURE_TYPES:
            raise HttpError(400, f"feature {f['id']} has unknown type {ftype}")
        if ftype == "open_side":
            for end in ("from", "to"):
                p = f.get(end)
                if not (isinstance(p, list) and len(p) == 2):
                    raise HttpError(400, f"open side {f['id']} needs {end}: [x, y]")
                _num(p[0], f"{f['id']}.{end}"), _num(p[1], f"{f['id']}.{end}")
        else:
            _num(f.get("x"), f"{f['id']}.x"), _num(f.get("y"), f"{f['id']}.y")
        if ftype in RECT_TYPES:
            if _num(f.get("w"), f"{f['id']}.w") <= 0 or _num(f.get("h"), f"{f['id']}.h") <= 0:
                raise HttpError(400, f"{f['id']} needs positive w and h")
        if ftype == "heater" and f.get("kind", "electric") not in HEATER_KINDS:
            raise HttpError(400, f"heater {f['id']} kind must be electric, gas or coal")
        if ftype == "buffet" and not set(f.get("counters") or ["main"]) <= COUNTERS:
            raise HttpError(400, f"buffet {f['id']} counters must be main/jain/kids")
    return v


# ---------- routes ----------
def create_event(event) -> dict:
    sub = user_sub(event)
    b = body(event)
    name = (b.get("name") or "").strip()
    if not name:
        raise HttpError(400, "name is required")
    date = b.get("date")
    if not isinstance(date, str) or not _DATE.match(date):
        raise HttpError(400, "date must be YYYY-MM-DD")
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError as exc:
        raise HttpError(400, "date is not a real date") from exc
    venue = get_template(b.get("templateId") or "")
    ev = {
        "id": new_id("e"),
        "name": name[:120],
        "date": date,
        "ownerSub": sub,
        "venue": venue,
        "dinnerStart": _hhmm(b.get("dinnerStart") or "20:30", "dinnerStart"),
        "dinnerEnd": _hhmm(b.get("dinnerEnd") or "22:00", "dinnerEnd"),
        "planVersion": 0,
        "pendingChanges": 0,
        "demoMode": os.environ.get("DEMO_MODE", "true").lower() == "true",
        "createdAt": datetime.now(IST).isoformat(timespec="seconds"),
    }
    db.put_event(ev)
    print(json.dumps({"msg": "event created", "eventId": ev["id"], "template": b.get("templateId")}))
    return ok(ev, 201)


def save_venue(event) -> dict:
    e = path(event, "e")
    require_owner(event, e)
    venue = validate_venue(body(event))
    updated = db.update_event(e, venue=venue)
    removed = db.delete_scores(e)
    db.delete_item(f"EVENT#{e}", "RIDES")
    print(json.dumps({"msg": "venue saved", "eventId": e, "tables": len(venue["tables"]),
                      "scoresInvalidated": removed}))
    return updated


@handler
def lambda_handler(event, context):
    route = event.get("routeKey", "")
    if route == "GET /venue-templates":
        return list_templates()
    if route == "GET /venue-templates/{id}":
        return get_template(path(event, "id"))
    if route == "POST /events":
        return create_event(event)
    if route == "GET /events":
        return {"events": db.list_events_for_owner(user_sub(event))}
    if route == "GET /events/{e}":
        return require_owner(event, path(event, "e"))
    if route == "PUT /events/{e}/venue":
        return save_venue(event)
    raise HttpError(404, f"no route {route}")
