import copy
import json

import pytest

from kb import db


def call(app, make_api_event, route, **kw):
    resp = app.lambda_handler(make_api_event(route, **kw), None)
    return resp["statusCode"], json.loads(resp["body"])


@pytest.fixture
def venue_app(load_app, ddb):
    return load_app("venue")


def _create(app, mk, **over):
    body = {"name": "Sharma–Verma Wedding", "date": "2026-12-20", "templateId": "open_lawn_40", **over}
    return call(app, mk, "POST /events", body=body)


def test_templates(venue_app, make_api_event):
    status, body = call(venue_app, make_api_event, "GET /venue-templates")
    assert status == 200
    ids = {t["id"]: t for t in body["templates"]}
    assert ids["open_lawn_40"]["tables"] == 40 and ids["tent_25"]["type"] == "tent"
    status, venue = call(venue_app, make_api_event, "GET /venue-templates/{id}", path_params={"id": "tent_25"})
    assert status == 200 and len(venue["tables"]) == 25
    status, _ = call(venue_app, make_api_event, "GET /venue-templates/{id}", path_params={"id": "nope"})
    assert status == 404


def test_create_get_put_list(venue_app, make_api_event):
    status, ev = _create(venue_app, make_api_event)
    assert status == 201
    assert ev["id"].startswith("e") and len(ev["id"]) == 7
    assert ev["planVersion"] == 0 and ev["pendingChanges"] == 0 and ev["demoMode"] is True
    assert ev["dinnerStart"] == "20:30" and ev["dinnerEnd"] == "22:00"
    e = ev["id"]

    status, got = call(venue_app, make_api_event, "GET /events/{e}", path_params={"e": e})
    assert status == 200 and got["venue"]["name"] == ev["venue"]["name"]

    db.put_scores(e, {"hour": 22, "tables": {}})
    venue = copy.deepcopy(got["venue"])
    heater = next(f for f in venue["features"] if f["id"] == "H1")
    heater["x"] += 2
    status, saved = call(venue_app, make_api_event, "PUT /events/{e}/venue", path_params={"e": e}, body=venue)
    assert status == 200
    assert next(f for f in saved["venue"]["features"] if f["id"] == "H1")["x"] == heater["x"]
    assert db.get_scores(e, 22) is None  # cache invalidated

    _create(venue_app, make_api_event, name="Second")
    status, listed = call(venue_app, make_api_event, "GET /events")
    assert status == 200 and len(listed["events"]) == 2
    status, other = call(venue_app, make_api_event, "GET /events", sub="someone-else")
    assert other["events"] == []


def test_owner_checks(venue_app, make_api_event):
    _, ev = _create(venue_app, make_api_event)
    status, _ = call(venue_app, make_api_event, "GET /events/{e}", path_params={"e": ev["id"]}, sub="intruder")
    assert status == 403
    status, _ = call(venue_app, make_api_event, "GET /events/{e}", path_params={"e": "enope00"})
    assert status == 404
    status, _ = call(venue_app, make_api_event, "GET /events", sub=None)
    assert status == 401


@pytest.mark.parametrize("over", [
    {"name": ""},
    {"date": "20-12-2026"},
    {"date": "2026-02-30"},
    {"templateId": "castle"},
    {"dinnerStart": "8pm"},
])
def test_create_validation(venue_app, make_api_event, over):
    status, body = _create(venue_app, make_api_event, **over)
    assert status in (400, 404) and "error" in body


def _bad_venue(app, mutate):
    v = app.get_template("open_lawn_40")
    mutate(v)
    return v


@pytest.mark.parametrize("mutate", [
    lambda v: v["tables"].append(dict(v["tables"][0])),          # duplicate id
    lambda v: v["tables"][0].update(x=999),                        # outside venue
    lambda v: v["tables"][0].update(seats=13),                     # too many seats
    lambda v: v["tables"][0].update(seats=0),
    lambda v: v["features"].append({"id": "X1", "type": "rocket", "x": 1, "y": 1}),
    lambda v: v.update(type="castle"),
    lambda v: v["features"][0].update(id=v["tables"][0]["id"]),    # id shared by table + feature
])
def test_put_venue_validation(venue_app, make_api_event, mutate):
    _, ev = _create(venue_app, make_api_event)
    status, body = call(venue_app, make_api_event, "PUT /events/{e}/venue",
                        path_params={"e": ev["id"]}, body=_bad_venue(venue_app, mutate))
    assert status == 400, body


def test_templates_in_sync_with_data(repo_root):
    """functions/venue/templates/ must be exact copies of data/venues/."""
    src = repo_root / "data" / "venues"
    dst = repo_root / "backend" / "functions" / "venue" / "templates"
    for f in src.glob("*.json"):
        assert (dst / f.name).read_text() == f.read_text(), f"copy {f.name} into functions/venue/templates/"


def test_templates_are_valid(venue_app):
    for tid in ("open_lawn_40", "tent_25"):
        v = venue_app.validate_venue(venue_app.get_template(tid))
        tables = v["tables"]
        assert sum(t["buffer"] for t in tables) >= 1
        assert sum(t["singles"] for t in tables) == 1
        assert sum(t["locked"] for t in tables) == 2
    lawn = venue_app.get_template("open_lawn_40")
    assert len(lawn["tables"]) == 40 and sum(t["wheelchairSlots"] > 0 for t in lawn["tables"]) == 8
    assert sum(t["buffer"] for t in lawn["tables"]) == 2
    tent = venue_app.get_template("tent_25")
    assert any(f.get("kind") == "gas" for f in tent["features"])
