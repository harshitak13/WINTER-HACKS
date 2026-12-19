"""Solver core (Person C): units, hard rules, nobody alone. No AWS."""
from __future__ import annotations

import copy
import sys
from collections import defaultdict
from pathlib import Path

import pytest

pytest.importorskip("ortools")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "functions"))

from kb.geometry import dist  # noqa: E402
from kb.scoring import kids_unsafe_tables  # noqa: E402
from solver.model import SeatingError  # noqa: E402
from solver.nobody_alone import count_alone  # noqa: E402
from solver.run_local import scores_for  # noqa: E402
from solver.solve import solve  # noqa: E402
from solver.units import build_units, known_people, shares_trait  # noqa: E402


# ---------- small hand-made weddings ----------
def guest(gid, family=None, age=30, **kw):
    return {"id": gid, "name": gid, "familyId": family or f"fam-{gid}", "side": "bride", "age": age, "needs": [],
            "knows": [], "traits": {"city": "Jaipur", "work": None, "college": None, "ageBand": "26-35"},
            "singlesOptIn": False, "vipLock": False, "leaving": "all_night", **kw}


def family(name, n, **kw):
    return [guest(f"{name}{i}", name, **kw) for i in range(n)]


def table(tid, x, y=10, seats=4, **kw):
    return {"id": tid, "x": x, "y": y, "seats": seats, "wheelchairSlots": 0, "locked": False, "buffer": False,
            "singles": False, **kw}


def wedding(*tables, features=()):
    return {"id": "e1", "date": "2026-12-19", "dinnerEnd": "22:00", "venue": {
        "type": "open_lawn", "location": {"lat": 26.9, "lng": 75.8}, "pheraMuhurat": "01:30",
        "tables": list(tables), "features": list(features)}}


def rule(kind, guests, hard=True, **kw):
    return {"id": "r", "kind": kind, "guests": guests, "hard": hard, "weight": 8, "source": "", "confidence": 1, **kw}


def quick(event, guests, rules=(), **kw):
    return solve(event, guests, list(rules), scores_for(event), time_limit=3, **kw)


# ---------- units ----------
def test_family_is_one_unit_with_aggregated_flags():
    event = wedding(table("T1", 5, seats=10))
    [u] = build_units([guest("a", "f", 75, needs=["hearing"], leaving="after_dinner"),
                       guest("b", "f", 5, needs=["asthma", "diet_kids"])], [], event)
    assert (u.size, u.coldPrio, u.quietNeed, u.smokeSensitive) == (2, 3, 1, 1)
    assert u.kids and u.elderly and u.diet == {"kids"} and u.leaveHour == 22.0 and not u.singles


def test_big_family_is_split_and_linked():
    units = build_units(family("f", 12), [], wedding(table("T1", 5, seats=10)))
    assert [u.size for u in units] == [6, 6]
    assert {u.same_family_group for u in units} == {"f"}


def test_family_with_two_wheelchairs_is_split_when_tables_have_one_space():
    units = build_units(family("f", 4, needs=["wheelchair"])[:2] + family("f", 4)[2:], [],
                        wedding(table("T1", 5, seats=10, wheelchairSlots=1)))
    assert sorted(u.wheelchair for u in units) == [1, 1]


def test_hard_together_merges_families_and_same_table_merges_units():
    event = wedding(table("T1", 5, seats=6))
    guests = family("a", 2) + family("b", 2) + family("c", 4)
    assert len(build_units(guests, [rule("together", ["a0", "b0"])], event)) == 2
    assert len(build_units(guests, [rule("same_table", ["a0", "c0"])], event)) == 2
    # 2 + 2 + 4 does not fit a 6-seat table, so this stays a wish
    assert len(build_units(guests, [rule("same_table", ["a0", "b0", "c0"])], event)) == 3


def test_feud_inside_a_family_and_split_pins_break_the_unit():
    event = wedding(table("T1", 5), table("T2", 11))
    assert len(build_units(family("f", 3), [rule("apart", ["f0", "f1"])], event)) == 2
    units = build_units(family("f", 3), [], event, pinned={"f0": "T1", "f1": "T2"})
    assert sorted(u.size for u in units) == [1, 2]


