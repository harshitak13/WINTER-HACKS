"""Solve a sample file on your laptop, no AWS (Person C).

    cd backend/functions
    python -m solver.run_local ../../data/sample_event.json [--live-weather] [--time 20] [--workers 8]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "layers" / "common"))

from kb import scoring, weather  # noqa: E402
from solver.solve import solve  # noqa: E402


def scores_for(event: dict, live: bool = False) -> dict[int, dict]:
    loc = event["venue"]["location"]
    wx = weather.hourly(loc["lat"], loc["lng"], event["date"]) if live else weather.fallback_night()
    return {h: scoring.compute(event["venue"], wx, h) for h in range(18, 27)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--live-weather", action="store_true")
    ap.add_argument("--time", type=float, default=20)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    event, guests = data["event"], [g for g in data["guests"] if g["rsvp"] != "no"]
    scores = scores_for(event, args.live_weather)
    plan = solve(event, guests, data["rules"], scores, time_limit=args.time, workers=args.workers)

    tables = defaultdict(list)
    for g in guests:
        tables[plan["assign"][g["id"]]].append(g)
    for t in event["venue"]["tables"]:
        s, here = scores[22]["tables"][t["id"]], tables[t["id"]]
        tags = " ".join(k for k in ("locked", "buffer", "singles") if t[k])
        print(f"{t['id']} {len(here):2}/{t['seats']}  {s['warmth']:5.1f}C {s['noise']:4.0f}dB smoke {s['smoke']:.2f}  "
              f"{', '.join(sorted({g['familyId'] for g in here}))}  {tags}")
    for gid in ("g001", "g010", "g011", "g030"):
        if gid in plan["assign"]:
            print(gid, plan["assign"][gid], "; ".join(plan["reasons"][gid]))
    print("extra chairs:", plan["extraChairs"] or "none")
    print("relaxed:", plan["relaxed"], json.dumps(plan["metrics"]))


if __name__ == "__main__":
    main()
