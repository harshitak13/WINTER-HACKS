"""One-off: make the kiosk's fixed Hindi audio with Amazon Polly (Person B).

    python scripts/make_filler_audio.py

Needs AWS credentials with polly:SynthesizeSpeech. Commit the two mp3 files it writes.
"""
from __future__ import annotations

from pathlib import Path

import boto3

OUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "audio"
CLIPS = {
    "filler_hi.mp3": "एक सेकंड, देख रही हूँ…",
    "welcome_hi.mp3": "नमस्ते! बटन दबाइए और अपना नाम और सवाल बोलिए।",
}


def main() -> None:
    polly = boto3.client("polly", region_name="ap-south-1")
    OUT.mkdir(parents=True, exist_ok=True)
    for name, text in CLIPS.items():
        resp = polly.synthesize_speech(Text=text, VoiceId="Kajal", Engine="neural", LanguageCode="hi-IN",
                                       OutputFormat="mp3")
        (OUT / name).write_bytes(resp["AudioStream"].read())
        print(OUT / name)


if __name__ == "__main__":
    main()