def test_known_people_and_traits():
    a, b, c = guest("a", knows=["b"]), guest("b"), guest("c", knows=["a"], side="groom")
    c["traits"] = {**c["traits"], "city": "Pune", "work": "Infosys"}
    ua, ub, uc = build_units([a, b, c], [])
    assert known_people(ua, ub) == 1 and known_people(ub, ua) == 1     # either direction counts
    assert known_people(ua, uc) == 1 and known_people(ub, uc) == 0
    assert shares_trait(ua, ub)         # same side, same age band
    assert not shares_trait(ua, uc)     # both living in Jaipur would not count either


# ---------- hard rules on small weddings ----------
def test_apart_wheelchair_flame_and_buffer_rules():
    event = wedding(table("T1", 10, wheelchairSlots=1), table("T2", 20), table("T3", 30), table("B", 40, buffer=True),
                    features=[{"id": "A1", "type": "angithi", "x": 20, "y": 12, "kind": "coal"}])
    guests = (family("w", 2, needs=["wheelchair"])[:1] + family("k", 3, age=6) + family("p", 2) + family("q", 2))
    plan = quick(event, guests, [rule("apart", ["p0", "q0"])])
    at = plan["assign"]
    assert at["w0"] == "T1" and at["p0"] != at["q0"] and at["k0"] != "T2" and "B" not in at.values()
    assert plan["metrics"]["feudsSeparated"] == 1 and plan["extraChairs"] == {}


def test_fixed_guests_stay_even_at_a_backup_table():
    event = wedding(table("T1", 10), table("T2", 20), table("B", 30, buffer=True))
    guests = family("a", 2) + family("b", 2)
    plan = quick(event, guests, [rule("fixed_table", ["a0"], tableId="T2")], fixed={"b0": "B", "b1": "B"})
    assert plan["assign"] == {"a0": "T2", "a1": "T2", "b0": "B", "b1": "B"}


def test_vip_table_in_use_takes_nobody_new():
    event = wedding(table("T1", 10, seats=6, locked=True), table("T2", 20, seats=6))
    prev = {"assign": {"v0": "T1", "v1": "T1"}}
    plan = quick(event, family("v", 2, vipLock=True) + family("n", 2), prev_plan=prev)
    assert plan["assign"]["n0"] == "T2" and plan["moved"] == [g for g in ("v0", "v1") if plan["assign"][g] != "T1"]


def test_pieces_of_a_big_family_are_neighbours():
    event = wedding(table("T1", 5), table("T2", 10), table("T3", 40), table("T4", 45))
    plan = quick(event, family("f", 8) + family("g", 4))
    xs = {t["id"]: t["x"] for t in event["venue"]["tables"]}
    used = {xs[plan["assign"][f"f{i}"]] for i in range(8)}
    assert len(used) == 2 and max(used) - min(used) <= 6


def test_extra_chairs_only_when_there_are_too_few():
    event = wedding(table("T1", 10), table("T2", 20))
    assert quick(event, family("a", 4) + family("b", 4))["extraChairs"] == {}
    plan = quick(event, family("a", 4) + family("b", 4) + [guest("c")])
    assert sum(plan["extraChairs"].values()) == 1
    with pytest.raises(SeatingError, match="chairs too few"):
        quick(event, family("a", 4) + family("b", 4) + family("c", 4))


def test_falls_back_to_the_relaxed_model():
    # A 2-table family but no neighbouring tables: only the relaxed model can seat it.
    event = wedding(table("T1", 5), table("T2", 50))
    plan = quick(event, family("f", 8))
    assert plan["relaxed"] is True and len(plan["assign"]) == 8


def test_impossible_wheelchairs_are_explained():
    with pytest.raises(SeatingError, match="Asha"):
        quick(wedding(table("T1", 5)), [guest("a", name="Asha", needs=["wheelchair"])])


def test_soft_same_table_and_prefer_near():
    event = wedding(table("T1", 10), table("T2", 30),
                    features=[{"id": "STG", "type": "stage", "x": 29, "y": 0, "w": 2, "h": 2}])
    plan = quick(event, family("a", 2) + family("b", 2) + family("c", 3), [
        rule("same_table", ["a0", "b0"], hard=False), rule("prefer_near", ["a0"], hard=False, feature="STG")])
    assert plan["assign"]["a0"] == plan["assign"]["b0"] == "T2"


