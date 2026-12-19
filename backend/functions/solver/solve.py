"""solve(): guests + rules + scores -> a Plan-shaped dict (Person C). No AWS."""
from __future__ import annotations

import json
import time
from collections import Counter, defaultdict

from ortools.sat.python import cp_model

from kb.geometry import dist, feature_distance, feature_name, nearest_feature
from solver.model import SeatingError, build_model, seat_shortage
from solver.nobody_alone import count_alone
from solver.objective import EARLY_LEAVER, MAIN_HOUR, SCALE, add_objective, hour_scores, unit_hour
from solver.replan import add_min_moves
from solver.sight_singles import (
    add_out_of_sight, add_singles_mix, feuds_separated, sight_pairs, visible_tables,
)
from solver.units import Unit, build_units, cold_prio, is_elderly, quiet_need, shared_trait, smoke_sensitive

SMOKE_NEAR_M = 15.0
MAX_REASONS = 3


def _run(event, units, rules, scores, prev_plan, fixed, time_limit, workers, *, relaxed, extra, barred):
    """One solver run -> (assign, objective) or None when no plan was found."""
    model, v = build_model(event, units, rules, scores, prev_plan, fixed, relaxed=relaxed, extra_chairs=extra,
                           barred=barred)
    venue = event["venue"]
    terms = add_out_of_sight(model, v, rules, venue, relaxed=relaxed) + add_singles_mix(model, v, venue, relaxed=relaxed)
    if prev_plan:
        terms += add_min_moves(model, v, units, prev_plan.get("assign") or {}, fixed)
    add_objective(model, v, units, v.tables, scores, venue, rules, relaxed=relaxed, extra_terms=terms)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(1.0, time_limit)
    solver.parameters.num_search_workers = workers
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    assign = {g: t for (uid, t), var in v.x.items() if solver.Value(var)
              for u in (by_id(units)[uid],) for g in u.guestIds}
    return assign, solver.ObjectiveValue() / SCALE


def by_id(units: list[Unit]) -> dict[str, Unit]:
    return {u.id: u for u in units}


