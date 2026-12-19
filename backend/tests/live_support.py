"""Helpers shared by Person D's test_live_*.py files (not a test file itself)."""
from __future__ import annotations

import copy
import json

from kb import db, weather

E = "edemo1"
OWNER = "user-1"


class FakeSfn:
    """Records what would go to Step Functions."""
    def __init__(self):
        self.started, self.successes, self.fail_tokens = [], [], set()

    def start_execution(self, **kw):
        self.started.append({**kw, "input": json.loads(kw["input"])})
        return {"executionArn": f"arn:exec:{kw['name']}"}

    def send_task_success(self, taskToken, output):
        if taskToken in self.fail_tokens:
            raise RuntimeError("TaskTimedOut")
        self.successes.append((taskToken, json.loads(output)))
        return {}


def seed(sample_event: dict, n: int = 60, *, plan: bool = True, **event_fields) -> list[dict]:
    """Save the sample wedding's first n guests, seated family by family, with plan v1 in force."""
    event = copy.deepcopy(sample_event["event"])
    event.update(ownerSub=OWNER, planVersion=1 if plan else 0, planVersionCounter=1 if plan else 0, **event_fields)
    db.put_event(event)
    tables = [t for t in event["venue"]["tables"] if not t["buffer"] and not t["locked"] and not t["singles"]]
    guests, seats, used = copy.deepcopy(sample_event["guests"][:n]), {}, {}
    for g in guests:
        if plan:
            if g["familyId"] not in seats:
                seats[g["familyId"]] = next(t["id"] for t in tables if used.get(t["id"], 0) < t["seats"] - 4)
            g["tableId"] = seats[g["familyId"]]
            used[g["tableId"]] = used.get(g["tableId"], 0) + 1
    db.put_guests(guests)
    db.put_rules(E, [])
    if plan:
        db.put_plan(E, {"version": 1, "status": "done", "mode": "full", "relaxed": False,
                        "assign": {g["id"]: g["tableId"] for g in guests}, "moved": [], "metrics": {},
                        "reasons": {}, "explanations": {g["id"]: "kyunki" for g in guests},
                        "createdAt": "2026-12-19T18:00:00+05:30"})
    return guests


def calm_weather(monkeypatch, vis: float = 5000.0) -> None:
    """No calls to Open-Meteo; a clear night unless `vis` says otherwise."""
    night = {h: {**w, "vis": vis} for h, w in weather.fallback_night().items()}
    monkeypatch.setattr(weather, "hourly", lambda *a, **k: night)


def call(app, make_api_event, route: str, **kw):
    resp = app.lambda_handler(make_api_event(route, **kw), None)
    return resp["statusCode"], json.loads(resp["body"])
