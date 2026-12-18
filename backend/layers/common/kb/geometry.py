"""Venue geometry. Pure functions, no AWS.

Coordinate system
-----------------
* Units are metres. (0, 0) is the top-left corner of the venue plan.
* x grows to the right (east), y grows DOWN the screen (south).
* Bearings are compass-style: **0° = up on the plan = north = −y**, measured
  clockwise. So east (+x) = 90°, south (+y) = 180°, west (−x) = 270°.
* Weather `windFrom` uses the same convention (meteorological "wind from").
"""
from __future__ import annotations

import math

# Features that block the line of sight between two tables.
_SIGHT_BLOCKERS_RECT = ("stage", "mandap", "buffet")
_DEFAULT_PILLAR_R = 0.5

_TYPE_NAMES = {
    "gate": "Gate", "open_side": "open side", "stage": "stage", "mandap": "mandap",
    "dj_speaker": "DJ", "dance_floor": "dance floor", "buffet": "buffet",
    "heater": "Heater", "angithi": "Angithi", "bonfire": "bonfire",
    "washroom": "washroom", "ramp": "ramp", "pillar": "Pillar", "entrance_kiosk": "kiosk",
}


def dist(ax, ay, bx, by) -> float:
    return math.hypot(bx - ax, by - ay)


def bearing(ax, ay, bx, by) -> float:
    """Compass bearing from A to B in degrees [0, 360). 0 = north (−y), clockwise."""
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return 0.0
    return math.degrees(math.atan2(dx, -dy)) % 360.0


def angle_diff(a: float, b: float) -> float:
    """Smallest absolute difference between two bearings, 0..180."""
    d = abs((a - b) % 360.0)
    return 360.0 - d if d > 180.0 else d


def _is_rect(f: dict) -> bool:
    return f.get("w") is not None and f.get("h") is not None


def feature_center(f: dict) -> tuple[float, float]:
    if f.get("type") == "open_side" and f.get("from") and f.get("to"):
        (x1, y1), (x2, y2) = f["from"], f["to"]
        return ((x1 + x2) / 2, (y1 + y2) / 2)
    x, y = float(f.get("x", 0.0)), float(f.get("y", 0.0))
    if _is_rect(f):
        return (x + f["w"] / 2, y + f["h"] / 2)
    return (x, y)


def point_segment_distance(px, py, ax, ay, bx, by) -> float:
    vx, vy = bx - ax, by - ay
    seg_len2 = vx * vx + vy * vy
    if seg_len2 == 0:
        return dist(px, py, ax, ay)
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / seg_len2))
    return dist(px, py, ax + t * vx, ay + t * vy)


def segment_hits_rect(p1, p2, rect: tuple[float, float, float, float]) -> bool:
    """Does segment p1→p2 touch the axis-aligned rectangle (x, y, w, h)? (Liang–Barsky)"""
    x0, y0 = p1
    x1, y1 = p2
    rx, ry, rw, rh = rect
    xmin, xmax, ymin, ymax = rx, rx + rw, ry, ry + rh
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0 - xmin), (dx, xmax - x0), (-dy, y0 - ymin), (dy, ymax - y0)):
        if p == 0:
            if q < 0:
                return False
            continue
        t = q / p
        if p < 0:
            if t > t1:
                return False
            t0 = max(t0, t)
        else:
            if t < t0:
                return False
            t1 = min(t1, t)
    return t0 <= t1


def segment_hits_circle(p1, p2, cx, cy, r) -> bool:
    return point_segment_distance(cx, cy, p1[0], p1[1], p2[0], p2[1]) <= r


def tables_see(t1: dict, t2: dict, venue: dict, max_dist: float = 20.0) -> bool:
    """Can people at t1 see t2? False if farther than max_dist or the straight
    line between the table centres crosses a stage, mandap, buffet or pillar."""
    a, b = (t1["x"], t1["y"]), (t2["x"], t2["y"])
    if dist(*a, *b) > max_dist:
        return False
    for f in venue.get("features", []):
        ftype = f.get("type")
        if ftype in _SIGHT_BLOCKERS_RECT and _is_rect(f):
            if segment_hits_rect(a, b, (f["x"], f["y"], f["w"], f["h"])):
                return False
        elif ftype == "pillar":
            if segment_hits_circle(a, b, f.get("x", 0.0), f.get("y", 0.0), f.get("r") or _DEFAULT_PILLAR_R):
                return False
    return True


def feature_distance(x: float, y: float, f: dict) -> float:
    """Distance from a point to a feature: open sides as segments, rectangles to their edge, else the point."""
    if f.get("type") == "open_side" and f.get("from") and f.get("to"):
        (ax, ay), (bx, by) = f["from"], f["to"]
        return point_segment_distance(x, y, ax, ay, bx, by)
    if _is_rect(f):
        rx, ry, rw, rh = f["x"], f["y"], f["w"], f["h"]
        dx = max(rx - x, 0.0, x - (rx + rw))
        dy = max(ry - y, 0.0, y - (ry + rh))
        return math.hypot(dx, dy)
    return dist(x, y, f.get("x", 0.0), f.get("y", 0.0))


def nearest_feature(x, y, venue: dict, types: list[str]) -> tuple[dict | None, float]:
    best, best_d = None, math.inf
    for f in venue.get("features", []):
        if f.get("type") in types:
            d = feature_distance(x, y, f)
            if d < best_d:
                best, best_d = f, d
    return best, best_d


def feature_name(f: dict) -> str:
    """Human name: its label, else "Heater H2" for numbered things, else "the stage"."""
    if f.get("label"):
        return f["label"]
    name = _TYPE_NAMES.get(f.get("type", ""), f.get("type", "feature"))
    if name[:1].isupper():
        return f"{name} {f.get('id', '')}".strip()
    return f"the {name}"


_LANDMARK_TYPES = ["heater", "angithi", "bonfire", "washroom", "buffet", "dj_speaker",
                   "dance_floor", "gate", "pillar", "entrance_kiosk", "mandap"]


def landmark_text(table: dict, venue: dict) -> str:
    """Short directions for guests, e.g. "near Heater H2, left of the stage"."""
    x, y = table["x"], table["y"]
    parts: list[str] = []
    near, d = nearest_feature(x, y, venue, _LANDMARK_TYPES)
    if near is not None and d <= 8.0:
        parts.append(f"near {feature_name(near)}")

    anchor, _ = nearest_feature(x, y, venue, ["stage"])
    if anchor is None:
        anchor, _ = nearest_feature(x, y, venue, ["mandap"])
    if anchor is not None and _is_rect(anchor):
        # Guests face the stage, which is assumed to be at the north end:
        # left = west (smaller x), right = east (larger x).
        what = "the stage" if anchor["type"] == "stage" else "the mandap"
        if x < anchor["x"]:
            parts.append(f"left of {what}")
        elif x > anchor["x"] + anchor["w"]:
            parts.append(f"right of {what}")
        else:
            parts.append(f"in front of {what}")

    if not parts:
        parts.append(f"table {table.get('id', '')}".strip())
    return ", ".join(parts)
