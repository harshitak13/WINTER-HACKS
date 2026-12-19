"""Units: groups of guests the solver seats as one block (Person C). Pure Python, no AWS.

A unit is normally one family. It is split when
* it is bigger than a table, or has more wheelchair users than a table has spaces
  (the pieces share `same_family_group`, which keeps them at neighbouring tables);
* a hard "apart" rule names two of its own members (the second one sits elsewhere);
* its members are pinned to different tables (e.g. after a seat swap);
* late relatives join a family that is already seated and cannot move.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import combinations

from kb.geometry import dist
from kb.models import leaving_to_hour

NEIGHBOUR_M = 6.0       # "the next table"
HOME_CITY = "jaipur"
NO_WORK = {"", "student", "retired", "homemaker", "none"}


@dataclass(eq=False)
class Unit:
    id: str
    guestIds: list[str]
    size: int
    wheelchair: int
    coldPrio: float
    quietNeed: int
    smokeSensitive: int
    kids: bool
    leaveHour: float
    staysForPheras: bool
    elderly: bool
    diet: set[str]
    singles: bool
    vip: bool
    side: str
    ages: list[int]
    guests: list[dict] = field(repr=False)
    families: set[str] = field(default_factory=set)
    same_family_group: str | None = None


# ---------- per-guest facts ----------
def cold_prio(g: dict) -> float:
    age, needs = g.get("age") or 0, set(g.get("needs") or [])
    if age >= 70 or needs & {"infant", "pregnant", "elderly_frail"}:
        return 3
    return 2 if age >= 60 else 0.5


def quiet_need(g: dict) -> int:
    return int((g.get("age") or 0) >= 70 or bool(set(g.get("needs") or []) & {"hearing", "infant"}))


def smoke_sensitive(g: dict) -> int:
    return int(bool(set(g.get("needs") or []) & {"asthma", "infant", "pregnant"}))


def is_elderly(g: dict) -> bool:
    return (g.get("age") or 0) >= 65 or "elderly_frail" in (g.get("needs") or [])


def is_kid(g: dict) -> bool:
    # Age can be missing on a hand-typed guest; only a known age makes someone a kid.
    age = g.get("age")
    return (age is not None and age <= 12) or "infant" in (g.get("needs") or [])


def _leave_hour(g: dict, event: dict | None) -> float:
    try:
        return leaving_to_hour(g.get("leaving") or "all_night", event or {})
    except ValueError:
        return 26.0


# ---------- who knows whom ----------
def _families(u: Unit) -> set[str]:
    return u.families


def known_ids(u: Unit, v: Unit) -> set[str]:
    """People in v known to someone in u (`knows` read in both directions), own family excluded."""
    out = set()
    for b in v.guests:
        for a in u.guests:
            if a.get("familyId") != b.get("familyId") and (
                    b["id"] in (a.get("knows") or []) or a["id"] in (b.get("knows") or [])):
                out.add(b["id"])
                break
    return out


def known_people(u: Unit, v: Unit) -> int:
    return len(known_ids(u, v))


def _norm(value) -> str:
    return str(value or "").strip().lower()


def shared_trait(a: dict, b: dict) -> tuple[str, str] | None:
    """The best thing two guests have in common: ("work" | "college" | "city" | "age", value)."""
    ta, tb = a.get("traits") or {}, b.get("traits") or {}
    for key, ignore in (("work", NO_WORK), ("college", {""}), ("city", {"", HOME_CITY})):
        va = _norm(ta.get(key))
        if va not in ignore and va == _norm(tb.get(key)):
            return key, str(ta[key])
    if a.get("side") == b.get("side") and ta.get("ageBand") and ta["ageBand"] == tb.get("ageBand"):
        return "age", ta["ageBand"]
    return None


def shares_trait(u: Unit, v: Unit) -> bool:
    return any(shared_trait(a, b) for a in u.guests for b in v.guests
               if a.get("familyId") != b.get("familyId"))


# ---------- building ----------
def _make_unit(uid: str, members: list[dict], event: dict | None, group: str | None) -> Unit:
    needs = {n for g in members for n in g.get("needs") or []}
    hours = [_leave_hour(g, event) for g in members]
    return Unit(
        id=uid, guestIds=[g["id"] for g in members], size=len(members),
        wheelchair=sum("wheelchair" in (g.get("needs") or []) for g in members),
        coldPrio=max(map(cold_prio, members)), quietNeed=max(map(quiet_need, members)),
        smokeSensitive=max(map(smoke_sensitive, members)), kids=any(map(is_kid, members)),
        leaveHour=min(hours),
        staysForPheras=any(g.get("leaving") in ("after_pheras", "all_night") for g in members),
        elderly=any(map(is_elderly, members)),
        diet={n[len("diet_"):] for n in needs if n.startswith("diet_")},
        singles=len(members) == 1 and members[0].get("singlesOptIn") is True,
        vip=any(g.get("vipLock") for g in members), side=members[0].get("side") or "",
        ages=[g.get("age") or 0 for g in members], guests=members,
        families={g.get("familyId") or g["id"] for g in members}, same_family_group=group,
    )


def _split(families: list[list[dict]], table_size: int, wheel_slots: int) -> list[list[dict]]:
    """Split a group into table-sized pieces. Whole families stay together when they fit."""
    def wheels(ms):
        return sum("wheelchair" in (g.get("needs") or []) for g in ms)

    def fits(ms):
        return len(ms) <= table_size and wheels(ms) <= max(wheel_slots, 1)

    everyone = [g for fam in families for g in fam]
    if fits(everyone):
        return [everyone]
    pieces: list[list[dict]] = []
    for fam in sorted(families, key=len, reverse=True):
        if fits(fam):
            parts = [fam]
        else:
            n = max(math.ceil(len(fam) / table_size), math.ceil(wheels(fam) / max(wheel_slots, 1)))
            parts = [[] for _ in range(n)]
            # Deal out wheelchair users, then adults, then everyone else, so each piece
            # gets its share and no piece is children only.
            order = sorted(fam, key=lambda g: ("wheelchair" not in (g.get("needs") or []),
                                               not 18 <= (g.get("age") or 0) < 65, g["id"]))
            for i, g in enumerate(order):
                parts[i % n].append(g)
        for part in parts:
            home = next((p for p in pieces if len(families) > 1 and fits(p + part)), None)
            if home is None:
                pieces.append(list(part))
            else:
                home.extend(part)
    return pieces


def _as_seated(families: list[list[dict]], gid: str, seated: dict[str, str], pinned: dict[str, str],
               spot: dict[str, tuple], table_size: int, wheel_slots: int) -> list[tuple[list[dict], str | None]]:
    """Re-planning: people who already share a table stay one unit; late relatives join if they can."""
    by_table: dict[str, list[dict]] = defaultdict(list)
    late: list[list[dict]] = []
    for fam in families:
        for g in fam:
            if g["id"] in seated:
                by_table[seated[g["id"]]].append(g)
        if new := [g for g in fam if g["id"] not in seated]:
            late.append(new)
    parts = sorted(by_table.values(), key=len, reverse=True)
    stuck = any(g["id"] in pinned for p in parts for g in p)
    if late and not stuck:
        # Nobody has sat down yet: keep the family whole when one table can take it.
        joined = _split([parts[0] + [g for new in late for g in new]], table_size, wheel_slots)
        if len(joined) == 1:
            parts, late = [joined[0], *parts[1:]], []
    tables = [spot.get(t) for t in by_table]
    near = all(a and tables[0] and dist(*tables[0], *a) <= NEIGHBOUR_M for a in tables)
    link = gid if near and not stuck and len(parts) + len(late) > 1 else None
    if late:
        parts += _split(late, table_size, wheel_slots)      # linked next door, or drawn there if `stuck`
    return [(p, link) for p in parts]


def build_units(guests: list[dict], rules: list[dict], event: dict | None = None, *,
                pinned: dict[str, str] | None = None, seated: dict[str, str] | None = None) -> list[Unit]:
    """Guests + rules -> units. `event` gives the table size and the meaning of "after_dinner".

    seated: guestId -> table in the previous plan, when re-planning.
    """
    by_id = {g["id"]: g for g in guests}
    tables = [t for t in ((event or {}).get("venue") or {}).get("tables", []) if not t.get("buffer")]
    table_size = max((t["seats"] for t in tables), default=10)
    wheel_slots = max((t.get("wheelchairSlots", 0) for t in tables), default=1)
    pinned = {g: t for g, t in (pinned or {}).items() if g in by_id}
    spot = {t["id"]: (t["x"], t["y"]) for t in ((event or {}).get("venue") or {}).get("tables", [])}

    families: dict[str, list[dict]] = defaultdict(list)
    for g in guests:
        families[g.get("familyId") or g["id"]].append(g)

    # Hard "together" rules merge whole families into one group.
    parent = {f: f for f in families}

    def root(f):
        while parent[f] != f:
            f = parent[f]
        return f

    for r in rules:
        if r["kind"] == "together" and r.get("hard"):
            fams = [by_id[g].get("familyId") or g for g in r.get("guests") or [] if g in by_id]
            if r.get("family") in families:
                fams.append(r["family"])
            for f in fams[1:]:
                parent[root(f)] = root(fams[0])
    groups: dict[str, list[list[dict]]] = defaultdict(list)
    for f, members in families.items():
        groups[root(f)].append(members)

    feuds = {frozenset(r["guests"]) for r in rules
             if r["kind"] == "apart" and r.get("hard") and len(set(r["guests"])) == 2}

    def has_feud(ms) -> bool:
        ids = {g["id"] for g in ms}
        return any(f <= ids for f in feuds)

    pieces: list[tuple[list[dict], str | None]] = []
    for gid, fams in groups.items():
        # Feuding members of the same group: the later one leaves and sits on their own.
        out_ids: set[str] = set()
        for a, b in combinations([g["id"] for fam in fams for g in fam], 2):
            if frozenset((a, b)) in feuds and a not in out_ids and b not in out_ids:
                out_ids.add(b)
        rest = [[g for g in fam if g["id"] not in out_ids] for fam in fams]
        rest = [fam for fam in rest if fam]
        pieces += [([by_id[g]], None) for g in sorted(out_ids)]
        if not rest:
            continue
        if seated and any(g["id"] in seated for fam in rest for g in fam):
            pieces += _as_seated(rest, gid, seated, pinned, spot, table_size, wheel_slots)
            continue
        parts = _split(rest, table_size, wheel_slots)
        # The link is per group, so pieces of one family stay close to each other.
        pieces += [(p, gid if len(parts) > 1 else None) for p in parts]

    # Hard "same_table" rules merge pieces when the result still fits one table.
    for r in rules:
        if r["kind"] != "same_table" or not r.get("hard"):
            continue
        ids = {g for g in r["guests"] if g in by_id}
        hit = [p for p in pieces if ids & {g["id"] for g in p[0]}]
        merged = [g for p in hit for g in p[0]]
        wheels = sum("wheelchair" in (g.get("needs") or []) for g in merged)
        if len(hit) > 1 and len(merged) <= table_size and wheels <= max(wheel_slots, 1) and not has_feud(merged):
            links = [p[1] for p in hit if p[1]]
            pieces = [p for p in pieces if p not in hit] + [(merged, links[0] if links else None)]

    # Members pinned to different tables cannot stay in one unit.
    final: list[tuple[list[dict], str | None]] = []
    for members, link in pieces:
        spots = defaultdict(list)
        for g in members:
            spots[pinned.get(g["id"])].append(g)
        if len([t for t in spots if t]) > 1:
            free = spots.pop(None, [])
            biggest = max(spots, key=lambda t: len(spots[t]))
            spots[biggest] += free
            final += [(ms, None) for ms in spots.values()]
        else:
            final.append((members, link))

    return [_make_unit(f"u{i:03d}", ms, event, link) for i, (ms, link) in enumerate(final, 1)]
