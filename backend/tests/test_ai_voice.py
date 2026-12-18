"""Dadi voice kiosk: lookup, answers, API and the S3-triggered pipeline (AWS faked)."""
import io
import json
import sys
import types

import pytest

pytest.importorskip("rapidfuzz", reason="pip install -r functions/voice/requirements.txt")

import answers  # noqa: E402  (functions/voice is on sys.path, see conftest)
import lookup  # noqa: E402

from kb import bedrock, clients, db  # noqa: E402

E = "e123456"


@pytest.fixture
def guests(sample_event):
    return [{**g, "eventId": E, "tableId": "T07" if g["id"] == "g001" else g["tableId"]} for g in sample_event["guests"]]


@pytest.fixture
def event(sample_event):
    return {**sample_event["event"], "id": E, "ownerSub": "user-1"}


@pytest.fixture
def dadi(guests):
    return next(g for g in guests if g["id"] == "g001")


@pytest.fixture
def feedback(monkeypatch):
    """Stands in for Person D's kb.feedback."""
    calls = []
    mod = types.ModuleType("kb.feedback")
    mod.record_feedback = lambda *a: calls.append(a) or True
    monkeypatch.setitem(sys.modules, "kb.feedback", mod)
    monkeypatch.setattr("kb.feedback", mod, raising=False)
    return calls


# ---------- lookup ----------
def _ids(*a, **k):
    return [g["id"] for g in lookup.find(*a, **k)]


@pytest.mark.parametrize("args", [
    ("Kamla", "saas", "Sunita"), ("Kamla",), ("Kamala", None, None), ("कमला",), ("Kamla ji",), ("Kamla Devi",),
    (None, "saas", "Sunita"), (None, "dadi"), ("Dadi",),
])
def test_find_dadi(guests, args):
    assert _ids(guests, *args) == ["g001"]


def test_find_others(guests):
    assert _ids(guests, "Bunty mama") == ["g010"] and _ids(guests, "बंटी") == ["g010"]
    assert _ids(guests, "Rohit") == ["g030"]
    assert len(_ids(guests, "Sunil")) > 1 or len(_ids(guests, "Pushpa")) > 1      # common names need a choice
    assert len(_ids(guests, "Seema")) <= 3
    assert _ids(guests, "Xyzzy") == [] == _ids(guests, None) == _ids(guests, None, "saas")


def test_ref_person_picks_the_family():
    def g(i, name, fam, age, gender):
        return {"id": i, "name": name, "nameHi": "", "familyId": fam, "age": age, "gender": gender}
    people = [g("g1", "Asha Rao", "rao-1", 70, "f"), g("g2", "Asha Das", "das-1", 68, "f"), g("g3", "Nita Das", "das-1", 40, "f"),
              g("g4", "Asha Jain", "jain-1", 20, "f")]
    assert _ids(people, "Asha") == ["g1", "g2", "g4"]
    assert _ids(people, "Asha", "saas", "Nita") == ["g2"]
    assert _ids(people, "Asha", "dadi") == ["g1", "g2"]
    assert _ids(people, "Asha", "saas", "Nobody") == ["g1", "g2", "g4"]
    assert lookup.hint(people[0]) == "Rao family, 70 saal"


# ---------- answers ----------
def test_table_answer(event, dadi):
    text, hi = answers.build(event, dadi, "table")
    assert text.startswith("Kamla ji, aapka table 7 hai") and "stage ke right mein" in text
    assert hi.startswith("कमला जी, आपका टेबल सात है") and "स्टेज के दाईं ओर" in hi
    assert not any(c.isascii() and c.isalnum() for c in hi)          # Polly reads every word in Hindi
    assert answers.build(event, {**dadi, "tableId": None}, "table") == answers.NO_TABLE
    assert answers.build(event, None, "table") == answers.NOT_FOUND


def test_every_table_has_a_hindi_landmark(event, dadi):
    for t in event["venue"]["tables"]:
        hi = answers.build(event, {**dadi, "tableId": t["id"]}, "table")[1]
        assert "स्टेज" in hi and answers.number_hi(int(t["id"][1:])) in hi


