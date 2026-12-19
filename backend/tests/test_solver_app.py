"""Planning workflow (Person C): solver step, plan API, and both state machine files end to end (moto)."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

pytest.importorskip("ortools")
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "functions"))

from kb import clients, db, weather  # noqa: E402

E = "edemo1"


class FakeAws:
    """Records what would go to Step Functions and EventBridge."""
    def __init__(self):
        self.executions, self.published = [], []

    def start_execution(self, **kw):
        self.executions.append(kw)
        return {"executionArn": f"arn:{kw['name']}"}

    def put_events(self, Entries):
        self.published += Entries
        return {"FailedEntryCount": 0, "Entries": []}


@pytest.fixture
def aws(monkeypatch):
    fake = FakeAws()
    monkeypatch.setattr(clients, "sfn", lambda: fake)
    monkeypatch.setattr(clients, "events", lambda: fake)
    monkeypatch.setattr(weather, "hourly", lambda *a, **k: weather.fallback_night())
    monkeypatch.setenv("PLAN_SM_ARN", "arn:plan")
    monkeypatch.setenv("REPLAN_SM_ARN", "arn:replan")
    monkeypatch.setenv("SOLVE_SECONDS", "5")
    return fake


@pytest.fixture
def wedding(ddb, aws, sample_event):
    """The first 60 sample guests, saved like the real thing."""
    db.put_event({**sample_event["event"], "ownerSub": "user-1"})
    db.put_guests(sample_event["guests"][:60])
    db.put_rules(E, sample_event["rules"])


@pytest.fixture
def solver(load_app, wedding):
    return load_app("solver")


@pytest.fixture
def api(load_app, wedding, make_api_event):
    app = load_app("plan_api")

    def call(route, **kw):
        kw.setdefault("path_params", {"e": E})
        resp = app.lambda_handler(make_api_event(route, **kw), None)
        return resp["statusCode"], json.loads(resp["body"])
    call.app = app
    return call


def run_solver(solver, version=1, mode="full"):
    db.put_plan(E, {"version": version, "status": "solving", "mode": mode})
    return solver.lambda_handler({"eventId": E, "planVersion": version, "mode": mode})


# ---------- solver step ----------
def test_saves_plan_and_guest_tables(solver):
    db.update_event(E, pendingChanges=3)
    out = run_solver(solver)
    plan, guests = db.get_plan(E), db.list_guests(E)
    assert (plan["version"], plan["status"], plan["mode"]) == (1, "done", "full")
    assert all(g["tableId"] == plan["assign"][g["id"]] for g in guests) and len(guests) == 60
    ev = db.get_event(E)
    assert ev["planVersion"] == 1 and ev["pendingChanges"] == 0
    assert out["eventId"] == E and {"g001", "g010", "g030"} <= set(out["explainGuestIds"])
    assert len(out["explainGuestIds"]) == len(set(out["explainGuestIds"])) <= 200


def test_full_sample_plan_fits_in_dynamodb(solver, sample_event):
    db.put_guests(sample_event["guests"])
    out = run_solver(solver)
    assert len(db.get_plan(E)["assign"]) == 400 and len(out["explainGuestIds"]) <= 200


def test_guests_not_coming_are_left_out_and_lose_their_table(solver):
    db.update_guest(E, "g028", rsvp="no", tableId="T01")
    db.update_guest(E, "g029", status="no_show")
    run_solver(solver)
    assert not {"g028", "g029"} & set(db.get_plan(E)["assign"])
    assert db.get_guest(E, "g028")["tableId"] is None


def test_replan_keeps_arrived_and_vip_guests_in_their_live_seats(solver):
    run_solver(solver)
    db.update_guest(E, "g030", status="arrived", tableId="T36")     # a backup seat given during the night
    before = {g["id"]: g["tableId"] for g in db.list_guests(E)}
    db.update_item(f"EVENT#{E}", "PLAN#0001", explanations={g: "old" for g in before})
    out = run_solver(solver, 2, "replan")
    plan = db.get_plan(E)
    assert plan["assign"]["g030"] == "T36" and plan["assign"]["g001"] == before["g001"]
    assert set(plan["moved"]) == {g for g, t in plan["assign"].items() if t != before[g]}
    assert not set(plan["moved"]) & set(plan["explanations"])       # moved guests need a new one
    assert plan["explanations"]["g001"] == "old" and set(plan["moved"]) <= set(out["explainGuestIds"])


def test_changes_made_during_a_solve_still_count(solver, monkeypatch):
    real = solver.solve

    def slow(*a, **kw):
        db.incr_event(E, "pendingChanges")
        db.update_guest(E, "g028", status="arrived")
        return real(*a, **kw)
    monkeypatch.setattr(solver, "solve", slow)
    run_solver(solver)
    assert db.get_event(E)["pendingChanges"] == 1 and db.get_guest(E, "g028")["status"] == "arrived"


def test_older_solve_does_not_undo_a_newer_plan(solver):
    db.update_event(E, planVersion=5)
    run_solver(solver, 4)
    assert db.get_event(E)["planVersion"] == 5 and db.get_guest(E, "g001")["tableId"] is None


def test_failure_is_saved_and_raised(solver):
    db.update_guest(E, "g028", needs=["wheelchair"])
    ev = db.get_event(E)
    for t in ev["venue"]["tables"]:
        t["wheelchairSlots"] = 0
    db.update_event(E, venue=ev["venue"])
    with pytest.raises(ValueError):
        run_solver(solver)
    assert db.get_plan(E)["status"] == "failed" and "wheelchair" in db.get_plan(E)["error"]


# ---------- API ----------
def test_solve_starts_the_machine_once(api, aws):
    status, out = api("POST /events/{e}/solve", body={})
    assert status == 200 and out["planVersion"] == 1 and out["executionArn"]
    [run] = aws.executions
    assert run["stateMachineArn"] == "arn:plan" and re.fullmatch(r"[\w-]{1,80}", run["name"])
    assert json.loads(run["input"]) == {"eventId": E, "planVersion": 1, "mode": "full"}
    assert api("GET /events/{e}/plan")[1]["status"] == "solving"
    assert api("POST /events/{e}/solve", body={})[0] == 409
    db.update_item(f"EVENT#{E}", "PLAN#0001", createdAt="2026-01-01T00:00:00+05:30")    # died long ago
    assert api("POST /events/{e}/solve", body={})[0] == 200


def test_plan_errors(api):
    assert api("GET /events/{e}/plan")[0] == 404
    assert api("GET /events/{e}/plan", query={"version": "x"})[0] == 400
    assert api("POST /events/{e}/solve", body={}, sub="someone-else")[0] == 403


def test_start_failure_marks_the_plan_failed(api, aws, monkeypatch):
    def broken(**kw):
        raise RuntimeError("no permission")
    monkeypatch.setattr(aws, "start_execution", broken)
    assert api("POST /events/{e}/solve", body={})[0] == 500
    assert db.get_plan(E)["status"] == "failed"


def test_rsvp_adds_guests_and_replans(api, aws):
    status, _ = api("POST /events/{e}/rsvp", body={"guests": [
        {"name": "Late Uncle", "familyId": "Late Family", "age": 72, "needs": ["hearing"], "knows": ["g001", "gone"]},
        {"name": "Late Kid", "familyId": "Late Family", "age": 7}]})
    assert status == 200
    uncle, kid = db.get_guest(E, "g061"), db.get_guest(E, "g062")
    assert uncle["familyId"] == kid["familyId"] == "late-family" and uncle["knows"] == ["g001"]
    assert uncle["traits"]["ageBand"] == "66+" and db.get_guest_by_token(kid["token"])["id"] == "g062"
    run = json.loads(aws.executions[0]["input"])
    assert aws.executions[0]["stateMachineArn"] == "arn:replan"
    assert run["mode"] == "replan" and run["reason"] == "late RSVP"
    # A second request while planning is refused and adds nobody.
    assert api("POST /events/{e}/rsvp", body={"guests": [{"name": "X"}]})[0] == 409
    assert len(db.list_guests(E)) == 62


@pytest.mark.parametrize("bad", [{}, {"name": ""}, {"name": "A", "age": "7"}, {"name": "A", "needs": ["cake"]},
                                 {"name": "A", "leaving": "soon"}, {"name": "A", "side": "both"}, "A"])
def test_rsvp_rejects_bad_guests(api, bad):
    assert api("POST /events/{e}/rsvp", body={"guests": [bad]})[0] == 400
    assert len(db.list_guests(E)) == 60


def test_finalize_publishes_plan_ready(api, aws):
    api.app.finalize_handler({"eventId": E, "planVersion": 3, "mode": "replan"})
    [entry] = aws.published
    assert (entry["Source"], entry["DetailType"], entry["EventBusName"]) == ("kb.plan", "PlanReady", "default")
    assert json.loads(entry["Detail"]) == {"eventId": E, "planVersion": 3, "mode": "replan"}


# ---------- the state machine files, run by a tiny interpreter ----------
def _get(data, ref):
    for part in ref.removeprefix("$").strip(".").split("."):
        data = data[part] if part else data
    return data


def _fill(template, data):
    if isinstance(template, dict):
        return {k.removesuffix(".$"): _get(data, v) if k.endswith(".$") else _fill(v, data)
                for k, v in template.items()}
    return template


def run_machine(name, data, functions):
    machine = json.loads((BACKEND / "statemachines" / name).read_text(encoding="utf-8"))
    state, seen = machine["StartAt"], []
    while True:
        seen.append(state)
        s = machine["States"][state]
        if s["Type"] in ("Succeed", "Fail"):
            return s["Type"], seen
        params = _fill(s["Parameters"], data)
        path = s.get("ResultPath")
        try:
            result = {"Payload": json.loads(json.dumps(functions[params["FunctionName"]](params["Payload"])))}
            result = _fill(s["ResultSelector"], result) if "ResultSelector" in s else result
            state = s["Next"]
        except Exception as exc:  # noqa: BLE001
            [catch] = s["Catch"]
            result, path = {"Error": type(exc).__name__, "Cause": str(exc)}, catch["ResultPath"]
            state = catch["Next"]
        if path:
            data = {**data, path.removeprefix("$."): result}


@pytest.fixture
def functions(solver, api, load_app, monkeypatch):
    explain = load_app("explain")
    monkeypatch.setattr(explain, "explain_batch", lambda prompt, facts: {f["guestId"]: "kyunki" for f in facts})
    return {"${ScoresComputeFunctionArn}": load_app("scores").compute_handler,
            "${SolverFunctionArn}": solver.lambda_handler,
            "${ExplainFunctionArn}": lambda p: explain.lambda_handler(p, None),
            "${FinalizeFunctionArn}": api.app.finalize_handler}


def test_solve_then_replan_through_the_state_machines(api, aws, functions):
    api("POST /events/{e}/solve", body={})
    run = json.loads(aws.executions[-1]["input"])
    assert run_machine("plan_seating.asl.json", run, functions) == (
        "Succeed", ["Scores", "Solve", "Explain", "Finalize", "Done"])
    plan = api("GET /events/{e}/plan")[1]
    assert plan["status"] == "done" and plan["explanations"]["g001"] == "kyunki"

    assert api("POST /events/{e}/rsvp", body={"guests": [{"name": "Late Uncle"}]})[0] == 200
    run = json.loads(aws.executions[-1]["input"])
    assert run_machine("replan.asl.json", run, functions)[1] == ["Solve", "Explain", "Finalize", "Done"]
    plan = api("GET /events/{e}/plan")[1]
    assert plan["version"] == 2 and plan["explanations"]["g061"] == "kyunki"
    assert [json.loads(p["Detail"])["mode"] for p in aws.published] == ["full", "replan"]


def test_explain_is_optional_but_other_failures_stop_the_machine(api, aws, functions):
    def broken(payload):
        raise RuntimeError("boom")
    api("POST /events/{e}/solve", body={})
    run = json.loads(aws.executions[-1]["input"])
    ends, _ = run_machine("plan_seating.asl.json", run, {**functions, "${ExplainFunctionArn}": broken})
    assert ends == "Succeed" and len(aws.published) == 1

    api("POST /events/{e}/solve", body={})
    run = json.loads(aws.executions[-1]["input"])
    for step in ("${ScoresComputeFunctionArn}", "${SolverFunctionArn}"):
        ends, seen = run_machine("plan_seating.asl.json", run, {**functions, step: broken})
        assert ends == "Fail" and seen[-2:] == ["MarkFailed", "PlanFailed"]
    assert db.get_plan(E)["status"] == "failed" and "RuntimeError" in db.get_plan(E)["error"]
    assert db.get_event(E)["planVersion"] == 1 and len(aws.published) == 1
