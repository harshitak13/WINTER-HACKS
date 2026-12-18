"""Dadi voice kiosk API (Person B). All routes are public.

POST /voice              { eventId, previousVoiceId? } -> { voiceId, uploadUrl, contentType }
GET  /voice/{id}         -> VoiceQuery (+ tableId and venue once answered, for the mini-map)
POST /voice/{id}/choose  { guestId } -> VoiceQuery

`previousVoiceId` lets someone ask a second question ("bahut thand hai") without
saying their name again: the server reuses the guest found a moment ago.
"""
from __future__ import annotations

import json
import os
import re
import time
from functools import lru_cache

import boto3
from botocore.config import Config

import answers
from kb import db
from kb.http import HttpError, body, handler, ok, path
from kb.models import new_id

CONTENT_TYPE = "audio/webm"
UPLOAD_SECONDS = 300
AUDIO_SECONDS = 3600
FOLLOW_UP_SECONDS = 180
_VOICE_ID = re.compile(r"^v[a-z0-9]{10}$")
_PUBLIC = ("id", "eventId", "status", "transcript", "intent", "guestId", "candidates", "answerText", "answerTextHi",
           "error", "tableId")


@lru_cache(maxsize=None)
def _s3():
    """Presigned URLs need the regional endpoint and SigV4: the global endpoint redirects
    for buckets outside us-east-1, and browsers drop the CORS preflight on a redirect."""
    region = os.environ.get("AWS_REGION", "ap-south-1")
    return boto3.client("s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
                        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))


def _load(voice_id: str) -> dict:
    item = db.get_item(f"VOICE#{voice_id}", "META") if _VOICE_ID.match(voice_id) else None
    if item is None:
        raise HttpError(404, "voice query not found")
    return item


def view(item: dict) -> dict:
    out = {k: item[k] for k in _PUBLIC if k in item}
    if item.get("audioKey") and item["status"] in ("done", "ask_which", "failed"):
        out["audioUrl"] = _s3().generate_presigned_url(
            "get_object", Params={"Bucket": os.environ["BUCKET_NAME"], "Key": item["audioKey"]}, ExpiresIn=AUDIO_SECONDS)
    if item["status"] == "done" and item.get("tableId"):
        event = db.get_event(item["eventId"])
        if event:
            out["venue"] = event["venue"]
    return out


def start(event) -> dict:
    b = body(event)
    e = b.get("eventId")
    if not isinstance(e, str) or db.get_event(e) is None:
        raise HttpError(404, "event not found")
    vid = new_id("v")
    item = {"id": vid, "eventId": e, "status": "uploaded", "createdAt": int(time.time())}
    prev = b.get("previousVoiceId")
    if isinstance(prev, str) and _VOICE_ID.match(prev):
        p = db.get_item(f"VOICE#{prev}", "META")
        if p and p["eventId"] == e and p.get("guestId") and time.time() - p.get("createdAt", 0) < FOLLOW_UP_SECONDS:
            item["previousGuestId"] = p["guestId"]
    db.put_item(f"VOICE#{vid}", "META", item, ttl_seconds=answers.TTL_SECONDS)
    url = _s3().generate_presigned_url(
        "put_object",
        Params={"Bucket": os.environ["BUCKET_NAME"], "Key": f"voice/in/{vid}.webm", "ContentType": CONTENT_TYPE},
        ExpiresIn=UPLOAD_SECONDS)
    print(json.dumps({"msg": "voice started", "eventId": e, "voiceId": vid}))
    return ok({"voiceId": vid, "uploadUrl": url, "contentType": CONTENT_TYPE}, 201)


def choose(event) -> dict:
    item = _load(path(event, "id"))
    guest_id = body(event).get("guestId")
    if item["status"] != "ask_which":
        raise HttpError(409, "this question is already answered")
    if guest_id not in [c["guestId"] for c in item.get("candidates") or []]:
        raise HttpError(400, "guestId must be one of the candidates")
    ev, guest = db.get_event(item["eventId"]), db.get_guest(item["eventId"], guest_id)
    if ev is None or guest is None:
        raise HttpError(404, "guest not found")
    return view(answers.answer(item["id"], ev, guest, item.get("intent", "table")))


@handler
def lambda_handler(event, context):
    route = event.get("routeKey", "")
    if route == "POST /voice":
        return start(event)
    if route == "GET /voice/{id}":
        return view(_load(path(event, "id")))
    if route == "POST /voice/{id}/choose":
        return choose(event)
    raise HttpError(404, f"no route {route}")
