"""The 15 rule cases against real Bedrock. Costs a little money, so it is off by default.

PowerShell, from backend/:
    $env:RUN_LIVE="1"; $env:BEDROCK_MODEL_ID="<model or inference profile id>"; $env:AWS_PROFILE="<profile>"
    python -m pytest tests/test_rules_live.py -s
"""
import json
import os
from concurrent.futures import ThreadPoolExecutor

import pytest

from kb import clients

TARGET = 13


def _matches(want: dict, rule: dict, by_name: dict, feature_types: dict) -> bool:
    if rule["kind"] != want["kind"] or rule["hard"] != want["hard"]:
        return False
    if "guests" in want and set(rule["guests"]) != set(want["guests"]):
        return False
    includes = {by_name[g[1:]] if g.startswith("@") else g for g in want.get("includes", [])}
    if not includes <= set(rule["guests"]):
        return False
    if "featureType" in want and feature_types.get(rule.get("feature")) != want["featureType"]:
        return False
    return all(rule.get(k) == want[k] for k in ("feature", "tableId", "outOfSight") if k in want)


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("RUN_LIVE"), reason="set RUN_LIVE=1 to call real Bedrock")
def test_rules_live(load_app, repo_root, sample_event, monkeypatch):
    # conftest sets fake keys so nothing reaches AWS by accident; drop them here only.
    for var in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        if os.environ.get(var) == "testing":
            monkeypatch.delenv(var)
    clients.reset_cache()
    app = load_app("rules")
    guests, venue = sample_event["guests"], sample_event["event"]["venue"]
    by_name = {g["name"]: g["id"] for g in guests}
    feature_types = {f["id"]: f["type"] for f in venue["features"]}
    cases = json.loads((repo_root / "backend/prompts/tests/rules_cases.json").read_text("utf-8"))

    def run(case):
        try:
            return app.parse_text(case["text"], guests, venue, [])[0]
        except RuntimeError as exc:
            return str(exc)

    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(run, cases))
    passed = 0
    for case, rules in zip(cases, answers):
        good = isinstance(rules, list) and len(rules) == len(case["expect"]) and all(
            any(_matches(want, r, by_name, feature_types) for r in rules) for want in case["expect"])
        passed += good
        print(f"{'PASS' if good else 'FAIL'}  {case['text']}")
        if not good:
            print("      got:", json.dumps(rules, ensure_ascii=False))
    clients.reset_cache()
    print(f"score: {passed}/{len(cases)}")
    assert passed >= TARGET
