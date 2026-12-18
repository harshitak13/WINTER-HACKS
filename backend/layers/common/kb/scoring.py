"""Per-table warmth, noise and smoke from the venue + weather. Pure functions, no AWS.

`weather` may be either ONE WeatherHour ({t, wind, windFrom, vis, humidity}) or the
hourly dict from kb.weather.hourly() ({18: WeatherHour, …}; string keys are fine too).
Functions that take `hour` use that hour from the dict; functions without an
`hour` argument accept an optional `hour=` keyword (default 22 = 10 PM).

Bearings follow kb.geometry: 0° = north = up on the plan (−y), clockwise.
"""
from __future__ import annotations

import math

from kb.geometry import angle_diff, bearing, dist, point_segment_distance

EXPOSURE = {"open_lawn": 1.0, "rooftop": 1.2, "farmhouse": 0.9, "tent": 0.5, "banquet_hall": 0.15}
INDOOR = {"tent", "banquet_hall"}
INDOOR_BONUS_C = 4.0
WIND_CHILL_K = 0.12
DRAUGHT_RANGE_M = 8.0

# (B °C, r metres) for warmth = B·exp(−d/r)
HEAT = {"electric": (6.0, 4.0), "gas": (7.0, 4.0), "coal": (5.0, 3.0), "angithi": (5.0, 3.0), "bonfire": (8.0, 5.0)}

DJ_DB_DEFAULT = 105.0
DANCE_FLOOR_DB = 95.0
QUIET_DB = 45.0  # used only if the venue has no sound sources at all

SMOKE_RANGE_M = 15.0
SMOKE_HALF_ANGLE = 30.0
INDOOR_SMOKE_FACTOR = 1.5

FLAME_NEAR_M = 3.0
FOG_VIS_M = 300.0
HIGH_WIND_KMH = 25.0
DEFAULT_HOUR = 22


# ---------- helpers ----------
def _weather_hour(weather: dict, hour: int | None) -> dict:
    if "t" in weather and "windFrom" in weather:
        return weather
    h = DEFAULT_HOUR if hour is None else int(hour)
    if h in weather:
        return weather[h]
    if str(h) in weather:
        return weather[str(h)]
    raise KeyError(f"no weather for hour {h}")


def _heat_param(f: dict) -> tuple[float, float] | None:
    t = f.get("type")
    if t == "heater":
        return HEAT[f.get("kind") or "electric"]
    if t == "angithi":
        return HEAT["angithi"]
    if t == "bonfire":
        return HEAT["bonfire"]
    return None


def _smoke_sources(venue: dict) -> list[dict]:
    return [f for f in venue.get("features", [])
            if f.get("type") in ("angithi", "bonfire") or (f.get("type") == "heater" and f.get("kind") == "coal")]


def _flames(venue: dict) -> list[dict]:
    """Open flames for the kids rule: angithis, bonfires, coal and gas heaters."""
    return [f for f in venue.get("features", [])
            if f.get("type") in ("angithi", "bonfire")
            or (f.get("type") == "heater" and f.get("kind") in ("coal", "gas"))]


def _point(f: dict) -> tuple[float, float]:
    return float(f.get("x", 0.0)), float(f.get("y", 0.0))


# ---------- warmth ----------
def draught_at(x: float, y: float, venue: dict, wh: dict) -> float:
    """0..1: how much wind blows in on (x, y) through a nearby open gate or open side."""
    best = 0.0
    wind_from = wh["windFrom"]
    for f in venue.get("features", []):
        if f.get("type") == "gate" and f.get("open", True):
            ox, oy = _point(f)
            d = dist(x, y, ox, oy)
        elif f.get("type") == "open_side" and f.get("from") and f.get("to"):
            (ax, ay), (bx, by) = f["from"], f["to"]
            d = point_segment_distance(x, y, ax, ay, bx, by)
            # direction to the nearest point of the side
            vx, vy = bx - ax, by - ay
            l2 = vx * vx + vy * vy or 1.0
            t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
            ox, oy = ax + t * vx, ay + t * vy
        else:
            continue
        facing = max(0.0, math.cos(math.radians(angle_diff(wind_from, bearing(x, y, ox, oy)))))
        best = max(best, math.exp(-d / DRAUGHT_RANGE_M) * facing)
    return best


def warmth_at(x: float, y: float, venue: dict, weather: dict, hour: int | None = None) -> float:
    """Feels-like °C at a point. Used by C for heater-move fixes."""
    wh = _weather_hour(weather, hour)
    vtype = venue.get("type", "open_lawn")
    temp = wh["t"] + (INDOOR_BONUS_C if vtype in INDOOR else 0.0)
    for f in venue.get("features", []):
        p = _heat_param(f)
        if p:
            b, r = p
            fx, fy = _point(f)
            temp += b * math.exp(-dist(x, y, fx, fy) / r)
    temp -= EXPOSURE.get(vtype, 1.0) * wh["wind"] * WIND_CHILL_K * draught_at(x, y, venue, wh)
    return temp


