import json

import pytest

from kb import db, weather


@pytest.fixture
def apps(load_app, ddb, monkeypatch):
    monkeypatch.setattr(weather, "hourly", lambda lat, lng, date, timeout=6.0: weather.fallback_night())
    return load_app("venue"), load_app("scores")


def _new_event(venue_app, mk):
    resp = venue_app.lambda_handler(mk("POST /events", body={
        "name": "Test", "date": "2026-12-20", "templateId": "open_lawn_40"}), None)
    return json.loads(resp["body"])


def test_scores_api_computes_caches_and_invalidates(apps, make_api_event):
    venue_app, scores_app = apps
    ev = _new_event(venue_app, make_api_event)
    e = ev["id"]

    resp = scores_app.lambda_handler(make_api_event("GET /events/{e}/scores", path_params={"e": e},
                                                    query={"hour": "22"}), None)
    assert resp["statusCode"] == 200
    s = json.loads(resp["body"])
    assert s["hour"] == 22 and len(s["tables"]) == 40 and s["weather"]["t"] < 10
    assert db.get_scores(e, 18) is not None and db.get_scores(e, 26) is not None  # all hours cached

    # Moving a heater onto T01 must change T01 after save (cache invalidated).
    venue = ev["venue"]
    t01 = next(t for t in venue["tables"] if t["id"] == "T01")
    h1 = next(f for f in venue["features"] if f["id"] == "H1")
    h1["x"], h1["y"] = t01["x"] + 1, t01["y"]
    venue_app.lambda_handler(make_api_event("PUT /events/{e}/venue", path_params={"e": e}, body=venue), None)
    s2 = json.loads(scores_app.lambda_handler(make_api_event(
        "GET /events/{e}/scores", path_params={"e": e}, query={"hour": "22"}), None)["body"])
    assert s2["tables"]["T01"]["warmth"] > s["tables"]["T01"]["warmth"]


@pytest.mark.parametrize("hour", ["17", "27", "abc"])
def test_scores_api_bad_hour(apps, make_api_event, hour):
    venue_app, scores_app = apps
    e = _new_event(venue_app, make_api_event)["id"]
    resp = scores_app.lambda_handler(make_api_event("GET /events/{e}/scores", path_params={"e": e},
                                                    query={"hour": hour}), None)
    assert resp["statusCode"] == 400


def test_scores_api_owner_only(apps, make_api_event):
    venue_app, scores_app = apps
    e = _new_event(venue_app, make_api_event)["id"]
    resp = scores_app.lambda_handler(make_api_event("GET /events/{e}/scores", path_params={"e": e},
                                                    sub="intruder"), None)
    assert resp["statusCode"] == 403


def test_compute_handler_for_step_functions(apps, make_api_event):
    venue_app, scores_app = apps
    e = _new_event(venue_app, make_api_event)["id"]
    out = scores_app.compute_handler({"eventId": e, "hours": list(range(18, 27))})
    assert out["ok"] is True
    codes = {w["code"] for w in out["warnings"]}
    assert {"FOG", "KIDS_NEAR_FLAME"} <= codes
    assert len({(w["code"], w.get("tableId"), w.get("featureId")) for w in out["warnings"]}) == len(out["warnings"])
    for h in range(18, 27):
        assert db.get_scores(e, h)["hour"] == h
    with pytest.raises(ValueError):
        scores_app.compute_handler({"eventId": "enope00", "hours": [22]})
