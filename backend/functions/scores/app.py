"""Scores (Person A).

lambda_handler   GET /events/{e}/scores?hour=22  -> Scores (cached, else computed + cached)
compute_handler  Step Functions "Scores" step: {eventId, hours:[18..26]} -> {ok, warnings}

All hours are computed together (one Open-Meteo call) and cached as SCORE#H{hour}
for 3 hours. PUT /events/{e}/venue deletes the cache.
"""
from __future__ import annotations

import json
import time

from kb import db, scoring, weather
from kb.http import HttpError, handler, path, query, require_owner

CACHE_SECONDS = 3 * 3600
ALL_HOURS = list(range(18, 27))


def _cached(e: str, hour: int) -> dict | None:
    item = db.get_item(f"EVENT#{e}", f"SCORE#H{hour}")
    if not item or item.get("ttl", 0) < time.time():
        return None
    return {k: v for k, v in item.items() if k not in db.INTERNAL_KEYS}


def compute_and_cache(event: dict, hours: list[int]) -> dict[int, dict]:
    venue = event["venue"]
    loc = venue["location"]
    wx = weather.hourly(loc["lat"], loc["lng"], event["date"])
    out = {}
    for h in hours:
        scores = scoring.compute(venue, wx, h)
        db.put_item(f"EVENT#{event['id']}", f"SCORE#H{h}", scores, ttl_seconds=CACHE_SECONDS)
        out[h] = scores
    print(json.dumps({"msg": "scores computed", "eventId": event["id"], "hours": hours,
                      "fallbackWeather": weather.is_fallback(wx)}))
    return out


def _parse_hour(raw) -> int:
    if raw in (None, ""):
        return 22
    try:
        h = int(raw)
    except (TypeError, ValueError) as exc:
        raise HttpError(400, "hour must be an integer 18..26") from exc
    if h not in ALL_HOURS:
        raise HttpError(400, "hour must be an integer 18..26")
    return h


@handler
def lambda_handler(event, context):
    e = path(event, "e")
    ev = require_owner(event, e)
    hour = _parse_hour(query(event, "hour"))
    cached = _cached(e, hour)
    if cached:
        return cached
    return compute_and_cache(ev, ALL_HOURS)[hour]


def compute_handler(event, context=None):
    """Step Functions task. Raises on a missing event so the state machine can catch it."""
    e = event["eventId"]
    hours = [int(h) for h in (event.get("hours") or ALL_HOURS)]
    ev = db.get_event(e)
    if ev is None:
        raise ValueError(f"event {e} not found")
    results = compute_and_cache(ev, hours)
    seen, warns = set(), []
    for h in hours:
        for w in results[h]["warnings"]:
            key = (w["code"], w.get("featureId"), w.get("tableId"))
            if key not in seen:
                seen.add(key)
                warns.append(w)
    return {"ok": True, "warnings": warns}