def solve(event: dict, guests: list[dict], rules: list[dict], scores_by_hour: dict,
          prev_plan: dict | None = None, fixed: dict[str, str] | None = None,
          time_limit: float = 20, workers: int = 8, barred: dict[str, set[str]] | None = None) -> dict:
    """Seat everyone. Returns a Plan without `version`.

    One field goes beyond the contract: `extraChairs` {tableId: n}. It is empty unless there
    are more guests than chairs; then it says where to add a chair.
    """
    started = time.monotonic()
    if not guests:
        raise SeatingError("There are no guests to seat")
    venue = event["venue"]
    table_ids = {t["id"] for t in venue["tables"]}
    fixed = {g: t for g, t in (fixed or {}).items() if t in table_ids}
    pins = {g: r["tableId"] for r in rules if r["kind"] == "fixed_table" and r.get("hard", True)
            and r.get("tableId") in table_ids for g in r["guests"]} | fixed
    prev = (prev_plan or {}).get("assign") or {}
    units = build_units(guests, rules, event, pinned=pins, seated=prev)

    # More guests than chairs: allow just enough extra chairs per table, and say so.
    usable = [t for t in venue["tables"] if not t.get("buffer")]
    short = seat_shortage(event, len(guests), sum(u.singles for u in units))
    extra = -(-short // max(1, sum(not t.get("singles") for t in usable)))
    if short and prev:
        extra += 1      # on a full floor, one more chair saves several people from moving

    # The full model gets most of the time; the fallback only runs if it found nothing.
    result, relaxed = _run(event, units, rules, scores_by_hour, prev_plan, fixed, time_limit, workers,
                           relaxed=False, extra=extra, barred=barred), False
    if result is None:
        relaxed = True
        result = _run(event, units, rules, scores_by_hour, prev_plan, fixed, time_limit / 2, workers,
                      relaxed=True, extra=extra + 1, barred=barred)
    if result is None:
        raise SeatingError(_why_impossible(event, guests, short))
    assign, objective = result
    load = Counter(assign.values())
    chairs = {t["id"]: load[t["id"]] - t["seats"] for t in venue["tables"] if load[t["id"]] > t["seats"]}

    metrics = {
        "knowsNobody": count_alone(assign, units),
        "warmSeatsToPriorityPct": _warm_pct(assign, guests, usable, scores_by_hour),
        "feudsSeparated": feuds_separated(rules, assign, venue),
        "solveSeconds": round(time.monotonic() - started, 1),
        "objective": round(objective, 1),
    }
    print(json.dumps({"msg": "solved", "eventId": event.get("id"), "guests": len(guests), "units": len(units),
                      "relaxed": relaxed, "extraChairs": sum(chairs.values()), **metrics}))
    return {
        "relaxed": relaxed,
        "assign": assign,
        "moved": sorted(g for g, t in assign.items() if prev.get(g) and prev[g] != t),
        "metrics": metrics,
        "reasons": build_reasons(event, units, assign, scores_by_hour, rules),
        "extraChairs": chairs,
    }


def _why_impossible(event: dict, guests: list[dict], short: int) -> str:
    tables = [t for t in event["venue"]["tables"] if not t.get("buffer")]
    wheels = sum("wheelchair" in (g.get("needs") or []) for g in guests)
    slots = sum(t.get("wheelchairSlots", 0) for t in tables)
    if wheels > slots:
        return f"{wheels} guests use a wheelchair but the tables have only {slots} wheelchair spaces"
    if short:
        return f"{len(guests)} guests but {short} chairs too few: add tables or use a backup table"
    return "No seating plan satisfies every must-have rule: remove a rule or add a table"


def _warmest(tables: list[dict], scores: dict, hour: float) -> set[str]:
    """The warmest third of the tables."""
    at = hour_scores(scores, hour)
    ranked = sorted((t["id"] for t in tables), key=lambda t: -at[t]["warmth"])
    return set(ranked[:max(1, len(ranked) // 3)])


def _warm_pct(assign, guests, tables, scores) -> float:
    warm = _warmest(tables, scores, MAIN_HOUR)
    first = [g["id"] for g in guests if cold_prio(g) == 3]
    return round(100 * sum(assign[g] in warm for g in first) / len(first), 1) if first else 100.0


# ---------- reasons: 1-3 true facts per guest, most personal first ----------
def _clock(hour: float) -> str:
    h, m = int(hour) % 24, round(hour % 1 * 60)
    return f"{h % 12 or 12}:{m:02d}"


def build_reasons(event: dict, units: list[Unit], assign: dict[str, str], scores: dict,
                  rules: list[dict] = ()) -> dict[str, list[str]]:
    venue = event["venue"]
    tables = {t["id"]: t for t in venue["tables"]}
    usable = [t for t in venue["tables"] if not t.get("buffer")]
    seated = defaultdict(list)
    for u in units:
        for g in u.guests:
            seated[assign[g["id"]]].append(g)
    groups = defaultdict(set)
    for u in units:
        if u.same_family_group:
            groups[u.same_family_group] |= {assign[g] for g in u.guestIds}
    smokers = [f for f in venue.get("features", []) if f["type"] in ("angithi", "bonfire") or f.get("kind") == "coal"]
    sees = visible_tables(venue)
    hidden = {g for pair in sight_pairs(rules) if all(p in assign for p in pair)
              and assign[pair[1]] not in sees[assign[pair[0]]] for g in pair}
    out = {}
    for u in units:
        t = tables[assign[u.guestIds[0]]]
        tid, x, y = t["id"], t["x"], t["y"]
        at = hour_scores(scores, unit_hour(u))
        warm = tid in _warmest(usable, scores, unit_hour(u))
        quiet = at[tid]["noise"] <= sorted(at[o["id"]]["noise"] for o in usable)[len(usable) // 3]
        gate, gate_d = nearest_feature(x, y, {"features": [
            f for f in venue.get("features", []) if f["type"] == "gate" and f.get("open", True)]}, ["gate"])
        wc, wc_d = nearest_feature(x, y, venue, ["washroom"])
        _, mandap_d = nearest_feature(x, y, venue, ["mandap"])
        fires = [f for f in smokers if dist(x, y, f["x"], f["y"]) <= SMOKE_NEAR_M]
        for g in u.guests:
            needs, r = set(g.get("needs") or []), []
            if t.get("singles"):
                _, floor_d = nearest_feature(x, y, venue, ["dance_floor"])
                r.append("singles table near the dance floor" if floor_d <= 10 else "at the singles table you opted in to")
            if "wheelchair" in needs and t.get("wheelchairSlots"):
                r.append("warm table with wheelchair space" if warm else "table with wheelchair space")
            elif warm and cold_prio(g) >= 2:
                r.append("one of the warmest tables")
            if smoke_sensitive(g) and at[tid]["smoke"] < 0.05:
                r.append(f"upwind of the {fires[0]['type']}" if fires else "away from all smoke")
            if quiet_need(g) and quiet:
                r.append("one of the quietest tables")
            r += _company(g, seated[tid])
            if g["id"] in hidden:
                r.append("out of sight of a feuding relative")      # for the coordinator; B never shows it to guests
            if u.leaveHour <= EARLY_LEAVER and gate and gate_d <= 15:
                r.append(f"near {feature_name(gate)} for your {_clock(u.leaveHour)} exit")
            elif u.staysForPheras and mandap_d <= 15:
                r.append("close to the mandap for the pheras")
            if is_elderly(g) and wc and wc_d <= 12:
                r.append("short walk to the washroom")
            if g.get("vipLock") and t.get("locked"):
                r.append("at the reserved family table")
            for diet in ("jain", "kids"):
                if f"diet_{diet}" in needs and any(
                        f["type"] == "buffet" and diet in (f.get("counters") or [])
                        and feature_distance(x, y, f) <= 12 for f in venue.get("features", [])):
                    r.append(f"near the {diet} food counter")
            family = sum(o.get("familyId") == g.get("familyId") for o in seated[tid]) - 1
            if family:
                r.append(f"with {family} of your family")
            if len(groups.get(u.same_family_group, ())) > 1:
                r.append("rest of the family at the next table")
            if u.leaveHour > EARLY_LEAVER and warm and "one of the warmest tables" not in r and not any(
                    s.startswith("warm table") for s in r):
                r.append("one of the warmest tables")
            out[g["id"]] = r[:MAX_REASONS] or ["best free table that keeps every rule"]
    return out


def _company(g: dict, table: list[dict]) -> list[str]:
    """Who is here for this guest: people they know, or people like them."""
    others = [o for o in table if o.get("familyId") != g.get("familyId")]
    known = [o for o in others if o["id"] in (g.get("knows") or []) or g["id"] in (o.get("knows") or [])]
    shared = defaultdict(int)
    for o in known or others:
        if trait := shared_trait(g, o):
            shared[trait] += 1
    for key in ("work", "college", "city"):
        for (k, value), n in shared.items():
            if k != key:
                continue
            many = n > 1
            if key == "city":
                return [f"sits with {n} guest{'s' if many else ''} also from {value}"]
            if key == "college":
                return [f"sits with {n} guest{'s' if many else ''} from the same college ({value})"]
            if value[:1].isupper():     # "Infosys" is a company, "doctor" is a job
                return [f"sits with {n} colleague{'s' if many else ''} from {value}"]
            return [f"sits with {n} guest{'s' if many else ''} in the same line of work ({value})"]
    if known:
        return [f"sits with {len(known)} {'people' if len(known) > 1 else 'person'} you know"]
    same_age = next((n for (k, _), n in shared.items() if k == "age"), 0)
    family = any(o is not g and o.get("familyId") == g.get("familyId") for o in table)
    return [f"{same_age} guests of your age group at the table"] if same_age > 1 and not family else []
