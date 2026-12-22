"""Seat holds (Person D): schedules, the workflow steps, the reply API, and seat_hold.asl.json run by a tiny interpreter."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from botocore.exceptions import ClientError

from kb import clients, db
from kb.seating import standby
from kb.seating.live import IST
from live_support import E, FakeSfn, call, calm_weather, seed

BACKEND = Path(__file__).resolve().parents[1]
SHARMAS = ["g020", "g021", "g022", "g023"]
DADI = "g001"       # vipLock in the sample wedding


@pytest.fixture
def sfn(monkeypatch):
    fake = FakeSfn()
    monkeypatch.setattr(clients, "sfn", lambda: fake)
    monkeypatch.setenv("SEATHOLD_SM_ARN", "arn:seathold")
    return fake


@pytest.fixture
def wedding(ddb, sfn, sample_event, monkeypatch):
    calm_weather(monkeypatch)
    monkeypatch.setattr(standby, "offer_released_seat", lambda e, t, n: {"id": f"offer-{t}", "tableId": t})
    return {g["id"]: g for g in seed(sample_event)}


@pytest.fixture
def steps(load_app, wedding):
    return load_app("holds", "steps.py")


@pytest.fixture
def api(load_app, wedding, make_api_event):
    app = load_app("holds", "api.py")

    def run(route, **kw):
        kw.setdefault("path_params", {"e": E})
        return call(app, make_api_event, route, **kw)
    return run


def hold(g):
    return db.get_item(f"EVENT#{E}", f"HOLD#{g}")


def reply(api, token, **body):
    return api("POST /hold/{token}/reply", path_params={"token": token}, body=body, sub=None)


def arrive_everyone_but(*late):
    db.put_guests([{**g, "status": "arrived"} for g in db.list_guests(E) if g["id"] not in late])


# ---------- seat_hold.asl.json, run by a tiny interpreter ----------
def _get(data, ref):
    for part in ref.removeprefix("$").strip(".").split("."):
        data = data[part] if part else data
    return data


def _fill(template, data, context):
    if not isinstance(template, dict):
        return template
    out = {}
    for key, value in template.items():
        if not key.endswith(".$"):
            out[key] = _fill(value, data, context)
        elif value.startswith("$$."):
            out[key[:-2]] = _get(context, value[1:])
        elif m := re.fullmatch(r"States\.MathAdd\((\$[\w.]*), (-?\d+)\)", value):
            out[key[:-2]] = _get(data, m.group(1)) + int(m.group(2))
        else:
            out[key[:-2]] = _get(data, value)
    return out


def _holds(rule, data):
    if "And" in rule:
        return all(_holds(r, data) for r in rule["And"])
    try:
        value, present = _get(data, rule["Variable"]), True
    except (KeyError, TypeError):
        value, present = None, False
    if "IsPresent" in rule:
        return present == rule["IsPresent"]
    if not present:
        raise KeyError(f"{rule['Variable']} is missing: Step Functions would fail here")
    for test in ("BooleanEquals", "NumericEquals"):
        if test in rule:
            return value == rule[test]
    raise NotImplementedError(rule)


def run_machine(steps, sfn, guest_id, on_ask=None, on_wait=None):
    """-> (states visited, final data, seconds waited). on_ask(token, attempt) may answer through the API."""
    machine = json.loads((BACKEND / "statemachines" / "seat_hold.asl.json").read_text(encoding="utf-8"))
    data, state, seen, waited = {"eventId": E, "guestId": guest_id}, machine["StartAt"], [], []
    for n in range(60):
        seen.append(state)
        s = machine["States"][state]
        kind = s["Type"]
        if kind == "Succeed":
            return seen, data, waited
        if kind == "Choice":
            state = next((c["Next"] for c in s["Choices"] if _holds(c, data)), s["Default"])
            continue
        if kind == "Wait":
            assert isinstance(_get(data, s["SecondsPath"]), int)
            waited.append(_get(data, s["SecondsPath"]))
            if on_wait:
                on_wait()
            state = s["Next"]
            continue
        if kind == "Pass":
            data, state = _fill(s["Parameters"], data, {}), s["Next"]
            continue
        token = f"token-{guest_id}-{n}"
        params = _fill(s["Parameters"], data, {"Task": {"Token": token}, "Execution": {"Id": f"arn:exec:{guest_id}"}})
        assert params["FunctionName"] == "${HoldStepsFunctionArn}"
        answer = json.loads(json.dumps(steps.lambda_handler(params["Payload"])))
        path, state_next = s.get("ResultPath", "$"), s["Next"]
        if s["Resource"].endswith(".waitForTaskToken"):
            assert s["TimeoutSecondsPath"] == "$.askTimeout" and isinstance(data["askTimeout"], int)
            if on_ask:
                on_ask(token, data["attempt"])
            result = next((out for tok, out in sfn.successes if tok == token), None)
            if result is None:      # nobody answered in time
                [catch] = s["Catch"]
                assert catch["ErrorEquals"] == ["States.Timeout"]
                result, path, state_next = {"Error": "States.Timeout"}, catch["ResultPath"], catch["Next"]
        else:
            result = {"Payload": answer}
            if "ResultSelector" in s:
                result = _fill(s["ResultSelector"], result, {})
        if path == "$":
            data = result
        elif path:
            data = {**data, path.removeprefix("$."): result}
        if "OutputPath" in s:
            data = _get(data, s["OutputPath"])
        state = state_next
    raise AssertionError(f"the machine never ends: {seen}")


# ---------- how long a seat is kept ----------
def test_wait_is_eta_plus_ten_minutes_longer_in_fog_shorter_in_demo(steps):
    assert steps.wait_seconds(20, 5000, False) == (30 * 60, False)
    assert steps.wait_seconds(20, 150, False) == (50 * 60, True)
    assert steps.wait_seconds(20, 5000, True) == (180, False)
    assert steps.wait_seconds(20, 150, True) == (300, True)
    assert steps.wait_seconds(-9, 5000, True) == (20, False)       # never shorter than 20 s
    assert steps.wait_seconds(20, None, False) == (30 * 60, False)  # no weather: no fog bonus


def test_compute_wait_reads_tonights_visibility(steps, sfn, monkeypatch):
    db.put_item(f"EVENT#{E}", "HOLD#g020", {"guestId": "g020", "state": "asking", "attempt": 1})
    out = steps.lambda_handler({"step": "compute_wait", "eventId": E, "guestId": "g020", "reply": {"etaMin": 20}})
    assert out["waitSeconds"] == 180 and out["fogExtended"] is False          # demo wedding: divided by 10
    calm_weather(monkeypatch, vis=150)
    out = steps.lambda_handler({"step": "compute_wait", "eventId": E, "guestId": "g020", "reply": {"etaMin": 20}})
    assert out["waitSeconds"] == 300 and out["fogExtended"] is True
    saved = hold("g020")
    assert (saved["state"], saved["etaMin"], saved["fogExtended"]) == ("waiting_eta", 20, True)
    assert datetime.fromisoformat(saved["until"]) > datetime.now(IST)


# ---------- the workflow ----------
def test_inspect_marks_vips_locked(steps, wedding):
    out = steps.lambda_handler({"step": "inspect", "eventId": E, "guestId": DADI})
    assert out == {"eventId": E, "guestId": DADI, "familyId": "sharma-1", "tableId": wedding[DADI]["tableId"],
                   "locked": True, "arrived": False, "askTimeout": 60, "attempt": 1}
    assert steps.lambda_handler({"step": "inspect", "eventId": E, "guestId": "g020"})["locked"] is False
    db.update_event(E, demoMode=False)
    import os
    os.environ["DEMO_MODE"] = "false"
    try:
        assert steps.lambda_handler({"step": "inspect", "eventId": E, "guestId": "g020"})["askTimeout"] == 600
    finally:
        os.environ["DEMO_MODE"] = "true"


def test_vip_seat_is_kept(steps, sfn, api):
    arrive_everyone_but(DADI)
    assert api("POST /events/{e}/holds:check-now")[1] == {"started": 1, "late": 1}
    seen, _, _ = run_machine(steps, sfn, DADI)
    assert seen == ["Inspect", "ArrivedOrVip", "MarkLocked", "Done"]
    assert hold(DADI)["state"] == "locked" and db.get_guest(E, DADI)["status"] == "expected"
    assert api("POST /events/{e}/holds:check-now")[1]["started"] == 0      # not asked again


def test_not_coming_releases_the_whole_family(steps, sfn, api, wedding):
    arrive_everyone_but(*SHARMAS)
    assert api("POST /events/{e}/holds:check-now")[1] == {"started": 4, "late": 4}
    assert [s["input"] for s in sfn.started] == [{"eventId": E, "guestId": g} for g in SHARMAS]
    assert api("POST /events/{e}/holds:check-now")[1]["started"] == 0      # once per guest
    for g in SHARMAS[1:]:       # the rest of the family is being asked too
        steps.lambda_handler({"step": "ask", "eventId": E, "guestId": g, "attempt": 1, "taskToken": f"tok-{g}",
                              "executionArn": "arn"})
    table = wedding["g020"]["tableId"]

    def sharma_ji_says_no(token, attempt):
        assert db.get_guest(E, "g020")["status"] == "held" and hold("g020")["taskToken"] == token
        assert reply(api, wedding["g020"]["token"], coming=False) == (200, {"state": "released"})

    seen, data, _ = run_machine(steps, sfn, "g020", on_ask=sharma_ji_says_no)
    assert seen == ["Inspect", "ArrivedOrVip", "Ask", "Replied", "Release", "Done"]
    assert data["release"] == {"released": True, "tableId": table, "offerId": f"offer-{table}"}
    # One answer was sent to every family member's workflow.
    assert sorted(tok for tok, _ in sfn.successes) == sorted(["token-g020-2", *(f"tok-{g}" for g in SHARMAS[1:])])
    assert all(out == {"coming": False, "etaMin": 30, "arrived": False} for _, out in sfn.successes)
    saved = db.get_guest(E, "g020")
    assert (saved["status"], saved["tableId"]) == ("released", None)
    assert "g020" not in db.get_plan(E, 1)["assign"] and "g021" in db.get_plan(E, 1)["assign"]
    assert hold("g020")["state"] == "released"
    assert reply(api, wedding["g020"]["token"], coming=True)[0] == 409       # too late to change the answer here
    steps.lambda_handler({"step": "release", "eventId": E, "guestId": "g021"})
    assert db.get_guest(E, "g021")["status"] == "released" and "g021" not in db.get_plan(E, 1)["assign"]


def test_coming_keeps_the_seat_then_asks_once_more_then_releases(steps, sfn, api, wedding):
    asked = []

    def coming_in_20(token, attempt):
        asked.append(attempt)
        if attempt == 1:
            assert reply(api, wedding["g030"]["token"], coming=True, etaMin=20) == (200, {"state": "waiting_eta"})

    db.put_item(f"EVENT#{E}", "HOLD#g030", {"guestId": "g030", "state": "asking", "attempt": 0})
    seen, data, waited = run_machine(steps, sfn, "g030", on_ask=coming_in_20)
    assert seen == ["Inspect", "ArrivedOrVip", "Ask", "Replied", "ComputeWait", "WaitForEta", "CheckArrived",
                    "ArrivedInTime", "NextAttempt", "Ask", "AfterNoReply", "Release", "Done"]
    assert asked == [1, 2] and waited == [180]
    assert db.get_guest(E, "g030")["status"] == "released" and hold("g030")["attempt"] == 2


def test_arriving_during_the_wait_keeps_the_seat(steps, sfn, api, wedding, load_app, make_api_event):
    checkin = load_app("checkin")
    db.put_item(f"EVENT#{E}", "HOLD#g030", {"guestId": "g030", "state": "asking", "attempt": 0})
    seen, _, _ = run_machine(
        steps, sfn, "g030",
        on_ask=lambda token, attempt: reply(api, wedding["g030"]["token"], coming=True, etaMin=45),
        on_wait=lambda: call(checkin, make_api_event, "POST /checkin", body={"token": wedding["g030"]["token"]}, sub=None))
    assert seen[-4:] == ["WaitForEta", "CheckArrived", "ArrivedInTime", "Done"]
    saved = db.get_guest(E, "g030")
    assert (saved["status"], saved["tableId"]) == ("arrived", wedding["g030"]["tableId"])
    assert hold("g030")["state"] == "arrived" and hold("g030")["etaMin"] == 45


def test_arriving_while_being_asked_ends_the_question(steps, sfn, wedding, load_app, make_api_event):
    checkin = load_app("checkin")
    db.put_item(f"EVENT#{E}", "HOLD#g030", {"guestId": "g030", "state": "asking", "attempt": 0})
    seen, _, _ = run_machine(
        steps, sfn, "g030",
        on_ask=lambda token, attempt: call(checkin, make_api_event, "POST /checkin",
                                           body={"token": wedding["g030"]["token"]}, sub=None))
    assert seen == ["Inspect", "ArrivedOrVip", "Ask", "Replied", "Done"]
    assert db.get_guest(E, "g030")["status"] == "arrived" and hold("g030")["state"] == "arrived"


def test_no_reply_twice_releases(steps, sfn, wedding):
    db.put_item(f"EVENT#{E}", "HOLD#g030", {"guestId": "g030", "state": "asking", "attempt": 0})
    seen, _, _ = run_machine(steps, sfn, "g030")
    assert seen == ["Inspect", "ArrivedOrVip", "Ask", "AfterNoReply", "NextAttempt", "Ask", "AfterNoReply",
                    "Release", "Done"]
    assert db.get_guest(E, "g030")["status"] == "released"


def test_someone_already_here_is_not_asked(steps, sfn, wedding):
    db.update_guest(E, "g030", status="arrived")
    assert run_machine(steps, sfn, "g030")[0] == ["Inspect", "ArrivedOrVip", "Done"]
    # ...and a guest who walks in between Inspect and Ask gets the answer sent for them.
    steps.lambda_handler({"step": "ask", "eventId": E, "guestId": "g030", "attempt": 1, "taskToken": "t9"})
    assert sfn.successes == [("t9", {"arrived": True, "coming": True, "etaMin": 0})]
    assert steps.lambda_handler({"step": "release", "eventId": E, "guestId": "g030"})["released"] is False
    assert db.get_guest(E, "g030")["tableId"] == wedding["g030"]["tableId"]


def test_release_works_with_the_real_standby_offer(steps, sfn, wedding, monkeypatch):
    monkeypatch.undo()                  # C's real offer_released_seat
    monkeypatch.setattr(clients, "sfn", lambda: sfn)
    calm_weather(monkeypatch)
    arrive_everyone_but("g030")
    out = steps.lambda_handler({"step": "release", "eventId": E, "guestId": "g030"})
    assert out["released"] is True and out["tableId"] == wedding["g030"]["tableId"]
    offers = db.query_prefix(f"EVENT#{E}", "OFFER#")
    assert out["offerId"] == (offers[0]["id"] if offers else None)


# ---------- reply API ----------
def test_reply_needs_an_open_question(api, wedding):
    token = wedding["g030"]["token"]
    assert reply(api, token, coming=True)[0] == 404
    db.put_item(f"EVENT#{E}", "HOLD#g030", {"guestId": "g030", "state": "waiting_eta", "attempt": 1},
                gsi1=(f"HOLDTOKEN#{token}", "HOLD"))
    assert reply(api, token, coming=True)[0] == 409
    assert reply(api, token, coming="yes")[0] == 400 and reply(api, token, coming=True, etaMin=999)[0] == 400


def test_reply_after_the_workflow_gave_up_is_a_409(api, sfn, wedding):
    token = wedding["g030"]["token"]
    db.put_item(f"EVENT#{E}", "HOLD#g030", {"guestId": "g030", "state": "asking", "attempt": 1, "taskToken": "old"},
                gsi1=(f"HOLDTOKEN#{token}", "HOLD"))
    sfn.fail_tokens.add("old")
    assert reply(api, token, coming=True)[0] == 409


def test_holds_list_hides_task_tokens_and_includes_offers(api, wedding):
    pk = f"EVENT#{E}"
    db.put_item(pk, "HOLD#g030", {"guestId": "g030", "familyId": "f", "tableId": "T09", "state": "asking",
                                  "attempt": 1, "taskToken": "secret", "executionArn": "arn", "updatedAt": "2"},
                gsi1=("HOLDTOKEN#x", "HOLD"))
    db.put_item(pk, "OFFER#o1", {"id": "o1", "tableId": "T09", "seats": 1, "offeredTo": ["g001"], "acceptedBy": None,
                                 "createdAt": "1", "expiresAt": "3"}, gsi1=("OFFER#o1", "OFFER"))
    status, out = api("GET /events/{e}/holds")
    assert status == 200 and "secret" not in json.dumps(out)
    assert out["holds"] == [{"guestId": "g030", "familyId": "f", "tableId": "T09", "state": "asking", "attempt": 1,
                             "executionArn": "arn", "updatedAt": "2"}]
    assert out["offers"][0]["id"] == "o1" and "PK" not in out["offers"][0]
    assert api("GET /events/{e}/holds", sub="someone-else")[0] == 403


def test_check_now_refuses_to_ask_the_whole_wedding(api, sfn, wedding):
    status, out = api("POST /events/{e}/holds:check-now")
    assert status == 409 and "Simulate arrivals" in out["error"] and sfn.started == []


def test_check_now_outside_demo_mode_goes_by_the_clock(api, sfn, wedding, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    now = datetime.now(IST)
    db.update_event(E, demoMode=False, date=now.strftime("%Y-%m-%d"))
    late, on_time = (now - timedelta(minutes=45)), (now + timedelta(minutes=10))
    if late.date() != now.date() or on_time.date() != now.date() or late.hour < 12:
        pytest.skip("too close to midnight or morning for this clock test")
    for g in db.list_guests(E):
        db.update_guest(E, g["id"], expectedArrival=(late if g["id"] in SHARMAS else on_time).strftime("%H:%M"))
    assert api("POST /events/{e}/holds:check-now")[1] == {"started": 4, "late": 4}


# ---------- schedules ----------
class FakeScheduler:
    def __init__(self, existing=()):
        self.created, self.updated, self.existing = [], [], set(existing)

    def create_schedule(self, **kw):
        if kw["Name"] in self.existing:
            raise ClientError({"Error": {"Code": "ConflictException", "Message": "exists"}}, "CreateSchedule")
        self.created.append(kw)

    def update_schedule(self, **kw):
        self.updated.append(kw)


@pytest.fixture
def schedule(load_app, wedding, monkeypatch):
    for key, value in {"SCHEDULE_GROUP": "kb-holds-test", "HOLD_CHECK_ARN": "arn:holdcheck",
                       "SCHEDULER_ROLE_ARN": "arn:role"}.items():
        monkeypatch.setenv(key, value)
    return load_app("holds", "schedule.py")


def test_hold_check_time_is_arrival_plus_30_min_and_rolls_past_midnight(schedule):
    from hold_common import hold_check_time
    assert hold_check_time("2026-12-19", "19:30").isoformat() == "2026-12-19T20:00:00+05:30"
    assert hold_check_time("2026-12-19", "23:45").isoformat() == "2026-12-20T00:15:00+05:30"
    assert hold_check_time("2026-12-19", "00:20").isoformat() == "2026-12-20T00:50:00+05:30"
    with pytest.raises(ValueError):
        hold_check_time("2026-12-19", "late")


def test_plan_ready_makes_one_schedule_per_guest(schedule, wedding, monkeypatch):
    fake = FakeScheduler(existing={"kb-edemo1-g021"})
    monkeypatch.setattr(clients, "scheduler", lambda: fake)
    monkeypatch.setenv("DEMO_MODE", "false")
    tomorrow = (datetime.now(IST) + timedelta(days=1)).strftime("%Y-%m-%d")
    db.update_event(E, date=tomorrow, demoMode=False)
    db.update_guest(E, "g022", status="arrived")
    db.update_guest(E, "g023", tableId=None)
    out = schedule.lambda_handler({"detail": {"eventId": E, "planVersion": 1, "mode": "full"}})
    vips = sum(g["vipLock"] for g in wedding.values())
    assert out == {"created": 60 - vips - 3, "updated": 1, "skipped": vips + 2, "failed": 0}
    by_name = {s["Name"]: s for s in fake.created}
    assert "kb-edemo1-g001" not in by_name and "kb-edemo1-g022" not in by_name and "kb-edemo1-g023" not in by_name
    s = by_name["kb-edemo1-g020"]
    assert s["ScheduleExpression"] == f"at({tomorrow}T20:00:00)" and s["ScheduleExpressionTimezone"] == "Asia/Kolkata"
    assert s["GroupName"] == "kb-holds-test" and s["ActionAfterCompletion"] == "DELETE" and s["State"] == "ENABLED"
    assert s["FlexibleTimeWindow"] == {"Mode": "OFF"}
    assert s["Target"] == {"Arn": "arn:holdcheck", "RoleArn": "arn:role",
                           "Input": json.dumps({"eventId": E, "guestId": "g020"})}
    assert [u["Name"] for u in fake.updated] == ["kb-edemo1-g021"]


def test_past_times_are_skipped_or_switched_off_in_demo(schedule, wedding, monkeypatch):
    fake = FakeScheduler()
    monkeypatch.setattr(clients, "scheduler", lambda: fake)
    db.update_event(E, date="2020-01-01", demoMode=False)
    monkeypatch.setenv("DEMO_MODE", "false")
    assert schedule.lambda_handler({"detail": {"eventId": E}})["created"] == 0
    db.update_event(E, demoMode=True)
    assert schedule.lambda_handler({"detail": {"eventId": E}})["created"] > 0
    assert {s["State"] for s in fake.created} == {"DISABLED"}      # shown in the console, can never fire


def test_hold_check_starts_the_workflow_only_for_late_seated_guests(load_app, wedding, sfn):
    check = load_app("holds", "hold_check.py")
    assert check.lambda_handler({"eventId": E, "guestId": "g020"}) == {"started": True}
    assert check.lambda_handler({"eventId": E, "guestId": "g020"}) == {"started": False}     # already running
    assert sfn.started[0]["stateMachineArn"] == "arn:seathold" and sfn.started[0]["name"].startswith("edemo1-g020-")
    assert hold("g020")["executionArn"].startswith("arn:exec:edemo1-g020-") and hold("g020")["GSI1PK"] == (
        f"HOLDTOKEN#{wedding['g020']['token']}")
    db.update_guest(E, "g021", status="arrived")
    db.update_guest(E, "g022", tableId=None)
    for g in ("g021", "g022", "nobody"):
        assert check.lambda_handler({"eventId": E, "guestId": g}) == {"started": False}
    # A finished hold from an earlier run does not block a guest who was seated again.
    db.update_item(f"EVENT#{E}", "HOLD#g020", state="released")
    assert check.lambda_handler({"eventId": E, "guestId": "g020"}) == {"started": True}
