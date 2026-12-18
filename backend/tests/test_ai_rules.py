"""Rules API: prompt building and post-processing with a fake Bedrock answer."""
import json

import pytest

from kb import bedrock, db

E = "e123456"
PARSE, PUT, GET = "POST /events/{e}/rules:parse", "PUT /events/{e}/rules", "GET /events/{e}/rules"


@pytest.fixture
def app(load_app):
    return load_app("rules")


@pytest.fixture
def post(app, sample_event):
    def _post(rules, wishes=("ek", "do"), existing=(), unmatched=()):
        return app.post_process({"rules": rules, "unmatchedNames": list(unmatched)}, sample_event["guests"],
                                sample_event["event"]["venue"], list(existing), list(wishes))
    return _post


def test_ids_source_weight_and_unknown_ids(post):
    rules, unmatched = post([
        {"kind": "apart", "guests": ["g010", "g999", "g011"], "hard": True, "outOfSight": True, "weight": 3,
         "confidence": 1.7, "sentence": 2},
        {"kind": "prefer_near", "guests": ["g001"], "feature": "STG", "hard": False, "confidence": 0.4, "sentence": 1},
    ], existing=[{"id": "r07"}], unmatched=["Chintu"])
    assert rules[0] == {"id": "r08", "kind": "apart", "guests": ["g010", "g011"], "hard": True, "outOfSight": True,
                        "weight": 10, "confidence": 1.0, "source": "do"}
    assert (rules[1]["id"], rules[1]["weight"], rules[1]["source"]) == ("r09", 5, "ek")
    assert unmatched == ["Chintu"]


@pytest.mark.parametrize("raw", [
    {"kind": "apart", "guests": ["g010", "g999"]},
    {"kind": "prefer_near", "guests": ["g001"], "feature": "NOPE"},
    {"kind": "fixed_table", "guests": ["g001"], "tableId": "T99"},
    {"kind": "same_table", "guests": ["g001"]},
    {"kind": "dance", "guests": ["g001"]},
    {"kind": "together", "guests": [], "family": "nobody-1"},
])
def test_useless_rules_become_a_warning(post, raw):
    assert post([{**raw, "sentence": 1}]) == ([], ["ek"])


def test_three_people_apart_is_three_rules(post):
    rules, _ = post([{"kind": "apart", "guests": ["g010", "g011", "g020"], "hard": True, "confidence": 1, "sentence": 1}])
    assert [r["guests"] for r in rules] == [["g010", "g011"], ["g010", "g020"], ["g011", "g020"]]
    assert [r["id"] for r in rules] == ["r01", "r02", "r03"]


def test_together_covers_the_whole_family(post, sample_event):
    family = next(g["familyId"] for g in sample_event["guests"] if g["id"] == "g020")
    for raw in ({"guests": ["g020"]}, {"guests": [], "family": family}):
        rule = post([{"kind": "together", "hard": True, "confidence": 1, "sentence": 1, **raw}])[0][0]
        assert rule["family"] == family and rule["guests"] == ["g020", "g021", "g022", "g023"]


def test_split_wishes(app):
    assert app.split_wishes("Mrs. Iyer ko door. Nani paas!\nदादी यहाँ। बस") == \
        ["Mrs Iyer ko door.", "Nani paas!", "दादी यहाँ", "बस"]


def test_parse_save_and_get(app, ddb, sample_event, make_api_event, monkeypatch):
    db.put_event({**sample_event["event"], "id": E, "ownerSub": "user-1"})
    db.put_guests([{**g, "eventId": E} for g in sample_event["guests"]])
    seen = {}

    def fake(system, user, schema, max_tokens=0):
        seen["user"] = user
        return {"unmatchedNames": [], "rules": [{"kind": "apart", "guests": ["g010", "g011"], "hard": True,
                                                 "outOfSight": True, "confidence": 0.9, "sentence": 1}]}
    monkeypatch.setattr(bedrock, "ask_json", fake)

    def call(route, body=None):
        r = app.lambda_handler(make_api_event(route, path_params={"e": E}, body=body), None)
        return r["statusCode"], json.loads(r["body"])

    status, out = call(PARSE, {"text": "Bunty mama aur Pappu chacha alag"})
    assert status == 200 and out["rules"][0]["id"] == "r01" and db.get_rules(E) == []     # not saved yet
    assert "g001 | Kamla Devi (Dadi) |" in seen["user"] and "STG | stage | Stage" in seen["user"]
    assert call(PUT, {"rules": out["rules"]}) == (200, {"rules": out["rules"]})
    assert call(GET) == (200, {"rules": out["rules"]})
    assert call(PUT, {"rules": out["rules"] * 2})[0] == 400                               # duplicate id
    assert call(PUT, {"rules": [{**out["rules"][0], "guests": ["g010", "g999"]}]})[0] == 400
    assert call(PARSE, {"text": " . "})[0] == 400

    # Saving the sample's own rules back must not change them.
    assert call(PUT, {"rules": sample_event["rules"]})[1]["rules"] == db.get_rules(E)
    assert {r["id"]: r for r in db.get_rules(E)} == {r["id"]: r for r in sample_event["rules"]}

    def down(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(bedrock, "ask_json", down)
    assert call(PARSE, {"text": "x y"})[0] == 502


def test_live_cases_use_real_ids(repo_root, sample_event):
    cases = json.loads((repo_root / "backend/prompts/tests/rules_cases.json").read_text("utf-8"))
    guests = {g["id"] for g in sample_event["guests"]} | {"@" + g["name"] for g in sample_event["guests"]}
    venue = sample_event["event"]["venue"]
    assert len(cases) == 15
    for rule in (r for c in cases for r in c["expect"]):
        assert set(rule.get("guests", []) + rule.get("includes", [])) <= guests
        assert rule.get("feature", "STG") in {f["id"] for f in venue["features"]}
        assert rule.get("featureType", "stage") in {f["type"] for f in venue["features"]}