def test_number_words():
    assert len(answers._HI) == 61 and len(set(answers._HI)) == 61
    assert [answers.number_hi(n) for n in (3, 12, 29, 30, 40, 50, 60, 75)] == \
        ["तीन", "बारह", "उनतीस", "तीस", "चालीस", "पचास", "साठ", "75"]


@pytest.mark.parametrize("hhmm,hi", [
    ("20:30", "रात साढ़े आठ बजे"), ("01:30", "रात डेढ़ बजे"), ("14:30", "दोपहर ढाई बजे"), ("19:15", "शाम सवा सात बजे"),
    ("12:45", "दोपहर पौने एक बजे"), ("22:00", "रात दस बजे"), ("22:20", "रात दस बजकर बीस मिनट पर"), ("00:00", "रात बारह बजे")])
def test_time_words(hhmm, hi):
    assert answers.time_words(hhmm)[1] == hi


def test_dinner_photo_other(event, dadi, guests):
    rohit = next(g for g in guests if g["id"] == "g030")
    assert "bujurgon" in answers.build(event, dadi, "dinner")[0]
    assert "bujurgon" not in answers.build(event, rohit, "dinner")[0]
    assert "साढ़े आठ" in answers.build(event, None, "dinner")[1]
    assert "स्टेज" in answers.build(event, None, "photo")[1] and "कोऑर्डिनेटर" in answers.build(event, None, "other")[1]


def test_ride_answer(ddb, event, dadi, guests):
    assert answers.build(event, dadi, "ride")[0] == "Gaadi ki jaankari coordinator denge."
    db.put_guests(guests[:20])
    ride = {"id": "x", "guests": ["g001", "g010"], "leaveAt": "22:00", "gateId": "G1", "driverId": "g010"}
    db.put_item(f"EVENT#{E}", "RIDES", {"rides": [ride], "advice": []}, ttl_seconds=120)
    text, hi = answers.build(event, dadi, "ride")
    assert text == "Aapki gaadi raat 10:00 baje Gate 1 se niklegi, Rajesh ke saath."
    assert hi == "आपकी गाड़ी रात दस बजे गेट एक से निकलेगी, राजेश के साथ।"
    driver = next(g for g in guests if g["id"] == "g010")
    assert "aap chala rahe" in answers.build(event, driver, "ride")[0]


def test_cold_reports_for_the_table(event, dadi, feedback):
    text, hi = answers.build(event, dadi, "cold")
    assert feedback == [(E, "T07", "cold", dadi["token"], None)]
    assert "shawl" in text and "सात" in hi


def test_cold_does_not_promise_a_shawl_when_recording_fails(event, dadi, monkeypatch):
    mod = types.ModuleType("kb.feedback")                            # no record_feedback in it
    monkeypatch.setitem(sys.modules, "kb.feedback", mod)
    assert "shawl" not in answers.build(event, dadi, "cold")[0]


# ---------- API + pipeline ----------
class FakeAws:
    def __init__(self, transcript):
        self.transcript, self.objects, self.polls, self.spoken = transcript, {}, 0, []

    def start_transcription_job(self, **kw):
        assert kw["LanguageCode"] == "hi-IN" and kw["MediaFormat"] == "webm" and kw["OutputKey"].startswith("voice/tx/")

    def get_transcription_job(self, **kw):
        self.polls += 1
        return {"TranscriptionJob": {"TranscriptionJobStatus": "COMPLETED" if self.polls > 1 else "IN_PROGRESS"}}

    def get_object(self, **kw):
        return {"Body": io.BytesIO(json.dumps({"results": {"transcripts": [{"transcript": self.transcript}]}}).encode())}

    def put_object(self, **kw):
        self.objects[kw["Key"]] = kw

    def synthesize_speech(self, **kw):
        if kw["VoiceId"] == "Kajal":
            raise RuntimeError("neural not available")
        self.spoken.append(kw["Text"])
        return {"AudioStream": io.BytesIO(b"mp3")}


