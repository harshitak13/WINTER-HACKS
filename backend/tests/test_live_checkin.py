"""Gate check-in, backup seats, simulated arrivals and the feedback rate limit (Person D). moto; no real AWS."""
from __future__ import annotations

import time

import pytest

from kb import clients, db, feedback
from live_support import E, FakeSfn, call, calm_weather, seed

SHARMAS = ["g020", "g021", "g022", "g023"]


@pytest.fixture
def sfn(monkeypatch):
    fake = FakeSfn()
    monkeypatch.setattr(clients, "sfn", lambda: fake)
    return fake


@pytest.fixture
def wedding(ddb, sfn, sample_event, monkeypatch):
    calm_weather(monkeypatch)
    return {g["id"]: g for g in seed(sample_event)}


@pytest.fixture
def api(load_app, wedding, make_api_event):
    app = load_app("checkin")

    def run(route, **kw):
        kw.setdefault("path_params", {"e": E})
        return call(app, make_api_event, route, **kw)
    run.app = app
    return run


def checkin(api, token):
    return api("POST /checkin", body={"token": token}, sub=None)


def test_arrival_sets_status_and_logs_it(api, wedding):
    dadi = wedding["g001"]
    status, out = checkin(api, dadi["token"])
    assert status == 200 and out["guest"]["status"] == "arrived" and out["seatChanged"] is None
    assert out["table"]["id"] == dadi["tableId"] and out["table"]["landmark"]
    assert db.get_guest(E, "g001")["status"] == "arrived"
    first = db.get_item(f"EVENT#{E}", "CHECKIN#g001")["at"]
    # A second scan changes nothing.
    assert checkin(api, dadi["token"])[1]["guest"]["status"] == "arrived"
    assert db.get_item(f"EVENT#{E}", "CHECKIN#g001")["at"] == first
    counts = api("GET /events/{e}/checkins")[1]
    assert (counts["arrived"], counts["expected"]) == (1, 60)
    assert [(c["guestId"], c["name"]) for c in counts["recent"]] == [("g001", dadi["name"])]


def test_bad_tokens(api):
    assert checkin(api, "not-a-guest")[0] == 404
    assert api("POST /checkin", body={}, sub=None)[0] == 400
    assert api("GET /events/{e}/checkins", sub="someone-else")[0] == 403


def test_arrival_answers_an_open_hold(api, wedding, sfn):
    pk = f"EVENT#{E}"
    db.put_item(pk, "HOLD#g020", {"guestId": "g020", "state": "asking", "taskToken": "tok-20", "attempt": 1})
    db.put_item(pk, "HOLD#g021", {"guestId": "g021", "state": "waiting_eta", "attempt": 1})
    db.update_guest(E, "g020", status="held")
    checkin(api, wedding["g020"]["token"])
    checkin(api, wedding["g021"]["token"])
    assert sfn.successes == [("tok-20", {"arrived": True, "coming": True, "etaMin": 0})]
    assert [db.get_item(pk, f"HOLD#{g}")["state"] for g in ("g020", "g021")] == ["arrived", "arrived"]
    assert db.get_item(pk, "HOLD#g020")["taskToken"] is None


def test_released_guest_gets_a_buffer_table_seat(api, wedding):
    pk = f"EVENT#{E}"
    db.update_guest(E, "g020", status="released", tableId=None)
    db.put_item(pk, "HOLD#g020", {"guestId": "g020", "state": "released", "attempt": 2})
    status, out = checkin(api, wedding["g020"]["token"])
    buffers = {t["id"] for t in db.get_event(E)["venue"]["tables"] if t["buffer"]}
    seat = out["seatChanged"]["tableId"]
    assert status == 200 and seat in buffers and out["table"]["id"] == seat
    saved = db.get_guest(E, "g020")
    assert (saved["status"], saved["tableId"]) == ("arrived", seat)
    assert db.get_plan(E, 1)["assign"]["g020"] == seat
    assert db.get_item(pk, "HOLD#g020")["backupTableId"] == seat
    # The rest of the family is sent to the same backup table.
    db.update_guest(E, "g021", status="released", tableId=None)
    assert checkin(api, wedding["g021"]["token"])[1]["seatChanged"] == {"tableId": seat}


