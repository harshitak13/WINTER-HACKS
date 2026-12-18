"""Guests API with moto DynamoDB; Bedrock is always mocked."""
import json

import pytest

from kb import bedrock, db

E = "e123456"


@pytest.fixture
def call(load_app, ddb, sample_event, make_api_event, monkeypatch):
    app = load_app("guests")
    db.put_event({**sample_event["event"], "id": E, "ownerSub": "user-1"})

    def no_bedrock(*a, **k):
        raise AssertionError("unexpected Bedrock call")
    monkeypatch.setattr(bedrock, "ask_json", no_bedrock)

    def _call(route, body=None, g=None, sub="user-1"):
        params = {"e": E, **({"g": g} if g else {})}
        resp = app.lambda_handler(make_api_event(route, path_params=params, body=body, sub=sub), None)
        return resp["statusCode"], json.loads(resp["body"])
    _call.app = app
    return _call


BULK, PATCH = "POST /events/{e}/guests:bulk", "PATCH /events/{e}/guests/{g}"
CLEAN, SAMPLE = "POST /events/{e}/guests:clean", "POST /events/{e}/guests:load-sample"


def test_bulk_fills_defaults(call):
    status, out = call(BULK, {"guests": [{"name": "Kamla Sharma", "age": 78}, {"name": "Rohit", "leaving": "23:30"}]})
    assert status == 201
    a, b = out["guests"]
    assert (a["id"], b["id"]) == ("g001", "g002") and len(a["token"]) == 22 and a["token"] != b["token"]
    assert a["nameHi"] == "कमला शर्मा"                     # built-in dictionary, no Bedrock
    assert a["traits"]["ageBand"] == "66+" and a["lang"] == "hi" and a["familyId"] == "sharma-1"
    assert (a["status"], a["rsvp"], a["needs"], a["knows"], a["leaving"], a["tableId"]) == \
        ("expected", "yes", [], [], "after_dinner", None)
    assert b["leaving"] == "23:30"
    assert db.get_guest_by_token(a["token"])["id"] == "g001"
    _, more = call(BULK, {"guests": [{"name": "Ravi Sharma", "nameHi": "रवि शर्मा"}]})
    assert more["guests"][0]["id"] == "g003" and more["guests"][0]["familyId"] == "sharma-2"
    assert db.get_event(E)["pendingChanges"] == 0         # no plan yet


def test_unknown_names_use_bedrock_in_batches(call, monkeypatch):
    sizes = []

    def fake(system, user, schema, max_tokens=0):
        names = json.loads(user)
        sizes.append(len(names))
        if "Zed 0" not in names:
            raise RuntimeError("down")
        return {"names": [{"name": n, "nameHi": "ज़ेड"} for n in names]}
    monkeypatch.setattr(bedrock, "ask_json", fake)
    status, out = call(BULK, {"guests": [{"name": f"Zed {i}"} for i in range(150)]})
    assert status == 201 and sorted(sizes) == [50, 100]
    assert out["guests"][0]["nameHi"] == "ज़ेड" and out["guests"][149]["nameHi"] == "Zed 149"   # failure: Latin name


@pytest.mark.parametrize("row", [{"name": ""}, {"age": 5}, {"name": "A", "leaving": "soon"}, {"name": "A", "age": "5"},
                                 {"name": "A", "needs": ["vip"]}, {"name": "A", "side": "both"}, "A"])
def test_bulk_bad_rows_name_the_row(call, row):
    status, out = call(BULK, {"guests": [{"name": "Kamla Sharma"}, row]})
    assert status == 400 and out["error"].startswith("row 2:")
    assert db.list_guests(E) == []


def test_bulk_ignores_server_fields(call):
    _, out = call(BULK, {"guests": [{"name": "Kamla Sharma", "token": "x", "eventId": "eother1", "status": "arrived",
                                     "tableId": "T01", "knows": ["g999"]}]})
    g = out["guests"][0]
    assert len(g["token"]) == 22 and g["eventId"] == E and g["status"] == "expected" and g["tableId"] is None
    assert g["knows"] == []


def test_patch_leaving_increments_pending_changes(call):
    call(BULK, {"guests": [{"name": "Kamla Sharma", "age": 78}]})
    status, g = call(PATCH, {"leaving": "22:15"}, "g001")
    assert status == 200 and g["leaving"] == "22:15" and db.get_event(E)["pendingChanges"] == 1
    call(PATCH, {"leaving": "22:15"}, "g001")              # same value: the plan is not out of date
    call(PATCH, {"hasCar": True, "email": "a@x.com"}, "g001")
    assert db.get_event(E)["pendingChanges"] == 1
    call(PATCH, {"needs": ["wheelchair"]}, "g001")
    assert db.get_event(E)["pendingChanges"] == 2


