"""Re-planning with few moves, feuds out of sight, the singles table (Person C). No AWS."""
from __future__ import annotations

import copy
import sys
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("ortools")
sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "functions"), str(Path(__file__).resolve().parent)]

from kb.geometry import tables_see  # noqa: E402
from solver.run_local import scores_for  # noqa: E402
from solver.solve import solve  # noqa: E402
from test_solver_core import family, guest, quick, rule, table, wedding  # noqa: E402

STAGE = {"id": "STG", "type": "stage", "x": 14, "y": 0, "w": 2, "h": 20}


def late_family(sample, n=6):
    base = next(g for g in sample["guests"] if g["id"] == "g020")
    return [{**base, "id": f"g{401 + i}", "name": f"Late {i}", "familyId": "late-1", "age": 30 + i, "needs": [],
             "knows": [], "tableId": None} for i in range(n)]


# ---------- small weddings ----------
def test_nobody_moves_without_a_reason():
    event = wedding(table("T1", 10), table("T2", 20), table("T3", 30),
                    features=[{"id": "H1", "type": "heater", "x": 30, "y": 11, "kind": "electric"}])
    guests = family("a", 3, age=75) + family("b", 3)
    prev = {"assign": {g["id"]: "T1" if g["id"][0] == "a" else "T3" for g in guests}}
    plan = quick(event, guests, prev_plan=prev)     # the elders would love T3, but it is not worth a move
    assert plan["moved"] == [] and plan["assign"] == prev["assign"]


def test_moves_the_smaller_group():
    event = wedding(table("T1", 10, seats=6), table("T2", 20, seats=6))
    old = family("a", 4) + family("b", 2) + family("c", 3)
    prev = {"assign": {g["id"]: "T2" if g["id"][0] == "c" else "T1" for g in old}}
    # Two more relatives of "a" need the chairs of "b".
    plan = quick(event, old + [guest("a8", "a"), guest("a9", "a")], prev_plan=prev)
    assert plan["moved"] == ["b0", "b1"] and {plan["assign"][g] for g in ("a0", "a8", "a9")} == {"T1"}


def test_late_relatives_of_a_seated_family():
    event = wedding(table("T1", 10), table("T2", 15), table("T3", 40))
    old = family("a", 4) + family("b", 2)
    prev = {"assign": {g["id"]: "T1" if g["id"][0] == "a" else "T3" for g in old}}
    fixed = {f"a{i}": "T1" for i in range(4)}
    plan = quick(event, old + [guest(g, "a") for g in ("a7", "a8", "a9")], prev_plan=prev, fixed=fixed)
    # T1 is full of people who already sit there: the cousins go next door, not on extra chairs.
    assert {plan["assign"][g] for g in ("a7", "a8", "a9")} == {"T2"} and plan["extraChairs"] == {} and plan["moved"] == []


def test_out_of_sight_behind_the_stage():
    event = wedding(table("T1", 5), table("T2", 10), table("T3", 22), features=[STAGE])
    guests = family("a", 3) + family("b", 3)
    feud = rule("apart", ["a0", "b0"], outOfSight=True)
    plan = quick(event, guests, [feud])
    assert "T3" in (plan["assign"]["a0"], plan["assign"]["b0"]) and plan["metrics"]["feudsSeparated"] == 1
    assert "out of sight of a feuding relative" in plan["reasons"]["a0"]
    assert "out of sight of a feuding relative" not in plan["reasons"]["a1"]


def test_impossible_sight_rule_becomes_a_wish_but_tables_stay_apart():
    event = wedding(table("T1", 5), table("T2", 10))
    plan = quick(event, family("a", 3) + family("b", 3), [rule("apart", ["a0", "b0"], outOfSight=True)])
    assert plan["relaxed"] and plan["assign"]["a0"] != plan["assign"]["b0"]
    assert plan["metrics"]["feudsSeparated"] == 0       # honest: they can still see each other


def singles(n, side, start_age=25):
    return [guest(f"{side[0]}{i}", side=side, age=start_age + i, singlesOptIn=True) for i in range(n)]


def test_singles_table_is_mixed_or_empty():
    event = wedding(table("T1", 10, seats=10), table("S", 20, seats=6, singles=True))
    at = quick(event, singles(4, "bride") + singles(4, "groom") + family("f", 2))["assign"]
    sides = Counter(g[0] for g, t in at.items() if t == "S")
    assert sides["b"] and sides["g"] and sum(sides.values()) >= 4 and abs(sides["b"] - sides["g"]) <= 2
    assert at["f0"] == "T1"
    at = quick(event, singles(1, "bride") + singles(2, "groom") + family("f", 2))["assign"]
    assert "S" not in at.values()       # three people is not a singles table


def test_swapped_relative_is_not_pulled_back():
    event = wedding(table("T1", 10), table("T2", 60))
    guests = family("a", 3) + family("b", 3)
    prev = {"assign": {g["id"]: "T1" if g["id"][0] == "a" else "T2" for g in guests} | {"a2": "T2", "b2": "T1"}}
    assert quick(event, guests, prev_plan=prev)["moved"] == []


# ---------- the 400-guest sample ----------
@pytest.fixture(scope="module")
def first(sample_event):
    data = copy.deepcopy(sample_event)
    data["scores"] = scores_for(data["event"])
    return data, solve(data["event"], data["guests"], data["rules"], data["scores"], time_limit=10)


def test_sample_feuds_cannot_see_each_other(first):
    data, plan = first
    venue = data["event"]["venue"]
    tables = {t["id"]: t for t in venue["tables"]}
    feuds = [r["guests"] for r in data["rules"] if r["kind"] == "apart"]
    assert ["g010", "g011"] in feuds and plan["relaxed"] is False
    for a, b in feuds:
        assert not tables_see(tables[plan["assign"][a]], tables[plan["assign"][b]], venue), (a, b)
    assert plan["metrics"]["feudsSeparated"] == len(feuds)


def test_sample_singles_table(first):
    data, plan = first
    here = [g for g in data["guests"] if plan["assign"][g["id"]] == "T07"]
    assert len(here) >= 4 and all(g["singlesOptIn"] for g in here)
    assert {g["side"] for g in here} == {"bride", "groom"}


@pytest.mark.parametrize("arrived", [False, True])
def test_sample_late_family_moves_at_most_ten(first, arrived):
    data, plan = first
    seated_early = [g["id"] for g in data["guests"][:150]]
    vips = [g["id"] for g in data["guests"] if g["vipLock"]]
    fixed = {g: plan["assign"][g] for g in vips + (seated_early if arrived else [])}
    again = solve(data["event"], data["guests"] + late_family(data), data["rules"], data["scores"],
                  prev_plan=plan, fixed=fixed, time_limit=10)
    assert len(again["moved"]) <= 10 and not set(again["moved"]) & set(fixed)
    assert len({again["assign"][f"g{401 + i}"] for i in range(6)}) == 1
    assert len(again["assign"]) == 406 and again["relaxed"] is False and again["metrics"]["knowsNobody"] == 0


def test_sample_replan_without_changes_moves_nobody(first):
    data, plan = first
    again = solve(data["event"], data["guests"], data["rules"], data["scores"], prev_plan=plan, time_limit=10)
    assert again["moved"] == []
