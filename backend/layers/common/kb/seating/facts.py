"""Facts about guests and the must-have seating rules (Person C).

Used by the solver and by the live fixes, so both agree on who needs warmth or quiet and
on which seats are allowed. Pure functions, no AWS.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from kb.geometry import dist, tables_see
from kb.scoring import kids_unsafe_tables

NEIGHBOUR_M = 6.0       # "the next table"
AWAY = {"released", "no_show"}


def _needs(g: dict) -> set[str]:
    return set(g.get("needs") or [])


def cold_prio(g: dict) -> float:
    age = g.get("age") or 0
    if age >= 70 or _needs(g) & {"infant", "pregnant", "elderly_frail"}:
        return 3
    return 2 if age >= 60 else 0.5


def quiet_need(g: dict) -> int:
    return int((g.get("age") or 0) >= 70 or bool(_needs(g) & {"hearing", "infant"}))


def smoke_sensitive(g: dict) -> int:
    return int(bool(_needs(g) & {"asthma", "infant", "pregnant"}))


def is_elderly(g: dict) -> bool:
    return (g.get("age") or 0) >= 65 or "elderly_frail" in _needs(g)


def is_kid(g: dict) -> bool:
    # Age can be missing on a hand-typed guest; only a known age makes someone a kid.
    age = g.get("age")
    return (age is not None and age <= 12) or "infant" in _needs(g)


def uses_wheelchair(g: dict) -> bool:
    return "wheelchair" in _needs(g)


def seats_now(guests: list[dict], plan: dict) -> dict[str, str]:
    """guestId -> table tonight. `tableId` is live (swaps, standby); the plan is the fallback."""
    assign = plan.get("assign") or {}
    out = {}
    for g in guests:
        table = g["tableId"] if "tableId" in g else assign.get(g["id"])
        if table and g.get("rsvp") != "no" and g.get("status") not in AWAY:
            out[g["id"]] = table
    return out


class SeatRules:
    """Would moving these guests break a must-have rule? Only looks at the people who move."""

    def __init__(self, event: dict, guests: list[dict], rules: list[dict]):
        self.venue = event["venue"]
        self.tables = {t["id"]: t for t in self.venue["tables"]}
        self.guests = {g["id"]: g for g in guests}
        self.unsafe = set(kids_unsafe_tables(self.venue))
        self.fixed = {g: r["tableId"] for r in rules if r["kind"] == "fixed_table" and r.get("hard", True)
                      for g in r["guests"]}
        self.feuds, self.same, self.close = defaultdict(list), defaultdict(set), defaultdict(set)
        families = defaultdict(set)
        for g in guests:
            families[g.get("familyId") or g["id"]].add(g["id"])
        groups = list(families.values())
        for r in rules:
            if not r.get("hard"):
                continue
            ids = set(r.get("guests") or [])
            if r["kind"] == "apart" and len(r["guests"]) >= 2:
                a, b = r["guests"][:2]
                self.feuds[a].append((b, bool(r.get("outOfSight"))))
                self.feuds[b].append((a, bool(r.get("outOfSight"))))
            elif r["kind"] == "same_table":
                for g in ids:
                    self.same[g] |= ids - {g}
            elif r["kind"] == "together":
                groups.append(ids | families.get(r.get("family"), set()))
        for ids in groups:
            for g in ids:
                self.close[g] |= ids - {g}

    def _near(self, a: str, b: str) -> bool:
        ta, tb = self.tables[a], self.tables[b]
        return dist(ta["x"], ta["y"], tb["x"], tb["y"]) <= NEIGHBOUR_M

    def allows(self, seats: dict[str, str], moves: dict[str, str]) -> bool:
        """`seats`: guestId -> table now. `moves`: guestId -> new table, all at the same time."""
        after = {**seats, **moves}
        for gid, tid in moves.items():
            g, t = self.guests.get(gid), self.tables.get(tid)
            if g is None or t is None or self.fixed.get(gid, tid) != tid:
                return False
            if t.get("singles") and g.get("singlesOptIn") is not True:
                return False
            if is_kid(g) and tid in self.unsafe:
                return False
            for other, hidden in self.feuds[gid]:
                there = self.tables.get(after.get(other))
                if there and (there["id"] == tid or (hidden and tables_see(t, there, self.venue))):
                    return False
            if any(after.get(o) not in (None, tid) for o in self.same[gid]):
                return False
            # Relatives may be one table apart, never further.
            if any(after.get(o) in self.tables and not self._near(tid, after[o]) for o in self.close[gid]):
                return False
        wheels = Counter(t for g, t in after.items() if g in self.guests and uses_wheelchair(self.guests[g]))
        return all(wheels[t] <= self.tables[t].get("wheelchairSlots", 0)
                   for g, t in moves.items() if uses_wheelchair(self.guests[g]))