@pytest.fixture
def kiosk(load_app, ddb, event, guests, make_api_event, monkeypatch, feedback):
    api, proc = load_app("voice", "api.py"), load_app("voice", "process.py")
    monkeypatch.setattr(proc, "POLL_SECONDS", 0)
    db.put_event(event)
    db.put_guests(guests)

    def call(route, body=None, vid=None):
        r = api.lambda_handler(make_api_event(route, path_params={"id": vid} if vid else None, body=body, sub=None), None)
        return r["statusCode"], json.loads(r["body"])

    def ask(transcript, said, previous=None, size=1000):
        aws = FakeAws(transcript)
        for name in ("transcribe", "polly", "s3"):
            monkeypatch.setattr(clients, name, lambda: aws)
        monkeypatch.setattr(bedrock, "ask_json", lambda *a, **k: said)
        status, started = call("POST /voice", {"eventId": E, "previousVoiceId": previous})
        assert status == 201 and started["contentType"] == "audio/webm"
        vid = started["voiceId"]
        record = {"s3": {"bucket": {"name": "kb-data-test"}, "object": {"key": f"voice/in/{vid}.webm", "size": size}}}
        proc.lambda_handler({"Records": [record, record]})           # S3 may deliver twice
        assert len(aws.spoken) <= 1
        return vid, call("GET /voice/{id}", vid=vid)[1]
    ask.call, ask.feedback = call, feedback
    return ask


def test_upload_url_is_regional_and_plain(kiosk):
    url = kiosk.call("POST /voice", {"eventId": E})[1]["uploadUrl"]
    assert url.startswith("https://kb-data-test.s3.ap-south-1.amazonaws.com/voice/in/v")
    assert "X-Amz-Signature" in url and "checksum" not in url.lower()
    assert kiosk.call("POST /voice", {"eventId": "enope12"})[0] == 404
    assert kiosk.call("GET /voice/{id}", vid="vnope")[0] == 404


def test_kamla_asks_for_her_table_then_says_she_is_cold(kiosk):
    vid, v = kiosk("मैं कमला मेरा टेबल कहां है", {"name": "Kamla", "nameHi": "कमला", "intent": "table"})
    assert (v["status"], v["guestId"], v["tableId"], v["intent"]) == ("done", "g001", "T07", "table")
    assert "सात" in v["answerTextHi"] and f"voice/out/{vid}.mp3" in v["audioUrl"] and v["venue"]["tables"]
    assert not {"PK", "SK", "ttl", "audioKey", "previousGuestId"} & set(v)
    _, v = kiosk("बहुत ठंड लग रही है", {"intent": "cold"}, previous=vid)
    assert v["status"] == "done" and v["guestId"] == "g001" and len(kiosk.feedback) == 1


def test_same_name_asks_which(kiosk, guests):
    by_first = {}
    for g in guests:
        by_first.setdefault(g["name"].split()[0], []).append(g["id"])
    name = next(n for n, ids in by_first.items() if 2 <= len(ids) <= 3 and len(lookup.find(guests, n)) == len(ids))
    vid, v = kiosk("...", {"name": name, "intent": "table"})
    assert v["status"] == "ask_which" and len(v["candidates"]) >= 2 and "आप कौन हैं" in v["answerTextHi"]
    assert v["candidates"][0]["hint"].endswith("saal") and v["audioUrl"]
    assert kiosk.call("POST /voice/{id}/choose", {"guestId": "g001"}, vid)[0] == 400
    status, done = kiosk.call("POST /voice/{id}/choose", {"guestId": v["candidates"][1]["guestId"]}, vid)
    assert status == 200 and done["status"] == "done" and done["guestId"] == v["candidates"][1]["guestId"]
    assert kiosk.call("POST /voice/{id}/choose", {"guestId": v["candidates"][0]["guestId"]}, vid)[0] == 409


def test_failures_are_spoken_or_recorded(kiosk):
    _, v = kiosk("कुछ", {"name": "Xyzzy", "intent": "table"})
    assert v["status"] == "failed" and v["answerTextHi"] == answers.NOT_FOUND[1] and v["audioUrl"]
    _, v = kiosk("बहुत ठंड", {"intent": "cold"})                     # no name, nobody asked before
    assert v["status"] == "failed" and kiosk.feedback == []
    assert kiosk("", {})[1]["error"] == "no speech heard"
    assert "too large" in kiosk("x", {}, size=10**8)[1]["error"]
    _, v = kiosk("खाना कब", {"intent": "dinner"})                     # dinner needs no name
    assert v["status"] == "done" and v["guestId"] is None
