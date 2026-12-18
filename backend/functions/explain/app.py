"""Explain step of C's state machines (Person B). Not an HTTP function.

{eventId, planVersion, guestIds} -> {ok: true, count}

Writes one Hinglish line per guest into plan.explanations. Explanations are a nice
extra, so a Bedrock failure never fails the plan: those guests get a template line.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from concurrent.futures import TimeoutError as FuturesTimeout
from pathlib import Path

from kb import bedrock, clients, db
from kb.geometry import landmark_text

HERE = Path(__file__).resolve().parent
BATCH = 40
MAX_GUESTS = 200
SCORE_HOUR = 21
AI_BUDGET_SECONDS = 200     # must finish in < 4 min

SCHEMA = {
    "type": "object", "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "required": ["guestId", "text"],
        "properties": {"guestId": {"type": "string"}, "text": {"type": "string"}}}}},
}


def _warmth_word(table_id: str, scores: dict) -> str:
    """Where this table stands among all tables tonight."""
    warm = sorted(s["warmth"] for s in scores.values())
    mine = scores[table_id]["warmth"]
    if mine >= warm[len(warm) * 2 // 3]:
        return "one of the warmest tables"
    return "average" if mine >= warm[len(warm) // 3] else "cooler than most tables"


def build_facts(event: dict, plan: dict, guests: list[dict], scores: dict | None, guest_ids: list[str]) -> list[dict]:
    """What the model may use for each guest. Guests without a table are left out."""
    by_id = {g["id"]: g for g in guests}
    tables = {t["id"]: t for t in event["venue"]["tables"]}
    table_scores = (scores or {}).get("tables") or {}
    assign = plan.get("assign") or {}
    moved = set(plan.get("moved") or [])
    facts = []
    for gid in guest_ids:
        g, t = by_id.get(gid), tables.get(assign.get(gid))
        if g is None or t is None:
            continue
        f = {
            "guestId": gid, "name": g["name"], "age": g["age"], "needs": g["needs"], "leaving": g["leaving"],
            "table": t["id"], "where": landmark_text(t, event["venue"]),
            "reasons": (plan.get("reasons") or {}).get(gid, []),
            "familyAtTable": [{"name": o["name"], "age": o["age"]} for o in guests
                              if o["familyId"] == g["familyId"] and o["id"] != gid and assign.get(o["id"]) == t["id"]],
            "moved": gid in moved,
        }
        s = table_scores.get(t["id"])
        if s:
            f["warmth"] = _warmth_word(t["id"], table_scores)
            f["noise"] = "quiet" if s["noise"] < 70 else "medium" if s["noise"] <= 80 else "loud"
            f["smoke"] = "none" if s["smoke"] < 0.05 else "a little" if s["smoke"] < 0.3 else "smoky"
        facts.append(f)
    return facts


def fallback_text(f: dict) -> str:
    """Template line from the same facts. Only says what is true for this table."""
    parts = []
    if f.get("warmth") == "one of the warmest tables":
        parts.append("warm")
    if f.get("noise") == "quiet":
        parts.append("quiet")
    if f["familyAtTable"]:
        parts.append("close to family")
    return f"Table {f['table']}: {' and '.join(parts) if parts else f['where']}"


def explain_batch(prompt: str, facts: list[dict]) -> dict[str, str]:
    out = bedrock.ask_json(prompt, json.dumps(facts, ensure_ascii=False), SCHEMA, max_tokens=4000)
    wanted = {f["guestId"] for f in facts}
    return {i["guestId"]: i["text"].strip()[:300] for i in out["items"]
            if isinstance(i, dict) and i.get("guestId") in wanted and isinstance(i.get("text"), str) and i["text"].strip()}


def save(e: str, version: int, texts: dict[str, str]) -> None:
    """One update_item per batch. kb.db.update_item can't set nested map keys, so this talks to the table."""
    names = {"#x": "explanations"}
    values, sets = {}, []
    for i, (gid, text) in enumerate(texts.items()):
        names[f"#g{i}"], values[f":t{i}"] = gid, text
        sets.append(f"#x.#g{i} = :t{i}")
    clients.table().update_item(
        Key={"PK": f"EVENT#{e}", "SK": f"PLAN#{int(version):04d}"},
        UpdateExpression="SET " + ", ".join(sets),
        ExpressionAttributeNames=names, ExpressionAttributeValues=values)


def lambda_handler(event, context=None):
    e, version = event["eventId"], int(event["planVersion"])
    ids = list(dict.fromkeys(event.get("guestIds") or []))[:MAX_GUESTS]
    ev, plan = db.get_event(e), db.get_plan(e, version)
    if ev is None or plan is None:
        raise ValueError(f"event {e} or plan {version} not found")
    facts = build_facts(ev, plan, db.list_guests(e), db.get_scores(e, SCORE_HOUR), ids)
    if not facts:
        return {"ok": True, "count": 0}
    if not isinstance(plan.get("explanations"), dict):   # the map must exist before its keys can be set
        db.update_item(f"EVENT#{e}", f"PLAN#{version:04d}", explanations={})

    prompt = (HERE / "prompts" / "explain.md").read_text(encoding="utf-8")
    batches = [facts[i:i + BATCH] for i in range(0, len(facts), BATCH)]
    pool = ThreadPoolExecutor(max_workers=5)
    futures = {pool.submit(explain_batch, prompt, b): n for n, b in enumerate(batches)}
    unsaved, from_ai = set(range(len(batches))), 0

    def finish(n: int, texts: dict[str, str]) -> None:
        save(e, version, {f["guestId"]: texts.get(f["guestId"]) or fallback_text(f) for f in batches[n]})
        unsaved.discard(n)

    try:
        for fut in as_completed(futures, timeout=AI_BUDGET_SECONDS):
            try:
                texts = fut.result()
            except Exception as exc:  # noqa: BLE001
                print(json.dumps({"level": "warn", "msg": "explain batch failed", "eventId": e, "error": str(exc)[:300]}))
                texts = {}
            from_ai += len(texts)
            finish(futures[fut], texts)
    except FuturesTimeout:
        print(json.dumps({"level": "warn", "msg": "explain ran out of time", "eventId": e, "batches": len(unsaved)}))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for n in sorted(unsaved):
        finish(n, {})
    print(json.dumps({"msg": "explained", "eventId": e, "planVersion": version, "count": len(facts), "fromAi": from_ai}))
    return {"ok": True, "count": len(facts)}
