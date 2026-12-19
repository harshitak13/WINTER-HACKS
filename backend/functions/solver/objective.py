"""What makes a plan good: warm elders, quiet babies, clean air, short walks (Person C)."""
from __future__ import annotations

import math

from kb.geometry import feature_distance
from solver.model import Vars
from solver.nobody_alone import add_nobody_alone
from solver.units import Unit

SCALE = 100
W_WARM, W_QUIET, W_SMOKE = 10, 8, 15
W_EXIT, W_MANDAP, W_WASHROOM, W_DIET = 4, 4, 3, 2
W_EXTRA_CHAIR, W_VIP_TABLE, W_SINGLES_TABLE = 20, 6, 10
EARLY_LEAVER = 22.5
MAIN_HOUR = 22


def hour_scores(scores_by_hour: dict, hour: float) -> dict[str, dict]:
    """tableId -> TableScore at the nearest hour we have. Accepts int or string hours."""
    by_hour = {int(h): s for h, s in scores_by_hour.items() if s}
    best = min(by_hour, key=lambda h: abs(h - int(hour)))
    return by_hour[best].get("tables", by_hour[best])


def unit_hour(u: Unit) -> int:
    return int(min(u.leaveHour, MAIN_HOUR))


def _norm(values: dict[str, float]) -> dict[str, float]:
    lo, hi = min(values.values()), max(values.values())
    return {k: (v - lo) / (hi - lo) if hi > lo else 0.0 for k, v in values.items()}


def _distances(tables: list[dict], features: list[dict]) -> dict[str, float] | None:
    """tableId -> distance to the nearest of `features`, scaled 0..1. None if there are none."""
    if not features:
        return None
    return _norm({t["id"]: min(feature_distance(t["x"], t["y"], f) for f in features) for t in tables})


def add_objective(model, v: Vars, units: list[Unit], tables: list[dict], scores: dict,
                  venue: dict, rules: list[dict], *, relaxed: bool = False, extra_terms: list = ()) -> None:
    """`extra_terms`: (weight, var) pairs from other modules, e.g. re-planning."""
    feats = venue.get("features", [])
    by_feature = {f["id"]: f for f in feats}

    def of_type(kind, keep=lambda f: True):
        return _distances(tables, [f for f in feats if f["type"] == kind and keep(f)])

    exit_d = of_type("gate", lambda f: f.get("open", True))
    mandap_d, washroom_d = of_type("mandap"), of_type("washroom")
    counter_d = {d: of_type("buffet", lambda f, d=d: d in (f.get("counters") or [])) for d in ("jain", "kids")}
    weather = {}
    for h in {unit_hour(u) for u in units}:
        at = hour_scores(scores, h)
        weather[h] = (_norm({t["id"]: at[t["id"]]["warmth"] for t in tables}),
                      _norm({t["id"]: at[t["id"]]["noise"] for t in tables}),
                      {t["id"]: at[t["id"]]["smoke"] for t in tables})

    # prefer_near / prefer_far (treated as strong wishes even when marked hard)
    wishes: dict[str, list] = {}
    if not relaxed:
        for r in rules:
            if r["kind"] not in ("prefer_near", "prefer_far") or r.get("feature") not in by_feature:
                continue
            d = _distances(tables, [by_feature[r["feature"]]])
            sign = -1 if r["kind"] == "prefer_near" else 1
            weight = sign * r.get("weight", 5) * (3 if r.get("hard") else 1)
            for uid in {v.unit_of[g].id for g in r["guests"] if g in v.unit_of}:
                wishes.setdefault(uid, []).append((weight, d))

    terms = []
    for u in units:
        warm, noise, smoke = weather[unit_hour(u)]
        for t in tables:
            tid = t["id"]
            if (u.id, tid) not in v.x:
                continue
            c = (W_WARM * u.coldPrio * warm[tid] - W_QUIET * u.quietNeed * noise[tid]
                 - W_SMOKE * u.smokeSensitive * smoke[tid])
            if u.leaveHour <= EARLY_LEAVER and exit_d:
                c -= W_EXIT * exit_d[tid]
            if u.staysForPheras and mandap_d:
                c -= W_MANDAP * mandap_d[tid]
            if u.elderly and washroom_d:
                c -= W_WASHROOM * washroom_d[tid]
            for diet in u.diet:
                if counter_d.get(diet):
                    c -= W_DIET * counter_d[diet][tid]
            if t.get("locked"):
                c += W_VIP_TABLE if u.vip else -W_VIP_TABLE
            if t.get("singles"):
                c += W_SINGLES_TABLE
            c += sum(w * d[tid] for w, d in wishes.get(u.id, []))
            terms.append((c, v.x[u.id, tid]))

    terms += [(-W_EXTRA_CHAIR, e) for e in v.extra.values()]
    terms += [(-w, p) for w, p in v.penalties]
    terms += list(extra_terms)
    if not relaxed:
        terms += add_nobody_alone(model, v)
        terms += _soft_pairs(model, v, rules)
    model.Maximize(sum(math.floor(w * SCALE + 0.5) * var for w, var in terms))


def _soft_pairs(model, v: Vars, rules: list[dict]) -> list:
    """Wishes about who shares a table, including hard ones that could not be merged into a unit."""
    terms = []
    for n, r in enumerate(rules):
        kind = r["kind"]
        if kind not in ("apart", "same_table", "together") or (kind == "apart" and r.get("hard")):
            continue
        weight = r.get("weight", 5)
        us = list({v.unit_of[g].id: v.unit_of[g] for g in r["guests"] if g in v.unit_of}.values())
        if kind != "apart":
            weight *= 3 if r.get("hard") else 1
        for i, b in enumerate(us[1:], 1):
            a = us[0]
            shared = [t for t in v.allowed(a.id) if (b.id, t) in v.x]
            if kind == "apart":
                both = model.NewBoolVar(f"clash_{n}_{i}")
                for t in shared:
                    model.Add(v.x[a.id, t] + v.x[b.id, t] - 1 <= both)
                terms.append((-weight, both))
            else:
                for t in shared:
                    y = model.NewBoolVar(f"pair_{n}_{i}_{t}")
                    model.AddImplication(y, v.x[a.id, t])
                    model.AddImplication(y, v.x[b.id, t])
                    terms.append((weight, y))
    return terms