# ---------- the 400-guest sample ----------
@pytest.fixture(scope="module")
def solved(sample_event):
    data = copy.deepcopy(sample_event)
    plan = solve(data["event"], data["guests"], data["rules"], scores_for(data["event"]), time_limit=12)
    return data, plan


@pytest.fixture
def seated(solved):
    data, plan = solved
    at = defaultdict(list)
    for g in data["guests"]:
        at[plan["assign"][g["id"]]].append(g)
    return at


def test_sample_everyone_seated_in_time(solved):
    data, plan = solved
    assert set(plan["assign"]) == {g["id"] for g in data["guests"]}
    assert plan["metrics"]["solveSeconds"] <= 25 and plan["relaxed"] is False


def test_sample_capacity(solved, seated):
    """400 guests, 380 usable chairs: exactly the 20 missing chairs are added, at most one per table."""
    data, plan = solved
    for t in data["event"]["venue"]["tables"]:
        assert len(seated[t["id"]]) <= t["seats"] + plan["extraChairs"].get(t["id"], 0)
        if t["buffer"]:
            assert seated[t["id"]] == []
    assert sum(plan["extraChairs"].values()) == 20 and max(plan["extraChairs"].values()) == 1


def test_sample_no_table_over_capacity_when_seats_suffice(sample_event):
    data = copy.deepcopy(sample_event)
    big_enough = [g for g in data["guests"] if int(g["id"][1:]) <= 365]
    plan = solve(data["event"], big_enough, data["rules"], scores_for(data["event"]), time_limit=10)
    counts = defaultdict(int)
    for t in plan["assign"].values():
        counts[t] += 1
    assert plan["extraChairs"] == {} and max(counts.values()) <= 10


def test_sample_feuds_wheelchairs_flames_singles(solved, seated):
    data, plan = solved
    at, venue = plan["assign"], data["event"]["venue"]
    assert at["g010"] != at["g011"]
    assert plan["metrics"]["feudsSeparated"] == sum(r["kind"] == "apart" for r in data["rules"])
    for t in venue["tables"]:
        here = seated[t["id"]]
        assert sum("wheelchair" in g["needs"] for g in here) <= t["wheelchairSlots"]
        if t["singles"]:
            assert here and all(g["singlesOptIn"] for g in here)
        if t["id"] in kids_unsafe_tables(venue):
            assert not any(g["age"] <= 12 for g in here)


def test_sample_families_together_or_next_door(solved):
    data, plan = solved
    tables = {t["id"]: t for t in data["event"]["venue"]["tables"]}
    fams = defaultdict(list)
    for g in data["guests"]:
        fams[g["familyId"]].append(tables[plan["assign"][g["id"]]])
    for fam, ts in fams.items():
        if len(ts) <= 10:
            assert len({t["id"] for t in ts}) == 1, fam
        assert all(dist(ts[0]["x"], ts[0]["y"], t["x"], t["y"]) <= 6 for t in ts), fam


def test_sample_nobody_alone(solved, seated):
    data, plan = solved
    units = build_units(data["guests"], data["rules"], data["event"])
    assert plan["metrics"]["knowsNobody"] == count_alone(plan["assign"], units) == 0
    rohit = next(g for g in data["guests"] if g["id"] == "g030")
    mates = [g for g in seated[plan["assign"]["g030"]] if g["id"] != "g030"]
    known = [g for g in mates if g["id"] in rohit["knows"] or "g030" in g["knows"]]
    alike = [g for g in mates if g["traits"]["work"] == rohit["traits"]["work"]
             or (g["side"], g["traits"]["ageBand"]) == (rohit["side"], rohit["traits"]["ageBand"])]
    assert len(known) >= 2 or alike


def test_sample_reasons(solved):
    data, plan = solved
    assert all(1 <= len(plan["reasons"][g["id"]]) <= 3 for g in data["guests"])
    assert any("wheelchair space" in r for r in plan["reasons"]["g001"])