# ---------- noise ----------
def noise_at(x: float, y: float, venue: dict) -> float:
    levels = []
    for f in venue.get("features", []):
        if f.get("type") == "dj_speaker":
            sx, sy, ls = *_point(f), float(f.get("db") or DJ_DB_DEFAULT)
        elif f.get("type") == "dance_floor":
            sx, sy = _point(f)
            if f.get("w") is not None and f.get("h") is not None:
                sx, sy = sx + f["w"] / 2, sy + f["h"] / 2
            ls = DANCE_FLOOR_DB
        else:
            continue
        levels.append(ls - 20 * math.log10(max(dist(x, y, sx, sy), 1.0)))
    if not levels:
        return QUIET_DB
    return 10 * math.log10(sum(10 ** (lv / 10) for lv in levels))


# ---------- smoke ----------
def smoke_at(x: float, y: float, venue: dict, weather: dict, hour: int | None = None) -> float:
    wh = _weather_hour(weather, hour)
    dir_to = (wh["windFrom"] + 180) % 360
    total = 0.0
    for f in _smoke_sources(venue):
        sx, sy = _point(f)
        d = dist(sx, sy, x, y)
        if d > SMOKE_RANGE_M:
            continue
        theta = angle_diff(bearing(sx, sy, x, y), dir_to) if d > 0 else 0.0
        if theta <= SMOKE_HALF_ANGLE:
            total += (1 - d / SMOKE_RANGE_M) * math.cos(math.radians(theta * 3))
    if venue.get("type") in INDOOR:
        total *= INDOOR_SMOKE_FACTOR
    return max(0.0, min(1.0, total))


# ---------- public API (contract Section 10) ----------
def table_scores(venue: dict, weather: dict, hour: int) -> dict[str, dict]:
    """tableId -> {warmth °C, noise dB, smoke 0..1}."""
    wh = _weather_hour(weather, hour)
    out = {}
    for t in venue.get("tables", []):
        x, y = t["x"], t["y"]
        out[t["id"]] = {
            "warmth": round(warmth_at(x, y, venue, wh), 1),
            "noise": round(noise_at(x, y, venue), 1),
            "smoke": round(smoke_at(x, y, venue, wh), 2),
        }
    return out


def plumes(venue: dict, weather: dict, hour: int | None = None) -> list[dict]:
    wh = _weather_hour(weather, hour)
    dir_to = (wh["windFrom"] + 180) % 360
    return [{"source": f["id"], "x": _point(f)[0], "y": _point(f)[1], "dirTo": dir_to,
             "len": SMOKE_RANGE_M, "halfAngle": SMOKE_HALF_ANGLE} for f in _smoke_sources(venue)]


def _hour_label(hour: int) -> str:
    h = int(hour) % 24
    return f"{(h % 12) or 12} {'AM' if h < 12 else 'PM'}"


def _fname(f: dict) -> str:
    return f.get("label") or f"{f.get('type', 'feature').replace('_', ' ')} {f.get('id', '')}".strip()


def warnings(venue: dict, weather: dict, hour: int | None = None) -> list[dict]:
    wh = _weather_hour(weather, hour)
    out: list[dict] = []
    if venue.get("type") in INDOOR:
        for f in venue.get("features", []):
            if f.get("type") in ("angithi", "bonfire") or (f.get("type") == "heater" and f.get("kind") in ("gas", "coal")):
                out.append({"code": "CO_RISK", "featureId": f["id"],
                            "message": f"Carbon monoxide risk from {_fname(f)}: use electric heaters indoors or keep tent sides open"})
    if wh["vis"] < FOG_VIS_M:
        when = f" at {_hour_label(hour)}" if hour is not None else ""
        out.append({"code": "FOG", "message": f"Dense fog{when}: visibility {int(wh['vis'])} m. Plan rides home early and drive slowly"})
    if wh["wind"] > HIGH_WIND_KMH:
        out.append({"code": "HIGH_WIND", "message": f"Strong wind ({wh['wind']:.0f} km/h): secure tent sides and keep flames sheltered"})
    flames = _flames(venue)
    for t in venue.get("tables", []):
        for f in flames:
            fx, fy = _point(f)
            if dist(t["x"], t["y"], fx, fy) <= FLAME_NEAR_M:
                out.append({"code": "KIDS_NEAR_FLAME", "tableId": t["id"], "featureId": f["id"],
                            "message": f"Table {t['id']} is within 3 m of an open flame: the solver will keep kids away"})
                break
    return out


def kids_unsafe_tables(venue: dict) -> list[str]:
    """Table ids within 3 m of an open flame (C's solver keeps kids out of these)."""
    return [w["tableId"] for w in warnings(venue, {"t": 0, "wind": 0, "windFrom": 0, "vis": 10000, "humidity": 0})
            if w["code"] == "KIDS_NEAR_FLAME"]


def compute(venue: dict, weather: dict, hour: int) -> dict:
    """Full Scores for one hour."""
    wh = _weather_hour(weather, hour)
    return {
        "hour": int(hour),
        "weather": dict(wh),
        "tables": table_scores(venue, wh, hour),
        "plumes": plumes(venue, wh),
        "warnings": warnings(venue, wh, hour),
    }
