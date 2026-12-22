"""Guest page API and guest messages (Person D). moto DynamoDB; no real AWS."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from kb import clients, db, notify
from kb.seating.live import IST
from live_support import E, call, seed

DADI = "g001"


@pytest.fixture
def wedding(ddb, sample_event):
    return {g["id"]: g for g in seed(sample_event)}


@pytest.fixture
def page(load_app, wedding, make_api_event):
    app = load_app("guest_page")
    return lambda route, token, **kw: call(app, make_api_event, route, path_params={"token": token}, sub=None, **kw)


def test_view_has_table_landmark_and_only_own_details(page, wedding):
    dadi = wedding[DADI]
    status, view = page("GET /g/{token}", dadi["token"])
    assert status == 200
    assert view["guest"] == {k: dadi[k] for k in ("id", "name", "nameHi", "tableId", "leaving", "expectedArrival",
                                                  "status", "lang")}
    assert view["table"]["id"] == dadi["tableId"] and view["table"]["landmark"]
    assert view["event"] == {"id": E, "name": "Sharma–Verma Wedding", "date": "2026-12-19",
                             "venueName": "Rambagh Lawns, Jaipur", "dinnerStart": "20:30"}
    assert len(view["venue"]["tables"]) == 40 and view["ride"] is None and view["prompts"] == [] and view["hold"] is None
    assert "token" not in view["guest"] and "email" not in view["guest"]


def test_unknown_token_is_404(page):
    assert page("GET /g/{token}", "nope")[0] == 404


@pytest.mark.parametrize("bad", [{"leaving": "tomorrow"}, {"leaving": "25:00"}, {"leaving": "14:00"}, {"leaving": 5},
                                 {"expectedArrival": "soon"}, {"vipLock": True}, {"tableId": "T01"}])
def test_bad_changes_are_refused(page, wedding, bad):
    status, out = page("PATCH /g/{token}", wedding[DADI]["token"], body=bad)
    assert status == 400 and out["error"]
    assert db.get_guest(E, DADI)["leaving"] == "after_dinner" and db.get_event(E)["pendingChanges"] == 0


def test_leaving_time_is_saved_and_counts_as_a_pending_change(page, wedding):
    token = wedding[DADI]["token"]
    status, view = page("PATCH /g/{token}", token, body={"leaving": "after_pheras"})
    assert status == 200 and view["guest"]["leaving"] == "after_pheras"
    assert db.get_guest(E, DADI)["leaving"] == "after_pheras" and db.get_event(E)["pendingChanges"] == 1
    # Saving the same answer again changes nothing.
    page("PATCH /g/{token}", token, body={"leaving": "after_pheras"})
    assert db.get_event(E)["pendingChanges"] == 1
    view = page("PATCH /g/{token}", token, body={"leaving": "1:30", "expectedArrival": "21:05"})[1]
    assert (view["guest"]["leaving"], view["guest"]["expectedArrival"]) == ("01:30", "21:05")
    saved = db.get_guest(E, DADI)
    assert (saved["leaving"], saved["expectedArrival"]) == ("01:30", "21:05") and db.get_event(E)["pendingChanges"] == 2


def test_prompts_for_hold_offer_swap_and_move(page, wedding):
    dadi, pk = wedding[DADI], f"EVENT#{E}"
    soon = (datetime.now(IST) + timedelta(minutes=5)).isoformat(timespec="seconds")
    gone = (datetime.now(IST) - timedelta(minutes=5)).isoformat(timespec="seconds")
    db.put_item(pk, f"HOLD#{DADI}", {"guestId": DADI, "state": "asking", "attempt": 1, "tableId": dadi["tableId"],
                                     "taskToken": "secret", "executionArn": "arn", "updatedAt": soon})
    db.put_item(pk, "OFFER#o1", {"id": "o1", "tableId": "T21", "seats": 1, "offeredTo": [DADI, "g002"],
                                 "acceptedBy": None, "createdAt": soon, "expiresAt": soon})
    db.put_item(pk, "OFFER#o1b", {"id": "o1b", "tableId": "T21", "seats": 1, "offeredTo": [DADI], "acceptedBy": None,
                                  "createdAt": soon, "expiresAt": soon})       # same table: one banner
    db.put_item(pk, "OFFER#o2", {"id": "o2", "tableId": "T22", "seats": 1, "offeredTo": [DADI], "acceptedBy": None,
                                 "createdAt": gone, "expiresAt": gone})
    db.put_item(pk, "OFFER#o3", {"id": "o3", "tableId": "T23", "seats": 1, "offeredTo": [DADI], "acceptedBy": "g002",
                                 "createdAt": soon, "expiresAt": soon})
    db.put_item(pk, "OFFER#o4", {"id": "o4", "tableId": "T24", "seats": 1, "offeredTo": ["g002"], "acceptedBy": None,
                                 "createdAt": soon, "expiresAt": soon})
    db.put_item(pk, "SWAP#s1", {"id": "s1", "a": "g050", "b": DADI, "fromTable": "T14", "toTable": dadi["tableId"],
                                "state": "pending", "createdAt": soon})
    db.put_item(pk, "SWAP#s2", {"id": "s2", "a": DADI, "b": "g050", "fromTable": "T14", "toTable": "T02",
                                "state": "pending", "createdAt": soon})
    clients.table().update_item(Key={"PK": pk, "SK": "PLAN#0001"}, UpdateExpression="SET moved = :m",
                                ExpressionAttributeValues={":m": [DADI]})
    view = page("GET /g/{token}", dadi["token"])[1]
    by_type = {p["type"]: p for p in view["prompts"]}
    assert [p["type"] for p in view["prompts"]] == ["hold", "offer", "swap", "moved"]
    assert {k: v for k, v in by_type["offer"].items() if not k.startswith("text")} == {
        "type": "offer", "offerId": "o1", "tableId": "T21"}
    assert by_type["swap"]["swapId"] == "s1" and "Table 14" in by_type["swap"]["text"]
    assert "kyunki" in by_type["moved"]["text"] and all(p["textHi"] and p["textTe"] for p in view["prompts"])
    # The page learns how the hold is going, never the token that answers it.
    assert view["hold"]["state"] == "asking" and "secret" not in str(view)


def test_ride_shows_first_names_only(page, wedding):
    db.put_item(f"EVENT#{E}", "RIDES", {"advice": [], "rides": [
        {"id": "ride1", "guests": [DADI, "g002", "g003"], "leaveAt": "22:20", "gateId": "G1", "driverId": "g003",
         "area": "Malviya Nagar", "direction": "S", "distanceKm": 6.5, "fogAdvice": None}]})
    ride = page("GET /g/{token}", wedding[DADI]["token"])[1]["ride"]
    assert ride["leaveAt"] == "22:20" and ride["gateId"] == "G1"
    assert ride["companions"] == [wedding[g]["name"].split(" ")[0] for g in ("g002", "g003")]
    assert ride["driverName"] == wedding["g003"]["name"].split(" ")[0]
    assert page("GET /g/{token}", wedding["g010"]["token"])[1]["ride"] is None


# ---------- messages ----------
def guest(**kw):
    return {"id": "g020", "eventId": E, "token": "tok", "name": "Mukesh Sharma (Sharma ji)", "lang": "hi",
            "tableId": "T03", "email": "sharma@example.com", **kw}


def test_messages_are_hinglish_or_english_and_always_link_to_the_guest_page():
    link = "http://localhost:5173/g/tok"
    assert notify.guest_link("tok") == link
    subject, text = notify.message(guest(), "hold_ask")
    assert text == f"Sharma ji, aapki garam seat Table 3 par taiyaar hai 🔥 Kya aap aa rahe hain? {link}" and subject
    assert notify.message(guest(lang="en", name="Kamla Devi (Dadi)"), "hold_ask")[1].startswith(
        "Kamla ji, your warm seat at Table 3 is ready")
    assert "Table 21 par khaali hui hai" in notify.message(guest(), "offer", tableId="T21")[1]
    assert "Table 9 par hai: paas wali table" in notify.message(guest(), "moved", tableId="T09", reason="paas wali table")[1]
    assert "Swagat hai" in notify.message(guest(), "backup_seat", tableId="T38")[1]
    for kind in notify.KINDS:
        for lang in ("hi", "en"):
            assert notify.message(guest(lang=lang), kind, tableId="T05", swapId="s1", offerId="o1")[1].endswith(link)
    with pytest.raises(ValueError):
        notify.message(guest(), "spam")


def test_email_never_raises(monkeypatch):
    sent = []

    class Ses:
        def send_email(self, **kw):
            if "blocked" in kw["Destination"]["ToAddresses"][0]:
                raise RuntimeError("MessageRejected: Email address is not verified")
            sent.append(kw)

    monkeypatch.setattr(clients, "ses", lambda: Ses())
    assert notify.send_email(None, "s", "t") is False
    assert notify.send_email("blocked@example.com", "s", "t") is False
    assert notify.notify_guest(guest(), "hold_ask") is True
    assert sent[0]["Destination"] == {"ToAddresses": ["sharma@example.com"]} and "Table 3" in sent[0]["Message"]["Body"]["Text"]["Data"]
    assert notify.notify_guest(guest(email=None), "offer", tableId="T21") is False