@pytest.mark.parametrize("body", [{"leaving": "late"}, {"leaving": "25:00"}, {"leaving": "12:00"}, {"token": "x"}, {},
                                  {"knows": ["g404"]}, {"knows": ["g001"]}, {"age": 12, "singlesOptIn": True},
                                  {"email": "nope"}, {"homeLatLng": {"lat": 1}}])
def test_patch_rejects(call, body):
    call(BULK, {"guests": [{"name": "Kamla Sharma"}]})
    assert call(PATCH, body, "g001")[0] == 400
    assert db.get_event(E)["pendingChanges"] == 0


def test_patch_keeps_derived_fields_right(call):
    call(BULK, {"guests": [{"name": "Kamla Sharma", "traits": {"city": "Kota"}, "homeArea": "Sodala",
                            "homeLatLng": {"lat": 26.9, "lng": 75.7}}]})
    _, g = call(PATCH, {"age": 10, "name": "Anil Gupta", "traits": {"work": "student"}, "homeArea": "Raja Park"}, "g001")
    assert g["traits"] == {"city": "Kota", "work": "student", "college": None, "ageBand": "0-12"}
    assert g["nameHi"] == "अनिल गुप्ता" and g["homeLatLng"] is None


def test_owner_only_and_missing(call):
    assert call("GET /events/{e}/guests", sub="someone-else")[0] == 403
    assert call(PATCH, {"hasCar": True}, "g404")[0] == 404
    assert call("DELETE /events/{e}/guests/{g}", g="g404")[0] == 404


def test_load_sample_twice_keeps_tokens(call, sample_event):
    call(BULK, {"guests": [{"name": "Kamla Sharma", "id": "g900"}]})
    assert call(SAMPLE, {}) == (200, {"guests": 400, "rules": len(sample_event["rules"])})
    guests = {g["id"]: g for g in call("GET /events/{e}/guests")[1]["guests"]}
    assert len(guests) == 400 and "g900" not in guests and all(g["eventId"] == E for g in guests.values())
    assert guests["g001"]["token"] != sample_event["guests"][0]["token"]
    assert len(db.get_rules(E)) == len(sample_event["rules"])
    call(SAMPLE, {})
    assert db.get_guest(E, "g001")["token"] == guests["g001"]["token"]
    call(PATCH, {"leaving": "22:00"}, "g001")
    assert db.get_event(E)["pendingChanges"] == 1


def test_delete_counts_as_a_change_once_planned(call):
    call(BULK, {"guests": [{"name": "Kamla Sharma"}]})
    db.update_event(E, planVersion=1)
    assert call("DELETE /events/{e}/guests/{g}", g="g001") == (200, {"ok": True})
    assert db.list_guests(E) == [] and db.get_event(E)["pendingChanges"] == 1


def test_clean_returns_rows_without_saving(call, monkeypatch):
    call(BULK, {"guests": [{"name": "Kamla Sharma"}]})     # takes sharma-1
    monkeypatch.setattr(bedrock, "ask_json", lambda *a, **k: {
        "guests": [{"name": "Sharma ji", "familyId": "sharma-1", "side": "bride", "age": None, "needs": []},
                   {"name": "Dadi", "familyId": "sharma-1", "age": 75, "needs": ["wheelchair", "bogus"], "email": "x"}],
        "warnings": ["Dadi's age is an estimate."]})
    status, out = call(CLEAN, {"text": "Sharma ji aur family (4), Dadi wheelchair pe"})
    assert status == 200 and out["warnings"] == ["Dadi's age is an estimate."]
    assert out["guests"] == [{"name": "Sharma ji", "familyId": "sharma-2", "side": "bride", "needs": []},
                             {"name": "Dadi", "familyId": "sharma-2", "age": 75, "needs": ["wheelchair"]}]
    assert len(db.list_guests(E)) == 1
    assert call(BULK, {"guests": out["guests"]})[0] == 201   # what the UI does next


def test_clean_long_lists_in_chunks(call, monkeypatch):
    seen = []

    def fake(system, user, schema, max_tokens=0):
        seen.append(user)
        if "Guest 30" in user:
            raise RuntimeError("down")
        return {"guests": [{"name": "Amit Jain", "familyId": "jain-1"}], "warnings": []}
    monkeypatch.setattr(bedrock, "ask_json", fake)
    text = "Ladkiwale:\n" + "\n".join(f"Guest {i}" for i in range(60))
    _, out = call(CLEAN, {"text": text})
    assert len(seen) == 3 and all("Ladkiwale:" in u for u in seen)
    assert [g["familyId"] for g in out["guests"]] == ["jain-1", "jain-2"]     # chunks never merge families
    assert len(out["warnings"]) == 1 and "Part 2" in out["warnings"][0]


def test_clean_total_failure_is_502(call, monkeypatch):
    def down(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(bedrock, "ask_json", down)
    assert call(CLEAN, {"text": "x"})[0] == 502
    assert call(CLEAN, {"text": " "})[0] == 400
