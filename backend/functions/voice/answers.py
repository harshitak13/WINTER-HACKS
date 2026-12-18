"""What the kiosk says back (Person B).

build(event, guest, intent) -> (Hinglish text, Hindi text for Polly and the big screen)
speak(voice_id, text)       -> S3 key of the mp3
answer(...)                 -> build + speak + save on the VOICE# item
"""
from __future__ import annotations

import json
import os
import re

from kb import clients, db
from kb.geometry import nearest_feature

TTL_SECONDS = 24 * 3600
ELDER_AGE = 65
NEAR_METRES = 8.0

# 0..60: enough for tables, gates, hours and minutes.
_HI = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
       "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस "
       "सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास "
       "पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ").split()

# type -> (Hinglish, Hindi), used as "… ke paas" / "… के पास"
_PLACES = {
    "heater": ("heater", "हीटर"), "angithi": ("angithi", "अंगीठी"), "bonfire": ("alaav", "अलाव"),
    "washroom": ("washroom", "शौचालय"), "buffet": ("khane ke counter", "खाने के काउंटर"),
    "dj_speaker": ("DJ", "डीजे"), "dance_floor": ("dance floor", "डांस फ्लोर"), "gate": ("gate", "गेट"),
    "entrance_kiosk": ("is kiosk", "इस कियोस्क"), "mandap": ("mandap", "मंडप"), "stage": ("stage", "स्टेज"),
    "pillar": ("khambe", "खंभे"), "ramp": ("ramp", "रैंप"),
}

NOT_FOUND = ("Maaf kijiye, naam samajh nahi aaya. Kripya dobara boliye.",
             "माफ़ कीजिए, नाम समझ नहीं आया। कृपया दोबारा बोलिए।")
NO_TABLE = ("Aapka table abhi tay nahi hua, kripya coordinator se milein.",
            "आपका टेबल अभी तय नहीं हुआ, कृपया कोऑर्डिनेटर से मिलें।")


# ---------- words ----------
def number_hi(n: int) -> str:
    return _HI[n] if 0 <= n < len(_HI) else str(n)


def _digits(label: str) -> int | None:
    m = re.search(r"\d+", label or "")
    return int(m.group()) if m else None


def _label(raw: str) -> tuple[str, str]:
    """"T07" -> ("7", "सात"); ids without a number are read as they are."""
    n = _digits(raw)
    return (str(n), number_hi(n)) if n is not None else (raw, raw)


def time_words(hhmm: str) -> tuple[str, str]:
    """"20:30" -> ("raat 8:30 baje", "रात साढ़े आठ बजे")."""
    h, m = (int(x) for x in hhmm.split(":"))
    if 4 <= h < 12:
        part = ("subah", "सुबह")
    elif 12 <= h < 16:
        part = ("dopahar", "दोपहर")
    elif 16 <= h < 20:
        part = ("shaam", "शाम")
    else:
        part = ("raat", "रात")
    h12 = h % 12 or 12
    following = h12 % 12 + 1
    if m == 0:
        words = f"{number_hi(h12)} बजे"
    elif m == 30 and h12 in (1, 2):
        words = {1: "डेढ़ बजे", 2: "ढाई बजे"}[h12]
    elif m == 30:
        words = f"साढ़े {number_hi(h12)} बजे"
    elif m == 15:
        words = f"सवा {number_hi(h12)} बजे"
    elif m == 45:
        words = f"पौने {number_hi(following)} बजे"
    else:
        words = f"{number_hi(h12)} बजकर {number_hi(m)} मिनट पर"
    return f"{part[0]} {h12}:{m:02d} baje", f"{part[1]} {words}"


def first_names(guest: dict) -> tuple[str, str]:
    def first(full: str) -> str:
        return (re.sub(r"\(.*?\)", "", full).split() or [full])[0]
    return first(guest["name"]), first(guest.get("nameHi") or guest["name"])


def landmark(table: dict, venue: dict) -> tuple[str, str]:
    """("heater ke paas, stage ke left mein", "हीटर के पास, स्टेज के बाईं ओर"). Same sides as kb.geometry.landmark_text."""
    en, hi = [], []
    near, d = nearest_feature(table["x"], table["y"], venue, [t for t in _PLACES if t != "stage"])
    if near is not None and d <= NEAR_METRES:
        a, b = _PLACES[near["type"]]
        en.append(f"{a} ke paas")
        hi.append(f"{b} के पास")
    stage, _ = nearest_feature(table["x"], table["y"], venue, ["stage"])
    if stage is not None and stage.get("w"):
        if table["x"] < stage["x"]:
            side = ("ke left mein", "के बाईं ओर")
        elif table["x"] > stage["x"] + stage["w"]:
            side = ("ke right mein", "के दाईं ओर")
        else:
            side = ("ke saamne", "के सामने")
        en.append(f"stage {side[0]}")
        hi.append(f"स्टेज {side[1]}")
    return ", ".join(en), ", ".join(hi)


# ---------- one function per intent ----------
def _table(event: dict, guest: dict) -> tuple[str, str]:
    name, name_hi = first_names(guest)
    t = next((t for t in event["venue"]["tables"] if t["id"] == guest["tableId"]), None)
    if t is None:
        return NO_TABLE
    n, n_hi = _label(t["id"])
    where, where_hi = landmark(t, event["venue"])
    return (f"{name} ji, aapka table {n} hai{', ' + where if where else ''}.",
            f"{name_hi} जी, आपका टेबल {n_hi} है{', ' + where_hi if where_hi else ''}।")


