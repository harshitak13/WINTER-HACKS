"""Live fixes, swaps and standby offers (Person C). moto DynamoDB; no real AWS."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "functions"))

from kb import clients, db, scoring, weather  # noqa: E402
from kb.http import HttpError  # noqa: E402
from kb.seating import fixes as fx  # noqa: E402
from kb.seating import live, standby  # noqa: E402
from kb.seating.facts import SeatRules, cold_prio  # noqa: E402
from kb.seating.fixes import apply_fix, reply_swap, suggest_fixes  # noqa: E402

E = "e1"


def guest(gid, table, age=30, **kw):
    return {"id": gid, "token": f"tok-{gid}", "eventId": E, "name": gid.upper(), "nameHi": gid, "familyId": f"f-{gid}",
            "side": "bride", "age": age, "needs": [], "knows": [], "singlesOptIn": False, "vipLock": False,
            "rsvp": "yes", "status": "arrived", "tableId": table, "leaving": "all_night",
            "traits": {"city": None, "work": None, "college": None, "ageBand": "26-35"}, **kw}


def make_event(features=(), **tables):
    """C is cold and loud, W is warm (heater) and quiet, N is the neighbour of C."""
    spots = {"C": (10, 10), "N": (15, 10), "W": (30, 10)}
    return {
        "id": E, "ownerSub": "user-1", "date": "2026-12-19", "dinnerEnd": "22:00", "planVersion": 1, "planVersionCounter": 1, "demoMode": True,
        "pendingChanges": 0, "createdAt": "x", "venue": {
            "name": "v", "type": "open_lawn", "size": {"w": 60, "h": 40}, "pheraMuhurat": "01:30",
            "location": {"lat": 26.9, "lng": 75.8, "city": "Jaipur"},
            "tables": [{"id": t, "x": x, "y": y, "seats": 10, "wheelchairSlots": 0, "locked": False, "buffer": False,
                        "singles": False, **tables.get(t, {})} for t, (x, y) in spots.items()],
            "features": [{"id": "H9", "type": "heater", "x": 30, "y": 10.5, "kind": "electric", "portable": False},
                         {"id": "DJ", "type": "dj_speaker", "x": 10, "y": 2, "db": 105}, *copy.deepcopy(list(features))]}}


def scores(event, hour=22):
    return scoring.compute(event["venue"], weather.fallback_night(), hour)


def plan_of(guests):
    return {"version": 1, "status": "done", "mode": "full", "assign": {g["id"]: g["tableId"] for g in guests if g["tableId"]},
            "moved": [], "reasons": {}, "explanations": {g["id"]: "old" for g in guests}, "metrics": {}, "relaxed": False,
            "createdAt": "2026-12-19T20:00:00+05:30"}


def suggest(event, guests, rules=(), token=None, **counts):
    return suggest_fixes(event, guests, plan_of(guests), scores(event), "C",
                         {"cold": 0, "loud": 0, "access": 0, **counts}, token, rules=list(rules))


def kinds(fixes):
    return [f["kind"] for f in fixes]


def swap_of(fixes):
    return next((f["params"] for f in fixes if f["kind"] == "swap"), None)


NEAR_HEATER = {"id": "H1", "type": "heater", "x": 10, "y": 13.5, "kind": "electric", "portable": True}
APART = {"id": "r", "kind": "apart", "hard": True, "weight": 10, "source": "", "confidence": 1}


# ---------- cold ----------
def test_cold_fixes_easiest_first():
    event = make_event([NEAR_HEATER])
    guests = [guest("dadi", "C", 80), guest("b", "C"), guest("young", "W")]
    out = suggest(event, guests, cold=3)
    assert kinds(out) == ["shawls", "heater_move", "swap"] and [f["effort"] for f in out] == [1, 2, 3]
    assert out[0]["text"] == "Send 2 shawls to C" and all(f["textHi"] for f in out)
    assert swap_of(out) == {"a": "dadi", "b": "young", "fromTable": "C", "toTable": "W"} and out[2]["needsConsent"]
    assert suggest(event, guests, cold=2) == []


def test_heater_move_warms_the_table_and_spares_the_others():
    event = make_event([NEAR_HEATER])
    guests = [guest("dadi", "C", 80), guest("n", "N"), guest("w", "W")]
    p = next(f for f in suggest(event, guests, cold=5) if f["kind"] == "heater_move")["params"]
    before = scores(event)["tables"]
    h = event["venue"]["features"][-1]
    h["x"], h["y"] = h["x"] + p["dx"], h["y"] + p["dy"]
    after = scores(event)["tables"]
    assert after["C"]["warmth"] - before["C"]["warmth"] >= 1.4 and p["dy"] < 0
    assert all(after[t]["warmth"] - before[t]["warmth"] >= -1.1 for t in after)


def test_heater_is_not_taken_from_another_table():
    # The only heater that could help C is the one N needs.
    event = make_event([{**NEAR_HEATER, "x": 15, "y": 11.5}])
    guests = [guest("dadi", "C", 80), guest("nani", "N", 85)]
    assert "heater_move" not in kinds(suggest(event, guests, cold=3))


@pytest.mark.parametrize("change", [
    {"rules": [{**APART, "guests": ["dadi", "enemy"]}]},                    # enemy sits at the warm table
    {"dadi": {"familyId": "big"}, "son": {"familyId": "big"}},              # family stays here, W is far away
    {"dadi": {"needs": ["wheelchair"]}},                                    # W has no wheelchair space
    {"young": {"vipLock": True}}, {"young": {"needs": ["asthma"]}}, {"young": {"age": 15}},
    {"rules": [{**APART, "kind": "fixed_table", "guests": ["young"], "tableId": "W"}]},
])
def test_swap_never_breaks_a_hard_rule(change):
    guests = [guest("dadi", "C", 80), guest("son", "C"), guest("young", "W"), guest("enemy", "W", 65)]
    for g in guests:
        g.update(change.get(g["id"], {}))
    assert swap_of(suggest(make_event(), guests, change.get("rules", ()), cold=3)) is None


def test_swap_keeps_feuds_out_of_sight():
    guests = [guest("dadi", "C", 80), guest("young", "W"), guest("enemy", "N", 65)]
    rule = {**APART, "guests": ["dadi", "enemy"]}
    assert swap_of(suggest(make_event(), guests, [rule], cold=3))           # a different table is enough...
    assert not swap_of(suggest(make_event(), guests, [{**rule, "outOfSight": True}], cold=3))   # ...unless they can see


def test_sample_swaps_are_always_legal(sample_event):
    """Every table of a full, real plan: whatever swap comes out keeps every must-have rule."""
    pytest.importorskip("ortools")
    from solver.run_local import scores_for
    from solver.solve import solve
    data = copy.deepcopy(sample_event)
    event, guests, rules = data["event"], data["guests"], data["rules"]
    by_hour = scores_for(event)
    plan = solve(event, guests, rules, by_hour, time_limit=6)
    for g in guests:
        g.update(tableId=plan["assign"][g["id"]], status="arrived")
    check, found = SeatRules(event, guests, rules), 0
    for t in event["venue"]["tables"]:
        for f in suggest_fixes(event, guests, plan, by_hour[22], t["id"], {"cold": 4, "loud": 4, "access": 0}, rules=rules):
            if f["kind"] == "swap":
                p, found = f["params"], found + 1
                assert check.allows(plan["assign"], {p["a"]: p["toTable"], p["b"]: p["fromTable"]})
                fams = {g["id"]: g["familyId"] for g in guests}
                after = {**plan["assign"], p["a"]: p["toTable"], p["b"]: p["fromTable"]}
                assert after["g010"] != after["g011"] and fams[p["a"]] != fams[p["b"]]
    assert found >= 1


# ---------- loud and access ----------
def test_loud_swaps_or_replans():
    guests = [guest("dadi", "C", 80), guest("young", "W")]
    [f] = suggest(make_event(), guests, loud=3)
    assert (f["kind"], f["effort"], f["params"]["a"]) == ("swap", 2, "dadi")
    [f] = suggest(make_event(), guests[:1], loud=3)     # nobody to swap with
    assert f["kind"] == "replan_guest" and f["effort"] == 3
    assert f["params"]["guestId"] == "dadi" and "W" not in f["params"]["avoidTables"] and "C" in f["params"]["avoidTables"]


def test_access_with_a_free_space():
    event = make_event(C={"wheelchairSlots": 1})
    guests = [guest("uncle", "C", 60)]
    assert kinds(suggest(event, guests, token="tok-uncle", access=1)) == ["chair", "wheelchair_space"]


def test_access_without_a_space_offers_another_table():
    event = make_event(W={"wheelchairSlots": 1})
    guests = [guest("uncle", "C", 60)]
    out = suggest(event, guests, token="tok-uncle", access=1)
    assert kinds(out) == ["chair", "replan_guest"] and out[1]["params"]["guestId"] == "uncle"
    assert kinds(suggest(event, guests, token=None, access=1)) == ["chair"]     # we don't know who asked
    taken = guests + [guest("w", "W", needs=["wheelchair"])]
    assert kinds(suggest(event, taken, token="tok-uncle", access=1)) == ["chair"]   # no space anywhere


# ---------- applying ----------
class FakeSfn:
    def __init__(self):
        self.runs = []

    def start_execution(self, **kw):
        self.runs.append(json.loads(kw["input"]))
        return {"executionArn": "arn:run"}


@pytest.fixture
def night(ddb, monkeypatch):
    """A saved wedding with an open alert at C. Returns a namespace of helpers."""
    sfn, sent = FakeSfn(), []
    monkeypatch.setattr(clients, "sfn", lambda: sfn)
    monkeypatch.setattr(weather, "hourly", lambda *a, **k: weather.fallback_night())
    monkeypatch.setenv("REPLAN_SM_ARN", "arn:replan")
    for module in (fx, standby):
        monkeypatch.setattr(module, "notify", lambda g, kind, **kw: sent.append((g["id"], kind)))

    class Night:
        runs, messages = sfn.runs, sent

        def save(self, event, guests, fixes=()):
            db.put_event(event)
            db.put_guests(guests)
            db.put_plan(E, plan_of(guests))
            db.put_item(f"EVENT#{E}", "ALERT#C", {"tableId": "C", "counts": {"cold": 3, "loud": 0, "access": 0},
                                                  "fixes": list(fixes), "status": "open", "updatedAt": "x"})

        def alert(self):
            return db.get_item(f"EVENT#{E}", "ALERT#C")["status"]

        def seat(self, g):
            assert db.get_guest(E, g)["tableId"] == db.get_plan(E, 1)["assign"].get(g)     # never out of step
            return db.get_guest(E, g)["tableId"]
    return Night()


def test_apply_heater_move_changes_venue_and_scores_once(night):
    event, guests = make_event([NEAR_HEATER]), [guest("dadi", "C", 80)]
    fix = next(f for f in suggest(event, guests, cold=3) if f["kind"] == "heater_move")
    night.save(event, guests, [fix])
    db.put_scores(E, scores(event))
    assert apply_fix(E, "C", fix) == {"ok": True}
    moved = db.get_event(E)["venue"]["features"][-1]
    assert (moved["x"], moved["y"]) == (10 + fix["params"]["dx"], 13.5 + fix["params"]["dy"])
    assert db.get_scores(E, 22) is None and night.alert() == "resolved"
    with pytest.raises(HttpError) as err:       # a double click must not push it further
        apply_fix(E, "C", fix)
    assert err.value.status == 409 and db.get_event(E)["venue"]["features"][-1]["y"] == moved["y"]


def ask_swap(night):
    event, guests = make_event(), [guest("dadi", "C", 80), guest("young", "W")]
    fix = next(f for f in suggest(event, guests, cold=3) if f["kind"] == "swap")
    night.save(event, guests, [fix])
    swap = apply_fix(E, "C", fix)["swap"]
    assert apply_fix(E, "C", fix)["swap"]["id"] == swap["id"]       # asking twice is asking once
    assert night.messages == [("young", "swap")] and night.alert() == "open"
    return swap


def test_swap_needs_the_other_guests_yes(night):
    swap = ask_swap(night)
    with pytest.raises(HttpError) as err:
        reply_swap(swap["id"], "tok-dadi", True)
    assert err.value.status == 403 and night.seat("dadi") == "C"
    assert reply_swap(swap["id"], "tok-young", True) == "accepted"
    assert (night.seat("dadi"), night.seat("young")) == ("W", "C")
    assert night.alert() == "resolved" and ("dadi", "moved") in night.messages
    plan = db.get_plan(E, 1)
    assert "dadi" not in plan["explanations"] and plan["reasons"]["dadi"]
    assert reply_swap(swap["id"], "tok-young", False) == "accepted" and night.seat("dadi") == "W"


def test_swap_declined_or_outdated(night):
    swap = ask_swap(night)
    assert reply_swap(swap["id"], "tok-young", False) == "declined"
    assert night.seat("dadi") == "C" and night.alert() == "open"
    night.messages.clear()
    swap = ask_swap(night)
    db.update_guest(E, "dadi", tableId="N")
    with pytest.raises(HttpError) as err:
        reply_swap(swap["id"], "tok-young", True)
    assert err.value.status == 409 and db.get_guest(E, "young")["tableId"] == "W"


def test_wheelchair_request_replans_even_an_arrived_family(night, load_app, monkeypatch):
    pytest.importorskip("ortools")
    monkeypatch.setenv("SOLVE_SECONDS", "3")
    event = make_event(W={"wheelchairSlots": 1})
    guests = [guest("uncle", "C", 60, familyId="u"), guest("aunt", "C", 58, familyId="u"), guest("x", "N"), guest("y", "C")]
    fix = suggest(event, guests, token="tok-uncle", access=1)[1]
    night.save(event, guests, [fix])
    assert apply_fix(E, "C", fix)["executionArn"] == "arn:run" and night.alert() == "resolved"
    assert "wheelchair" in db.get_guest(E, "uncle")["needs"]
    # The state machine passes its whole input to the solver.
    machine = json.loads((BACKEND / "statemachines" / "replan.asl.json").read_text(encoding="utf-8"))
    assert machine["States"]["Solve"]["Parameters"]["Payload.$"] == "$"
    [run] = night.runs
    assert run["planVersion"] == 2
    load_app("solver").lambda_handler(run)
    seats = {g["id"]: g["tableId"] for g in db.list_guests(E)}
    assert seats == {"uncle": "W", "aunt": "W", "x": "N", "y": "C"}     # nobody else is disturbed


# ---------- standby ----------
def standby_night(night):
    guests = [guest("dadi", "C", 80), guest("nana", "C", 75), guest("teen", "C", 15), guest("young", "C"),
              guest("late", "C", 90, status="expected"), guest("walkin", None, 40),
              *[guest(f"w{i}", "W") for i in range(9)]]
    night.save(make_event(), guests)
    return standby.offer_released_seat(E, "W", 1)


def test_offer_goes_to_people_it_helps(night):
    offer = standby_night(night)
    assert offer["offeredTo"] == ["dadi", "nana", "walkin"] and offer["acceptedBy"] is None
    assert night.messages == [(g, "offer") for g in offer["offeredTo"]]
    assert cold_prio({"age": 80}) == 3
    assert standby.offer_released_seat(E, "C", 1)["offeredTo"] == ["walkin"]     # only better than nothing


def test_first_to_accept_wins(night):
    offer = standby_night(night)
    assert standby.accept_offer(offer["id"], "tok-young") == (False, None)      # was not asked
    assert standby.accept_offer(offer["id"], "tok-nana") == (True, "W")
    assert standby.accept_offer(offer["id"], "tok-dadi") == (False, None)
    assert standby.accept_offer(offer["id"], "tok-nana") == (True, "W")         # tapping twice is fine
    assert night.seat("nana") == "W" and night.seat("dadi") == "C"


def test_two_accepts_at_the_same_moment(night, monkeypatch):
    """Both read the offer as free; the conditional write lets only one through."""
    offer = standby_night(night)
    stale = db.query_gsi1(f"OFFER#{offer['id']}")
    real = db.query_gsi1
    monkeypatch.setattr(db, "query_gsi1", lambda pk: copy.deepcopy(stale) if pk.startswith("OFFER#") else real(pk))
    results = [standby.accept_offer(offer["id"], t) for t in ("tok-dadi", "tok-nana")]
    assert results == [(True, "W"), (False, None)] and night.seat("nana") == "C"


def test_expired_or_filled_offers_are_refused(night):
    offer = standby_night(night)
    key = (f"EVENT#{E}", f"OFFER#{offer['id']}")
    db.update_item(*key, expiresAt="2020-01-01T00:00:00+05:30")
    assert standby.accept_offer(offer["id"], "tok-dadi") == (False, None)
    db.update_item(*key, expiresAt="2099-01-01T00:00:00+05:30")
    db.update_guest(E, "young", tableId="W")        # tenth person at a ten-seat table
    assert standby.accept_offer(offer["id"], "tok-dadi") == (False, None)


@pytest.mark.parametrize("hour,expected", [(14, 18), (18, 18), (23, 23), (0, 24), (2, 26), (4, 26), (7, 18)])
def test_current_hour(monkeypatch, hour, expected):
    class Clock(live.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 19, hour, 30, tzinfo=tz)
    monkeypatch.setattr(live, "datetime", Clock)
    assert live.current_hour() == expected


# ---------- API ----------
def test_api(night, load_app, make_api_event):
    app = load_app("fixes_api")

    def call(route, params, body=None, sub="user-1"):
        resp = app.lambda_handler(make_api_event(route, path_params=params, body=body, sub=sub), None)
        return resp["statusCode"], json.loads(resp["body"])
    event, guests = make_event(), [guest("dadi", "C", 80), guest("young", "W")]
    night.save(event, guests, suggest(event, guests, cold=3))

    status, out = call("GET /events/{e}/alerts", {"e": E})
    assert status == 200 and out["alerts"][0]["tableId"] == "C" and "PK" not in out["alerts"][0]
    assert call("GET /events/{e}/alerts", {"e": E}, sub="stranger")[0] == 403
    route = "POST /events/{e}/alerts/{tableId}/apply"
    assert call(route, {"e": E, "tableId": "C"}, {"fixId": "nope"})[0] == 409
    assert call(route, {"e": E, "tableId": "N"}, {"fixId": "x"})[0] == 404
    status, out = call(route, {"e": E, "tableId": "C"}, {"fixId": "swap-dadi-young"})
    assert status == 200 and out["swap"]["state"] == "pending"
    reply = ("POST /swaps/{s}/reply", {"s": out["swap"]["id"]})
    assert call(*reply, {"token": "tok-young"}, sub=None)[0] == 400
    assert call(*reply, {"token": "tok-young", "yes": True}, sub=None) == (200, {"state": "accepted"})
    assert call(route, {"e": E, "tableId": "C"}, {"fixId": "shawls-C"})[0] == 409       # already solved

    offer = standby_night(night)
    accept = ("POST /offers/{o}/accept", {"o": offer["id"]})
    assert call(*accept, {"token": "tok-dadi"}, sub=None) == (200, {"ok": True, "tableId": "W"})
    assert call(*accept, {"token": "tok-nana"}, sub=None) == (409, {"error": "Seat already taken"})
