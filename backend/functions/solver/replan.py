"""Re-planning: move as few seated people as possible (Person C)."""
from __future__ import annotations

from kb.geometry import dist
from solver.model import NEIGHBOUR_M, Vars
from solver.units import Unit

W_MOVE = 100            # per person: more than any comfort gain, so nobody moves just to be a bit warmer
W_FAMILY_TABLE, W_FAMILY_NEAR = 30, 15


def add_min_moves(model, v: Vars, units: list[Unit], prev_assign: dict[str, str], fixed: dict[str, str]) -> list:
    """Objective terms (weight, var). New guests are free; `fixed` guests are already pinned by the model.

    Counted per person, so a family that was split between tables is judged fairly.
    """
    terms = []
    for u in units:
        before = [prev_assign[g] for g in u.guestIds if g in prev_assign]
        if not before:
            continue
        # A seating plan that already works is the best place to start searching.
        home = max(set(before), key=before.count)
        for t in v.allowed(u.id):
            leaving = sum(p != t for p in before)
            if leaving:
                terms.append((-W_MOVE * leaving, v.x[u.id, t]))
            model.AddHint(v.x[u.id, t], t == home)
    return terms + _join_family(v, units, fixed)


def _join_family(v: Vars, units: list[Unit], fixed: dict[str, str]) -> list:
    """Late relatives of a family that cannot move: same table if there is room, else next door."""
    at = {t["id"]: t for t in v.tables}
    homes: dict[str, set[str]] = {}
    for u in units:
        if u.id in v.pins and any(g in fixed for g in u.guestIds):
            for f in u.families:
                homes.setdefault(f, set()).add(v.pins[u.id])
    terms = []
    for u in units:
        spots = set().union(*(homes.get(f, set()) for f in u.families))
        if u.id in v.pins or not spots:
            continue
        for t in v.allowed(u.id):
            if t in spots:
                terms.append((W_FAMILY_TABLE, v.x[u.id, t]))
            elif any(dist(at[t]["x"], at[t]["y"], at[s]["x"], at[s]["y"]) <= NEIGHBOUR_M for s in spots):
                terms.append((W_FAMILY_NEAR, v.x[u.id, t]))
    return terms
