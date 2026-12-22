"""Table QR feedback and alerts (Person D). moto DynamoDB; no real AWS."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from kb import db
from kb.seating.live import IST
from live_support import E, call, calm_weather, seed

T = "T14"


@pytest.fixture
def wedding(ddb, sample_event, monkeypatch):
    calm_weather(monkeypatch)
    return {g["id"]: g for g in seed(sample_event)}


@pytest.fixture
def alerts(load_app, wedding, monkeypatch):
    app = load_app("feedback", "alerts.py")
    app.suggested = []

    def fake_fixes(event, guests, plan, scores, table_id, counts, reporter_token=None):
        app.suggested.append({"tableId": table_id, "counts": dict(counts), "reporter": reporter_token,
                              "guests": len(guests), "plan": plan.get("version"), "tables": len(scores["tables"])})
        return [{"id": f"shawls-{table_id}", "kind": "shawls", "text": "Send 5 shawls", "textHi": "शॉल", "params": {},
                 "effort": 1, "needsConsent": False}]
    monkeypatch.setattr(app, "suggest_fixes", fake_fixes)
    return app


def report(kind, minutes_ago=0.0, token=None, table=T):
    ts = (datetime.now(IST) - timedelta(minutes=minutes_ago)).isoformat()
    db.put_item(f"EVENT#{E}", f"FB#{table}#{ts}", {"tableId": table, "type": kind, "token": token, "ts": ts})
    return {"eventName": "INSERT", "dynamodb": {"Keys": {"PK": {"S": f"EVENT#{E}"}, "SK": {"S": f"FB#{table}#{ts}"}}}}


def alert(table=T):
    return db.get_item(f"EVENT#{E}", f"ALERT#{table}")


def test_three_cold_reports_open_an_alert_with_fixes(alerts):
    records = [report("cold", m) for m in (2, 1, 0)]
    assert alerts.lambda_handler({"Records": records}) == {"tables": 1, "alerts": 1}
    saved = alert()
    assert saved["counts"] == {"cold": 3, "loud": 0, "access": 0} and saved["status"] == "open"
    assert [f["id"] for f in saved["fixes"]] == ["shawls-T14"] and saved["tableId"] == T and saved["updatedAt"]
    # The suggestions were made from the live wedding: guests, plan in force, this hour's scores.
    assert alerts.suggested == [{"tableId": T, "counts": {"cold": 3, "loud": 0, "access": 0}, "reporter": None,
                                 "guests": 60, "plan": 1, "tables": 40}]


def test_two_reports_are_not_enough(alerts):
    assert alerts.lambda_handler({"Records": [report("cold"), report("cold"), report("loud")]})["alerts"] == 0
    assert alert() is None and alerts.suggested == []


def test_one_access_report_is_enough_and_names_the_reporter(alerts, wedding):
    token = wedding["g001"]["token"]
    alerts.lambda_handler({"Records": [report("access", token=token)]})
    assert alert()["counts"] == {"cold": 0, "loud": 0, "access": 1} and alerts.suggested[0]["reporter"] == token


def test_old_reports_do_not_count(alerts):
    records = [report("cold", 11), report("cold", 12), report("cold", 0)]
    assert alerts.lambda_handler({"Records": records})["alerts"] == 0 and alert() is None
    alerts.lambda_handler({"Records": [report("cold", 3), report("cold", 5)]})
    assert alert()["counts"]["cold"] == 3


def test_an_open_alert_keeps_counting_and_a_handled_one_starts_fresh(alerts):
    alerts.lambda_handler({"Records": [report("loud", m) for m in (3, 2, 1)]})
    assert alert()["counts"]["loud"] == 3
    alerts.lambda_handler({"Records": [report("cold")]})
    assert alert()["counts"] == {"cold": 1, "loud": 3, "access": 0}
    # The coordinator applied a fix: the reports that led to it are settled.
    db.update_item(f"EVENT#{E}", f"ALERT#{T}", status="resolved",
                   updatedAt=datetime.now(IST).isoformat(timespec="seconds"))
    before = len(alerts.suggested)
    assert alerts.lambda_handler({"Records": [report("loud", -0.1)]})["alerts"] == 0
    assert alert()["status"] == "resolved" and len(alerts.suggested) == before
    alerts.lambda_handler({"Records": [report("loud", -0.2), report("loud", -0.3)]})
    assert alert()["status"] == "open" and alert()["counts"]["loud"] == 3


def test_stream_batches_are_grouped_by_table_and_ignore_other_items(alerts):
    records = [report("cold", table="T15") for _ in range(3)] + [report("access")]
    records.append({"eventName": "MODIFY", "dynamodb": {"Keys": {"PK": {"S": f"EVENT#{E}"}, "SK": {"S": "FB#T20#x"}}}})
    records.append({"eventName": "INSERT", "dynamodb": {"Keys": {"PK": {"S": f"EVENT#{E}"}, "SK": {"S": "GUEST#g001"}}}})
    assert alerts.lambda_handler({"Records": records}) == {"tables": 2, "alerts": 2}
    assert alert("T15")["counts"]["cold"] == 3 and alert("T14")["counts"]["access"] == 1 and alert("T20") is None


def test_real_fixes_for_a_cold_table(load_app, wedding):
    """Person C's suggest_fixes, unpatched: three cold reports at a real table bring shawls first."""
    app = load_app("feedback", "alerts.py")
    table = wedding["g030"]["tableId"]
    app.lambda_handler({"Records": [report("cold", table=table) for _ in range(3)]})
    fixes = alert(table)["fixes"]
    assert fixes[0]["kind"] == "shawls" and fixes[0]["effort"] == 1 and fixes[0]["textHi"]
    assert [f["effort"] for f in fixes] == sorted(f["effort"] for f in fixes)


# ---------- POST /events/{e}/tables/{t}/feedback ----------
@pytest.fixture
def api(load_app, wedding, make_api_event):
    app = load_app("feedback")
    return lambda t=T, **body: call(app, make_api_event, "POST /events/{e}/tables/{t}/feedback",
                                    path_params={"e": E, "t": t}, body=body, sub=None)


def test_feedback_endpoint(api, wedding):
    assert api(type="cold") == (200, {"ok": True})
    status, out = api(type="cold")
    assert status == 429 and out == {"error": "Thanks! We already got your report"}
    # Three phones on the same Wi-Fi are three reports; a guest's own link counts once.
    assert api(type="cold", device="phone-aaaaaaaa")[0] == 200 and api(type="cold", device="phone-bbbbbbbb")[0] == 200
    assert api(type="cold", device="phone-aaaaaaaa")[0] == 429
    token = wedding["g001"]["token"]
    assert api(type="access", token=token)[0] == 200 and api(type="loud", token=token, device="phone-cccccccc")[0] == 429
    saved = db.query_prefix(f"EVENT#{E}", f"FB#{T}#")
    assert [(r["type"], r["token"]) for r in saved] == [("cold", None)] * 3 + [("access", token)]
    assert api(type="hungry")[0] == 400 and api("T99", type="cold")[0] == 404 and api(type="cold", token=5)[0] == 400
