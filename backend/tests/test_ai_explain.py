"""Explain step: batching, fallback, and what is written to the plan."""
import json

import pytest

from kb import bedrock, db

E = "e123456"


@pytest.fixture
def app(load_app, ddb, sample_event):
    db.put_event({**sample_event["event"], "id": E, "ownerSub": "user-1"})
    db.put_guests([{**g, "eventId": E} for g in sample_event["guests"]])
    tables = [t["id"] for t in sample_event["event"]["venue"]["tables"]]
    assign = {g["id"]: tables[i // 10] for i, g in enumerate(sample_event["guests"])}
    db.put_plan(E, {"version": 1, "status": "done", "mode": "full", "assign": assign, "moved": ["g002"],
                    "reasons": {"g001": ["warmest table with wheelchair space"]}, "explanations": {"g400": "old"}})
    db.put_scores(E, {"hour": 21, "tables": {t: {"warmth": 5 + i, "noise": 60, "smoke": 0}
                                             for i, t in enumerate(reversed(tables))}})
    return load_app("explain")


def _run(app, ids):
    return app.lambda_handler({"eventId": E, "planVersion": 1, "guestIds": ids})


def test_85_guests_in_3_batches(app, monkeypatch):
    sizes, facts = [], {}

    def fake(system, user, schema, max_tokens=0):
        batch = json.loads(user)
        sizes.append(len(batch))
        facts.update({f["guestId"]: f for f in batch})
        return {"items": [{"guestId": f["guestId"], "text": f"seat {f['guestId']}"} for f in batch]
                + [{"guestId": "g399", "text": "not asked for"}]}
    monkeypatch.setattr(bedrock, "ask_json", fake)
    assert _run(app, [f"g{i:03d}" for i in range(1, 86)]) == {"ok": True, "count": 85}
    assert sorted(sizes) == [5, 40, 40]
    texts = db.get_plan(E, 1)["explanations"]
    assert len(texts) == 86 and texts["g085"] == "seat g085" and texts["g400"] == "old" and "g399" not in texts
    dadi = facts["g001"]
    assert dadi["warmth"] == "one of the warmest tables" and dadi["noise"] == "quiet" and dadi["smoke"] == "none"
    assert dadi["reasons"] and not dadi["moved"] and facts["g002"]["moved"]
    assert "Sunita Sharma" in [f["name"] for f in dadi["familyAtTable"]]


def test_bedrock_failure_uses_templates(app, monkeypatch):
    def flaky(system, user, schema, max_tokens=0):
        batch = json.loads(user)
        if batch[0]["guestId"] == "g001":
            raise RuntimeError("down")
        return {"items": [{"guestId": f["guestId"], "text": "ai"} for f in batch[1:]]}   # forgets one guest
    monkeypatch.setattr(bedrock, "ask_json", flaky)
    assert _run(app, [f"g{i:03d}" for i in range(1, 51)])["count"] == 50
    texts = db.get_plan(E, 1)["explanations"]
    assert texts["g001"] == "Table T01: warm and quiet and close to family"
    assert texts["g041"].startswith("Table T05") and texts["g042"] == "ai"


def test_time_limit_still_writes_everyone(app, monkeypatch):
    import threading
    release = threading.Event()
    monkeypatch.setattr(app, "AI_BUDGET_SECONDS", 0.2)
    monkeypatch.setattr(bedrock, "ask_json", lambda *a, **k: release.wait(10) and {"items": []})
    try:
        assert _run(app, ["g001", "g050"])["count"] == 2
    finally:
        release.set()
    assert set(db.get_plan(E, 1)["explanations"]) == {"g001", "g050", "g400"}


def test_plan_without_explanations_map_and_nobody_to_explain(app, monkeypatch):
    plan = db.get_plan(E, 1)
    db.put_plan(E, {**{k: v for k, v in plan.items() if k != "explanations"}, "version": 2})
    monkeypatch.setattr(bedrock, "ask_json", lambda *a, **k: {"items": []})
    assert app.lambda_handler({"eventId": E, "planVersion": 2, "guestIds": ["g001"]})["count"] == 1
    assert "g001" in db.get_plan(E, 2)["explanations"]
    assert _run(app, []) == {"ok": True, "count": 0} == _run(app, ["g999"])