def _dinner(event: dict, guest: dict | None) -> tuple[str, str]:
    at, at_hi = time_words(event["dinnerStart"])
    if guest is not None and guest["age"] >= ELDER_AGE:
        return (f"Khana {at} lagega, pehle bujurgon ko.", f"खाना {at_hi} लगेगा, पहले बुज़ुर्गों को।")
    return f"Khana {at} lagega.", f"खाना {at_hi} लगेगा।"


def _ride(event: dict, guest: dict) -> tuple[str, str]:
    cache = db.get_item(f"EVENT#{event['id']}", "RIDES") or {}
    ride = next((r for r in cache.get("rides") or [] if guest["id"] in r["guests"]), None)
    if ride is None:
        return "Gaadi ki jaankari coordinator denge.", "गाड़ी की जानकारी कोऑर्डिनेटर देंगे।"
    at, at_hi = time_words(ride["leaveAt"])
    gate, gate_hi = _label(ride["gateId"])
    text, text_hi = f"Aapki gaadi {at} Gate {gate} se", f"आपकी गाड़ी {at_hi} गेट {gate_hi} से"
    if ride.get("driverId") == guest["id"]:
        return f"{text} niklegi, gaadi aap chala rahe hain.", f"{text_hi} निकलेगी, गाड़ी आप चला रहे हैं।"
    driver = db.get_guest(event["id"], ride["driverId"]) if ride.get("driverId") else None
    if driver:
        d, d_hi = first_names(driver)
        return f"{text} niklegi, {d} ke saath.", f"{text_hi} निकलेगी, {d_hi} के साथ।"
    return f"{text} niklegi. Cab bulayi jayegi.", f"{text_hi} निकलेगी। कैब बुलाई जाएगी।"


def _cold(event: dict, guest: dict) -> tuple[str, str]:
    n, n_hi = _label(guest["tableId"])
    try:
        from kb.feedback import record_feedback      # Person D's module; may not be merged yet
        # False means "already reported a moment ago": help is on its way either way.
        record_feedback(event["id"], guest["tableId"], "cold", guest["token"], None)
    except Exception as exc:  # noqa: BLE001
        # Don't promise a shawl nobody was asked to bring.
        print(json.dumps({"level": "error", "msg": "cold report not recorded", "eventId": event["id"],
                          "error": str(exc)[:300]}))
        return ("Thand ki baat kripya paas ke coordinator ko bhi batayein.",
                "ठंड की बात कृपया पास के कोऑर्डिनेटर को भी बताएँ।")
    return f"Main abhi shawl bhijwa rahi hoon. Table {n} par.", f"मैं अभी शॉल भिजवा रही हूँ। टेबल {n_hi} पर।"


def build(event: dict, guest: dict | None, intent: str) -> tuple[str, str]:
    """`guest` may be None for questions that don't depend on who is asking."""
    if intent == "dinner":
        return _dinner(event, guest)
    if intent == "photo":
        return ("Photo stage par hogi, coordinator aapko bula lenge.", "फ़ोटो स्टेज पर होगी, कोऑर्डिनेटर आपको बुला लेंगे।")
    if intent == "other":
        return ("Iske liye kripya coordinator se milein. Aap table, khana ya gaadi ke baare mein pooch sakte hain.",
                "इसके लिए कृपया कोऑर्डिनेटर से मिलें। आप टेबल, खाना या गाड़ी के बारे में पूछ सकते हैं।")
    if guest is None:
        return NOT_FOUND
    if intent == "ride":
        return _ride(event, guest)
    if not guest.get("tableId"):
        return NO_TABLE
    return _cold(event, guest) if intent == "cold" else _table(event, guest)


def ask_which(candidates: list[dict]) -> tuple[str, str]:
    names = [re.sub(r"\s*\(.*?\)", "", g["name"]) for g in candidates]
    names_hi = [re.sub(r"\s*\(.*?\)", "", g.get("nameHi") or g["name"]) for g in candidates]
    return f"Aap kaun hain? {' ya '.join(names)}?", f"आप कौन हैं? {' या '.join(names_hi)}?"


# ---------- speech + saving ----------
def speak(voice_id: str, text_hi: str) -> str:
    polly = clients.polly()
    base = {"Text": text_hi, "LanguageCode": "hi-IN", "OutputFormat": "mp3"}
    try:
        resp = polly.synthesize_speech(VoiceId="Kajal", Engine="neural", **base)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"level": "warn", "msg": "Kajal failed, using Aditi", "voiceId": voice_id, "error": str(exc)[:200]}))
        resp = polly.synthesize_speech(VoiceId="Aditi", Engine="standard", **base)
    key = f"voice/out/{voice_id}.mp3"
    clients.s3().put_object(Bucket=os.environ["BUCKET_NAME"], Key=key, Body=resp["AudioStream"].read(),
                            ContentType="audio/mpeg")
    return key


def say(voice_id: str, text: tuple[str, str], **fields) -> dict:
    """Save the answer with its audio. A Polly failure still shows the text."""
    try:
        fields["audioKey"] = speak(voice_id, text[1])
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"level": "error", "msg": "no audio", "voiceId": voice_id, "error": str(exc)[:300]}))
    return db.update_item(f"VOICE#{voice_id}", "META", answerText=text[0], answerTextHi=text[1], **fields)


def answer(voice_id: str, event: dict, guest: dict | None, intent: str) -> dict:
    return say(voice_id, build(event, guest, intent), status="done", intent=intent,
               guestId=guest["id"] if guest else None, tableId=guest.get("tableId") if guest else None)
