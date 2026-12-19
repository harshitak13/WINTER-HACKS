"""Nobody alone (Person C).

A small unit (1-2 people) is fine at a table with at least 2 people it knows from other
families, or at least 1 person it has something in common with (or more of its own family). Bigger families are their
own company.
"""
from __future__ import annotations

from collections import defaultdict

from solver.model import Vars
from solver.units import Unit, known_people, shares_trait

SMALL = 2
KNOWN_NEEDED = 2
W_ALONE = 50
W_KNOWS = 3     # a nudge: real friends beat "same age, same side"


def needs_company(u: Unit) -> bool:
    return u.size <= SMALL


def _is_company(u: Unit, o: Unit) -> bool:
    return bool(u.families & o.families) or shares_trait(u, o)


def add_nobody_alone(model, v: Vars) -> list:
    """Adds the constraints; returns the objective terms as (weight, var)."""
    terms = []
    for u in v.units:
        if not needs_company(u) or u.id in v.pins:
            continue
        others = [o for o in v.units if o is not u]
        known = {o.id: n for o in others if (n := known_people(u, o))}
        trait = [o.id for o in others if _is_company(u, o)]
        alone = model.NewBoolVar(f"alone_{u.id}")
        v.alone[u.id] = alone
        terms.append((-W_ALONE * u.size, alone))
        for t in v.allowed(u.id):
            here = v.x[u.id, t]
            options = [alone]
            friends = {o: n for o, n in known.items() if (o, t) in v.x}
            if sum(friends.values()) >= KNOWN_NEEDED:
                k = model.NewBoolVar(f"k_{u.id}_{t}")
                model.Add(sum(n * v.x[o, t] for o, n in friends.items()) >= KNOWN_NEEDED * k)
                model.AddImplication(k, here)
                terms.append((W_KNOWS, k))
                options.append(k)
            alike = [v.x[o, t] for o in trait if (o, t) in v.x]
            if alike:
                mm = model.NewBoolVar(f"m_{u.id}_{t}")
                model.AddBoolOr(alike).OnlyEnforceIf(mm)
                options.append(mm)
            model.AddBoolOr(options).OnlyEnforceIf(here)
    return terms


def alone_units(assign: dict[str, str], units: list[Unit]) -> list[Unit]:
    """Units that really are alone in a finished plan (read from the seats, not the model)."""
    at = defaultdict(list)
    for u in units:
        at[assign.get(u.guestIds[0])].append(u)
    out = []
    for u in filter(needs_company, units):
        mates = [o for o in at[assign.get(u.guestIds[0])] if o is not u]
        if sum(known_people(u, o) for o in mates) < KNOWN_NEEDED and not any(_is_company(u, o) for o in mates):
            out.append(u)
    return out


def count_alone(assign: dict[str, str], units: list[Unit]) -> int:
    """How many guests know nobody at their table."""
    return sum(u.size for u in alone_units(assign, units))
