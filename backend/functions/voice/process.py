"""S3 trigger on voice/in/ (Person B): recording -> transcript -> intent -> guest -> spoken answer.

The kiosk polls GET /voice/{id}, so every step writes its status to the VOICE# item.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.parse import unquote_plus

import answers
import lookup
from kb import bedrock, clients, db

HERE = Path(__file__).resolve().parent
TRANSCRIBE_SECONDS = 40
POLL_SECONDS = 1.5
MAX_BYTES = 2_000_000        # 8 s of opus is ~100 KB; the upload URL is public
INTENTS = ["table", "dinner", "ride", "cold", "photo", "other"]
NEEDS_GUEST = {"table", "ride", "cold"}

SCHEMA = {
    "type": "object", "required": ["intent"],
    "properties": {
        "name": {"type": ["string", "null"]}, "nameHi": {"type": ["string", "null"]},
        "relation": {"type": ["string", "null"]}, "refPerson": {"type": ["string", "null"]},
        "intent": {"type": "string", "enum": INTENTS},
    },
}


def _set(voice_id: str, **fields) -> None:
    db.update_item(f"VOICE#{voice_id}", "META", **fields)


def transcribe(voice_id: str, bucket: str, key: str) -> str:
    client = clients.transcribe()
    job, out_key = f"{voice_id}-{int(time.time())}", f"voice/tx/{voice_id}.json"
    client.start_transcription_job(
        TranscriptionJobName=job, LanguageCode="hi-IN", MediaFormat="webm",
        Media={"MediaFileUri": f"s3://{bucket}/{key}"}, OutputBucketName=bucket, OutputKey=out_key)
    deadline = time.time() + TRANSCRIBE_SECONDS
    while True:
        info = client.get_transcription_job(TranscriptionJobName=job)["TranscriptionJob"]
        if info["TranscriptionJobStatus"] == "COMPLETED":
            break
        if info["TranscriptionJobStatus"] == "FAILED":
            raise RuntimeError(f"transcription failed: {info.get('FailureReason', 'unknown')}")
        if time.time() > deadline:
            raise TimeoutError("transcription took too long")
        time.sleep(POLL_SECONDS)
    data = json.loads(clients.s3().get_object(Bucket=bucket, Key=out_key)["Body"].read())
    return " ".join(t["transcript"] for t in data["results"]["transcripts"]).strip()


def _word(v) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def find_guests(event_id: str, said: dict, previous_guest_id: str | None) -> list[dict]:
    name, name_hi = _word(said.get("name")), _word(said.get("nameHi"))
    relation, ref = _word(said.get("relation")), _word(said.get("refPerson"))
    if not (name or name_hi or relation or ref):
        # No new name: still the person who asked a moment ago at this kiosk, if any.
        g = db.get_guest(event_id, previous_guest_id) if previous_guest_id else None
        return [g] if g else []
    guests = db.list_guests(event_id)
    found = lookup.find(guests, name or name_hi, relation, ref)
    if not found and name and name_hi:
        found = lookup.find(guests, name_hi, relation, ref)
    return found


def process(voice_id: str, bucket: str, key: str) -> None:
    item = db.get_item(f"VOICE#{voice_id}", "META")
    if item is None:
        raise ValueError("unknown voice id")
    event = db.get_event(item["eventId"])
    if event is None:
        raise ValueError("event not found")
    _set(voice_id, status="transcribing")
    transcript = transcribe(voice_id, bucket, key)
    _set(voice_id, status="thinking", transcript=transcript)
    if not transcript:
        answers.say(voice_id, answers.NOT_FOUND, status="failed", error="no speech heard")
        return

    prompt = (HERE / "prompts" / "voice_intent.md").read_text(encoding="utf-8")
    said = bedrock.ask_json(prompt, f"<transcript>\n{transcript}\n</transcript>", SCHEMA, max_tokens=500)
    intent = said.get("intent") if said.get("intent") in INTENTS else "other"
    found = find_guests(event["id"], said, item.get("previousGuestId"))
    print(json.dumps({"msg": "voice understood", "eventId": event["id"], "voiceId": voice_id, "intent": intent,
                      "matches": len(found)}))

    if len(found) == 1 or intent not in NEEDS_GUEST:
        answers.answer(voice_id, event, found[0] if len(found) == 1 else None, intent)
    elif found:
        candidates = [{"guestId": g["id"], "name": g["name"], "hint": lookup.hint(g)} for g in found]
        answers.say(voice_id, answers.ask_which(found), status="ask_which", intent=intent, candidates=candidates)
    else:
        answers.say(voice_id, answers.NOT_FOUND, status="failed", intent=intent, error="name not found")


def lambda_handler(event, context=None):
    for record in event.get("Records", []):
        bucket = record["s3"]["bucket"]["name"]
        key = unquote_plus(record["s3"]["object"]["key"])
        voice_id = Path(key).stem
        # S3 can deliver an event twice, and the upload URL works for 5 minutes: answer each id once.
        if not db.put_item_if_absent(f"VOICE#{voice_id}", "LOCK", {}, ttl_seconds=answers.TTL_SECONDS):
            continue
        try:
            if record["s3"]["object"].get("size", 0) > MAX_BYTES:
                raise ValueError("recording is too large")
            process(voice_id, bucket, key)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"level": "error", "msg": "voice failed", "voiceId": voice_id,
                              "bucket": os.environ.get("BUCKET_NAME"), "error": f"{type(exc).__name__}: {exc}"[:500]}))
            if db.get_item(f"VOICE#{voice_id}", "META"):
                _set(voice_id, status="failed", error=f"{type(exc).__name__}: {exc}"[:200])
    return {"ok": True}
