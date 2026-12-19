"""Feuding guests out of each other's sight, and a lively singles table (Person C)."""
from __future__ import annotations

from kb.geometry import feature_distance, tables_see
from solver.model import MIN_SINGLES, Vars

W_IN_SIGHT = 30             # only used by the relaxed model, where this is a wish
W_SIDES, W_AGES, W_DANCE = 5, 3, 2
FAR_M = 40.0


def sight_pairs(rules: list[dict]) -> list[tuple[str, str]]:
    return [(r["guests"][0], r["guests"][1]) for r in rules
            if r["kind"] == "apart" and r.get("hard") and r.get("outOfSight") and len(set(r["guests"])) == 2]


def visible_tables(venue: dict) -> dict[str, set[str]]:
    """tableId -> tables its guests can see (always including their own)."""
    tables = venue["tables"]
    return {a["id"]: {b["id"] for b in tables if a is b or tables_see(a, b, venue)} for a in tables}


def add_out_of_sight(model, v: Vars, rules: list[dict], venue: dict, *, relaxed: bool = False) -> list:
    terms, sees = [], None
    for n, (ga, gb) in enumerate(sight_pairs(rules)):
        a, b = v.unit_of.get(ga), v.unit_of.get(gb)
        if a is None or b is None or a is b or (a.id in v.pins and b.id in v.pins):
            continue
        sees = sees or visible_tables(venue)
        seen = model.NewBoolVar(f"seen_{n}") if relaxed else 0
        if relaxed:
            terms.append((-W_IN_SIGHT, seen))
        for t in v.allowed(a.id):
            # If a sits at t, b sits at none of the tables visible from t.
            model.Add(v.x[a.id, t] + sum(v.at(b.id, o) for o in sees[t]) <= 1 + seen)
    return terms


def feuds_separated(rules: list[dict], assign: dict[str, str], venue: dict) -> int:
    """Feuds at different tables and, where the rule asks for it, out of sight."""
    sees = visible_tables(venue)
    count = 0
    for r in rules:
        if r["kind"] != "apart" or not all(g in assign for g in r["guests"]):
            continue
        a, b = (assign[g] for g in r["guests"][:2])
        count += a != b and not (r.get("outOfSight") and b in sees[a])
    return count


def add_singles_mix(model, v: Vars, venue: dict, *, relaxed: bool = False) -> list:
    """The singles table has enough people from both sides, of similar age."""
    terms = []
    floors = [f for f in venue.get("features", []) if f["type"] == "dance_floor"]
    tables = [t for t in v.tables if t.get("singles")]

    def to_floor(t):
        return min((feature_distance(t["x"], t["y"], f) for f in floors), default=0.0)

    for n, t in enumerate(sorted(tables, key=to_floor)):
        tid = t["id"]
        here = [(u, v.x[u.id, tid]) for u in v.units if (u.id, tid) in v.x]
        free = [u for u, _ in here if u.id not in v.pins]
        if not free:
            continue
        bride = sum(x for u, x in here if u.side == "bride")
        groom = sum(x for u, x in here if u.side == "groom")
        total = sum(x for _, x in here)
        if not relaxed and len(free) == len(here):      # with people already seated we take what we get
            # The table next to the dance floor is always used (there are enough singles, or nobody
            # would be allowed here); a second one only if it fills up too.
            enough = len(here) >= MIN_SINGLES <= t["seats"]
            used = 1 if n == 0 and enough else model.NewBoolVar(f"singles_{tid}")
            model.Add(total >= MIN_SINGLES * used)
            model.Add(total <= len(here) * used)
            if {u.side for u, _ in here} >= {"bride", "groom"}:
                model.Add(bride >= used)
                model.Add(groom >= used)

        gap = model.NewIntVar(0, len(here), f"sides_{tid}")
        model.Add(gap >= bride - groom)
        model.Add(gap >= groom - bride)
        oldest, youngest = model.NewIntVar(0, 120, f"old_{tid}"), model.NewIntVar(0, 120, f"young_{tid}")
        spread = model.NewIntVar(0, 120, f"ages_{tid}")
        for u, x in here:
            model.Add(oldest >= u.ages[0] * x)
            model.Add(youngest <= u.ages[0] + 120 * (1 - x))
        model.Add(spread >= oldest - youngest)
        terms += [(-W_SIDES, gap), (-W_AGES, spread)]
        if floors:
            terms += [(-W_DANCE * min(1.0, to_floor(t) / FAR_M), x) for _, x in here]
    return terms
