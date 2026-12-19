"""The CP-SAT model: which unit sits at which table, with every hard rule (Person C)."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from kb.geometry import dist
from kb.scoring import kids_unsafe_tables
from solver.units import NEIGHBOUR_M, Unit

MIN_SINGLES = 4         # fewer than this is not a singles table
MAX_EXTRA_CHAIR_SHARE = 0.2     # never squeeze more than 2 extra chairs in at a 10-seat table


class SeatingError(ValueError):
    """The guests cannot be seated, with a reason a coordinator can act on."""


@dataclass
class Vars:
    x: dict[tuple[str, str], cp_model.IntVar]          # (unit id, table id) -> bool; missing = not allowed
    units: list[Unit]
    tables: list[dict]
    pins: dict[str, str]                               # unit id -> table id
    unit_of: dict[str, Unit]                           # guest id -> unit
    extra: dict[str, cp_model.IntVar] = field(default_factory=dict)   # table id -> extra chairs
    alone: dict[str, cp_model.IntVar] = field(default_factory=dict)
    penalties: list = field(default_factory=list)      # (weight, bool) pairs to subtract

    def at(self, u: str, t: str):
        return self.x.get((u, t), 0)

    def allowed(self, u: str) -> list[str]:
        return [t["id"] for t in self.tables if (u, t["id"]) in self.x]


def pinned_tables(event: dict, rules: list[dict], fixed: dict | None) -> dict[str, str]:
    """guestId -> tableId for hard fixed_table rules and `fixed`. Reality (`fixed`) wins over rules."""
    ids = {t["id"] for t in event["venue"]["tables"]}
    pins = {g: r["tableId"] for r in rules
            if r["kind"] == "fixed_table" and r.get("hard", True) and r.get("tableId") in ids
            for g in r["guests"]}
    pins.update({g: t for g, t in (fixed or {}).items() if t in ids})
    return pins


def seat_shortage(event: dict, guests: int, singles: int) -> int:
    """How many guests do not fit on the normal chairs (backup tables are never counted)."""
    tables = [t for t in event["venue"]["tables"] if not t.get("buffer")]
    normal = sum(t["seats"] for t in tables if not t.get("singles"))
    if singles < MIN_SINGLES:
        singles = 0
    single_seats = sum(t["seats"] for t in tables if t.get("singles"))
    return max(0, guests - normal - min(single_seats, singles))


def build_model(event: dict, units: list[Unit], rules: list[dict], scores_by_hour: dict,
                prev_plan: dict | None = None, fixed: dict | None = None, *,
                relaxed: bool = False, extra_chairs: int = 0,
                barred: dict[str, set[str]] | None = None) -> tuple[cp_model.CpModel, Vars]:
    """`scores_by_hour` is unused here (the hard rules are weather-free); it keeps the contract signature.

    extra_chairs: at most this many chairs may be added to a table, each at a cost.
    barred: guestId -> tables this guest must not get.
    """
    venue = event["venue"]
    tables = venue["tables"]
    m = cp_model.CpModel()
    unit_of = {g: u for u in units for g in u.guestIds}

    guest_pins = pinned_tables(event, rules, fixed)
    pins = {u.id: next(guest_pins[g] for g in u.guestIds if g in guest_pins)
            for u in units if any(g in guest_pins for g in u.guestIds)}
    prev = (prev_plan or {}).get("assign") or {}
    held = defaultdict(set)     # table -> units that already sat there
    for g, t in prev.items():
        if g in unit_of:
            held[t].add(unit_of[g].id)
    pinned_tables_used = set(pins.values())
    unsafe = set(kids_unsafe_tables(venue))
    open_singles = sum(u.singles for u in units) >= MIN_SINGLES

    # ---- variables: only for allowed (unit, table) pairs ----
    x = {}
    for u in units:
        for t in tables:
            tid = t["id"]
            if u.id in pins:
                ok = tid == pins[u.id]
            elif barred and any(tid in barred.get(g, ()) for g in u.guestIds):
                ok = False
            elif t.get("buffer"):
                ok = False                                              # (2) backup tables stay empty
            elif t.get("singles") and not (u.singles and open_singles):
                ok = False
            elif u.kids and tid in unsafe:
                ok = False                                              # (6) kids away from flames
            elif u.wheelchair > t.get("wheelchairSlots", 0):
                ok = False                                              # (3)
            elif t.get("locked") and (held[tid] or tid in pinned_tables_used):
                ok = u.id in held[tid]                                  # (8) VIP table already in use
            else:
                ok = True       # a VIP table nobody holds yet is open; the objective favours VIPs
            if ok:
                x[u.id, tid] = m.NewBoolVar(f"x_{u.id}_{tid}")
        if not any((u.id, t["id"]) in x for t in tables):
            names = ", ".join(g.get("name", g["id"]) for g in u.guests[:3])
            raise SeatingError(f"No table can take {names}: check wheelchair spaces, flames and locked tables")
    v = Vars(x=x, units=units, tables=tables, pins=pins, unit_of=unit_of)

    # (1) one table each
    for u in units:
        m.AddExactlyOne(x[u.id, t] for t in v.allowed(u.id))

    # (2) capacity and (3) wheelchair spaces. Already-seated guests are a fact, even over the limit.
    for t in tables:
        tid = t["id"]
        here = [u for u in units if (u.id, tid) in x]
        if not here:
            continue
        seated = [u for u in here if pins.get(u.id) == tid]
        cap = max(t["seats"], sum(u.size for u in seated))
        load = sum(u.size * x[u.id, tid] for u in here)
        k = 0 if t.get("buffer") else min(extra_chairs, math.ceil(t["seats"] * MAX_EXTRA_CHAIR_SHARE))
        if k:
            v.extra[tid] = m.NewIntVar(0, k, f"extra_{tid}")
            m.Add(load <= cap + v.extra[tid])
        else:
            m.Add(load <= cap)
        if any(u.wheelchair for u in here):
            slots = max(t.get("wheelchairSlots", 0), sum(u.wheelchair for u in seated))
            m.Add(sum(u.wheelchair * x[u.id, tid] for u in here if u.wheelchair) <= slots)

    # (4) feuds never share a table
    for r in rules:
        if r["kind"] != "apart" or not r.get("hard"):
            continue
        a, b = (unit_of.get(g) for g in r["guests"][:2])
        if a is None or b is None or a is b or (pins.get(a.id) and pins.get(a.id) == pins.get(b.id)):
            continue
        for t in tables:
            if (a.id, t["id"]) in x and (b.id, t["id"]) in x:
                m.AddAtMostOne(x[a.id, t["id"]], x[b.id, t["id"]])

    # (5) pieces of one family sit at neighbouring tables (a wish, not a rule, when relaxed)
    groups = defaultdict(list)
    for u in units:
        if u.same_family_group:
            groups[u.same_family_group].append(u)
    near = {t["id"]: [o["id"] for o in tables if dist(t["x"], t["y"], o["x"], o["y"]) <= NEIGHBOUR_M]
            for t in tables}
    for members in groups.values():
        # Every piece is next to the first one; asking it of all pairs would make 4+ pieces impossible.
        hub = members[0]
        for other in members[1:]:
            if hub.id in pins and other.id in pins:
                continue
            miss = m.NewBoolVar(f"far_{hub.id}_{other.id}") if relaxed else 0
            if relaxed:
                v.penalties.append((20, miss))
            for tid in v.allowed(hub.id):
                m.Add(sum(v.at(other.id, n) for n in near[tid]) + miss >= x[hub.id, tid])
    return m, v
