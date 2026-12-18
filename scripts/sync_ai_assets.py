"""Copy Person B's prompts and sample data into the Lambda folders that need them.

    python scripts/sync_ai_assets.py

Each Lambda is packaged from its own folder (CodeUri), so it can't read
backend/prompts or data/ directly. Edit the originals, run this, commit both.
backend/tests/test_ai_sample_data.py fails when a copy is out of date.
"""
from __future__ import annotations

import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FUNCTIONS = REPO / "backend" / "functions"
PROMPTS = REPO / "backend" / "prompts"

COPIES = [
    (REPO / "data" / "sample_event.json", FUNCTIONS / "guests" / "sample_event.json"),
    (REPO / "data" / "names_hi.json", FUNCTIONS / "guests" / "names_hi.json"),
    (PROMPTS / "clean_guests.md", FUNCTIONS / "guests" / "prompts" / "clean_guests.md"),
    (PROMPTS / "parse_rules.md", FUNCTIONS / "rules" / "prompts" / "parse_rules.md"),
    (PROMPTS / "explain.md", FUNCTIONS / "explain" / "prompts" / "explain.md"),
    (PROMPTS / "voice_intent.md", FUNCTIONS / "voice" / "prompts" / "voice_intent.md"),
]


def main() -> None:
    for src, dst in COPIES:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        print(f"{src.relative_to(REPO)} -> {dst.relative_to(REPO)}")


if __name__ == "__main__":
    main()