def test_backup_seat_rules(api, wedding, sample_event):
    pick = api.app.pick_backup_table
    event, guests = db.get_event(E), db.list_guests(E)
    late = {**wedding["g020"], "tableId": None, "status": "released"}
    others = [g for g in guests if g["id"] != "g020"]
    buffers = [t["id"] for t in event["venue"]["tables"] if t["buffer"]]
    scores = {"tables": {t["id"]: {"warmth": 10 + i * 0.1} for i, t in enumerate(event["venue"]["tables"])}}
    assert pick(event, others, late, scores) == buffers[-1]            # the warmest buffer table
    # Full buffer tables: the warmest ordinary table with room, never a VIP table or the singles table.
    full = others + [{"id": f"x{i}", "tableId": b, "status": "arrived", "rsvp": "yes", "familyId": "x"}
                     for b in buffers for i in range(10)]
    seat = pick(event, full, late, scores)
    table = next(t for t in event["venue"]["tables"] if t["id"] == seat)
    assert not (table["buffer"] or table["locked"] or table["singles"])
    # Not next to someone they must be kept apart from.
    enemy = others + [{"id": "foe", "tableId": buffers[-1], "status": "arrived", "rsvp": "yes", "familyId": "x"}]
    feud = [{"id": "r1", "kind": "apart", "hard": True, "guests": ["g020", "foe"]}]
    assert pick(event, enemy, late, scores) == buffers[-1] and pick(event, enemy, late, scores, feud) == buffers[0]
    # A seat promised to the standby list is not free.
    offer = [{"tableId": b, "seats": 10, "acceptedBy": None, "expiresAt": "2999-01-01T00:00:00+05:30"} for b in buffers]
    assert pick(event, others, late, scores, offers=offer) not in buffers


def test_simulate_leaves_the_late_guests_out(api, wedding):
    status, out = api("POST /events/{e}/checkins:simulate", body={"exceptGuestIds": SHARMAS})
    assert status == 200 and out == {"arrived": 56, "late": SHARMAS}
    by_id = {g["id"]: g for g in db.list_guests(E)}
    assert all(by_id[g]["status"] == "expected" for g in SHARMAS)
    assert sum(g["status"] == "arrived" for g in by_id.values()) == 56
    assert api("GET /events/{e}/checkins")[1]["arrived"] == 56
    assert api("POST /events/{e}/checkins:simulate", body={"exceptGuestIds": SHARMAS})[1]["arrived"] == 0


def test_simulate_default_keeps_the_sharmas_and_four_others_late(api, wedding):
    out = api("POST /events/{e}/checkins:simulate", body={})[1]
    assert out["arrived"] == 52 and len(out["late"]) == 8 and set(SHARMAS) <= set(out["late"])
    late = [g for g in db.list_guests(E) if g["id"] in out["late"]]
    assert all(g["status"] == "expected" and (g["id"] in SHARMAS or (not g["vipLock"] and g["age"] >= 18)) for g in late)


# ---------- feedback rate limit (kb.feedback is used by B's voice kiosk too) ----------
def test_feedback_is_rate_limited_per_person_and_table(ddb, monkeypatch):
    assert feedback.record_feedback(E, "T14", "cold", "tok-a", "1.1.1.1") is True
    assert feedback.record_feedback(E, "T14", "cold", "tok-a", "1.1.1.1") is False
    assert feedback.record_feedback(E, "T14", "loud", "tok-a", "9.9.9.9") is False     # same person, same table
    assert feedback.record_feedback(E, "T15", "cold", "tok-a", "1.1.1.1") is True      # another table
    assert feedback.record_feedback(E, "T14", "cold", "tok-b", "1.1.1.1") is True      # another guest
    assert feedback.record_feedback(E, "T14", "cold", None, "1.1.1.1") is True         # no token: by address
    assert feedback.record_feedback(E, "T14", "cold", None, "1.1.1.1") is False
    reports = db.query_prefix(f"EVENT#{E}", "FB#T14#")
    assert [(r["type"], r["token"]) for r in reports] == [("cold", "tok-a"), ("cold", "tok-b"), ("cold", None)]
    assert all(r["ttl"] > time.time() + 1700 for r in reports)
    with pytest.raises(ValueError):
        feedback.record_feedback(E, "T14", "hungry", None, "1.1.1.1")


def test_rate_limit_ends_even_when_dynamodb_is_slow_to_expire_items(ddb, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    assert feedback.rate_limit_seconds() == 20
    assert feedback.record_feedback(E, "T14", "cold", "tok-a", None) is True
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 21)      # the limit item is still in the table
    assert feedback.record_feedback(E, "T14", "cold", "tok-a", None) is True
    monkeypatch.setenv("DEMO_MODE", "false")
    assert feedback.rate_limit_seconds() == 300
