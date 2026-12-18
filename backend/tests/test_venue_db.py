"""kb.db against moto: the helpers everyone else builds on."""
from kb import db


def _event(e="eabc123", sub="user-1"):
    return {"id": e, "name": "Test", "date": "2026-12-20", "ownerSub": sub, "venue": {"tables": [], "features": []},
            "dinnerStart": "20:30", "dinnerEnd": "22:00", "planVersion": 0, "pendingChanges": 0,
            "demoMode": True, "createdAt": "2026-12-18T10:00:00+05:30"}


def test_event_roundtrip_and_owner_index(ddb):
    db.put_event(_event())
    db.put_event(_event("eother1", sub="user-2"))
    ev = db.get_event("eabc123")
    assert ev["name"] == "Test" and "PK" not in ev
    assert [e["id"] for e in db.list_events_for_owner("user-1")] == ["eabc123"]
    assert db.update_event("eabc123", name="New")["name"] == "New"
    assert db.incr_event("eabc123", "pendingChanges") == 1
    assert db.next_plan_version("eabc123") == 1
    assert db.next_plan_version("eabc123") == 2


def test_float_decimal_roundtrip(ddb):
    db.put_item("X", "Y", {"a": 1.25, "b": [0.5, {"c": 3.0}], "d": 7})
    item = db.get_item("X", "Y")
    assert item["a"] == 1.25 and item["b"] == [0.5, {"c": 3}] and item["d"] == 7
    assert isinstance(item["a"], float) and isinstance(item["d"], int)


def test_guests_and_token_lookup(ddb):
    db.put_guests([
        {"id": "g001", "token": "tok1", "eventId": "e1", "name": "Nani", "age": 78},
        {"id": "g002", "token": "tok2", "eventId": "e1", "name": "Bunty", "age": 45},
    ])
    assert len(db.list_guests("e1")) == 2
    assert db.get_guest_by_token("tok2")["name"] == "Bunty"
    assert db.update_guest("e1", "g001", status="arrived")["status"] == "arrived"
    db.delete_guest("e1", "g002")
    assert db.get_guest("e1", "g002") is None


def test_plans_latest(ddb):
    for v in (1, 2, 10):
        db.put_plan("e1", {"version": v, "status": "done"})
    assert db.get_plan("e1")["version"] == 10
    assert db.get_plan("e1", 2)["version"] == 2


def test_scores_and_invalidate(ddb):
    for h in (18, 22):
        db.put_scores("e1", {"hour": h, "tables": {}})
    assert db.get_scores("e1", 22)["hour"] == 22
    assert db.delete_scores("e1") == 2
    assert db.get_scores("e1", 22) is None


def test_conditional_helpers(ddb):
    assert db.put_item_if_absent("E", "OFFER#1", {"acceptedBy": None})
    assert not db.put_item_if_absent("E", "OFFER#1", {"acceptedBy": None})
    won = db.update_item("E", "OFFER#1", condition="#acceptedBy = :null", acceptedBy="g001")
    assert won["acceptedBy"] == "g001"
    lost = db.update_item("E", "OFFER#1", condition="#acceptedBy = :null", acceptedBy="g002")
    assert lost is None
    assert len(db.query_prefix("E", "OFFER#")) == 1
