"""Seating rules (Person B).

POST /events/{e}/rules:parse  { text } -> { rules: Rule[], unmatchedNames: string[] } (nothing is saved)
GET  /events/{e}/rules        -> { rules: Rule[] }
PUT  /events/{e}/rules        { rules: Rule[] } -> { rules: Rule[] }
"""
from __future__ import annotations

import json
import re
from itertools import combinations
from pathlib import Path

from kb import bedrock, db
from kb.http import HttpError, body, handler, path, require_owner

HERE = Path(__file__).resolve().parent
KINDS = ["apart", "together", "same_table", "prefer_near", "prefer_far", "fixed_table"]
MIN_GUESTS = {"apart": 2, "same_table": 2}
HARD_WEIGHT, SOFT_WEIGHT = 10, 5
MAX_TEXT = 4000
MAX_RULES = 200
MAX_GUESTS_PER_RULE = 60

RULES_SCHEMA = {
    "type": "object", "required": ["rules", "unmatchedNames"],
    "properties": {
        "rules": {"type": "array", "items": {
            "type": "object", "required": ["kind", "guests", "hard", "confidence", "sentence"],
            "properties": {
                "kind": {"type": "string", "enum": KINDS},
                "guests": {"type": "array", "items": {"type": "string"}, "description": "guest ids like g001"},
                "family": {"type": "string", "description": "familyId, only for together"},
                "feature": {"type": "string", "description": "venue feature id, only for prefer_near / prefer_far"},
                "tableId": {"type": "string", "description": "only for fixed_table"},
                "hard": {"type": "boolean"},
                "outOfSight": {"type": "boolean", "description": "only for apart"},
                "weight": {"type": "integer", "minimum": 1, "maximum": 10},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                "sentence": {"type": "integer", "description": "number of the wish this rule comes from"},
            }}},
        "unmatchedNames": {"type": "array", "items": {"type": "string"}},
    },
}


# ---------- prompt ----------
def split_wishes(text: str) -> list[str]:
    text = re.sub(r"\b(Mr|Mrs|Ms|Dr|Smt|Shri)\.", r"\1", text)     # "Mrs. Iyer" is not two sentences
    return [s.strip() for s in re.split(r"[\n।]+|(?<=[.!?…;])\s+", text) if s.strip(" .!?…;")]


def build_user_message(guests: list[dict], venue: dict, wishes: list[str]) -> str:
    def line(g: dict) -> str:
        t = g.get("traits") or {}
        hints = ", ".join(x for x in (t.get("work"), t.get("college"), t.get("city")) if x)
        return f"{g['id']} | {g['name']} | {g['nameHi']} | {g['familyId']} | {g['side']} | {g['age']} {g['gender']} | {hints}"

    places = [f"{f['id']} | {f['type']} | {f.get('label') or ''}" for f in venue["features"]]
    places += [f"{t['id']} | table | " for t in venue["tables"]]
    return ("<guests>\n" + "\n".join(line(g) for g in guests) + "\n</guests>\n\n"
            "<venue>\n" + "\n".join(places) + "\n</venue>\n\n"
            "<wishes>\n" + "\n".join(f"{i}. {w}" for i, w in enumerate(wishes, start=1)) + "\n</wishes>")


# ---------- post-processing ----------
def _clamp(v, lo: float, hi: float, default: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return default
    return max(lo, min(hi, v))


def _next_rule_number(existing: list[dict]) -> int:
    numbers = [int(m.group(1)) for r in existing if (m := re.fullmatch(r"r(\d+)", str(r.get("id", ""))))]
    return max(numbers, default=0) + 1


def clean_rule(raw: dict, guests: list[dict], venue: dict) -> dict | None:
    """One rule with only known ids and the fields its kind needs; None if nothing useful is left."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        return None
    kind, by_id = raw["kind"], {g["id"]: g for g in guests}
    ids = [g for g in dict.fromkeys(x for x in raw.get("guests") or [] if isinstance(x, str)) if g in by_id]
    rule: dict = {"kind": kind, "guests": ids}
    if kind == "together":
        families = {by_id[g]["familyId"] for g in ids}
        family = raw.get("family")
        if family not in {g["familyId"] for g in guests}:
            family = next(iter(families)) if len(families) == 1 else None
        if family:
            rule["family"] = family
            if families <= {family}:     # the whole family, even if only some members were listed
                rule["guests"] = [g["id"] for g in guests if g["familyId"] == family]
    elif kind in ("prefer_near", "prefer_far"):
        if raw.get("feature") not in {f["id"] for f in venue["features"]}:
            return None
        rule["feature"] = raw["feature"]
    elif kind == "fixed_table":
        if raw.get("tableId") not in {t["id"] for t in venue["tables"]}:
            return None
        rule["tableId"] = raw["tableId"]
    if not MIN_GUESTS.get(kind, 1) <= len(rule["guests"]) <= MAX_GUESTS_PER_RULE:
        return None
    rule["hard"] = bool(raw.get("hard", kind in ("apart", "together", "fixed_table")))
    if kind == "apart":
        rule["outOfSight"] = bool(raw.get("outOfSight", False))
    rule["weight"] = HARD_WEIGHT if rule["hard"] else int(_clamp(raw.get("weight"), 1, 10, SOFT_WEIGHT))
    rule["confidence"] = round(float(_clamp(raw.get("confidence"), 0, 1, 0.5)), 2)
    return rule


def post_process(result: dict, guests: list[dict], venue: dict, existing: list[dict],
                 wishes: list[str]) -> tuple[list[dict], list[str]]:
    """Bedrock answer -> (rules with ids and sources, names or sentences to check by hand)."""
    number = _next_rule_number(existing)
    rules: list[dict] = []
    unmatched = [n.strip() for n in result.get("unmatchedNames") or [] if isinstance(n, str) and n.strip()]
    for raw in result.get("rules") or []:
        n = raw.get("sentence") if isinstance(raw, dict) else None
        source = wishes[n - 1] if type(n) is int and 1 <= n <= len(wishes) else " ".join(wishes)
        rule = clean_rule(raw, guests, venue)
        if rule is None:
            unmatched.append(source)
            continue
        # "A, B aur C ko alag rakhna" is one wish but apart needs exactly 2 guests per rule.
        pairs = combinations(rule["guests"], 2) if rule["kind"] == "apart" else [rule["guests"]]
        for ids in pairs:
            rules.append({"id": f"r{number:02d}", **rule, "guests": list(ids), "source": source})
            number += 1
    return rules, list(dict.fromkeys(unmatched))


def parse_text(text: str, guests: list[dict], venue: dict, existing: list[dict]) -> tuple[list[dict], list[str]]:
    wishes = split_wishes(text)
    prompt = (HERE / "prompts" / "parse_rules.md").read_text(encoding="utf-8")
    result = bedrock.ask_json(prompt, build_user_message(guests, venue, wishes), RULES_SCHEMA, max_tokens=3000)
    return post_process(result, guests, venue, existing, wishes)


# ---------- routes ----------
def parse(event) -> dict:
    e = path(event, "e")
    ev = require_owner(event, e)
    text = body(event).get("text")
    if not isinstance(text, str) or not split_wishes(text):
        raise HttpError(400, "text is required")
    if len(text) > MAX_TEXT:
        raise HttpError(400, f"text is too long (max {MAX_TEXT} characters)")
    guests = db.list_guests(e)
    if not guests:
        raise HttpError(400, "add guests before writing rules")
    try:
        rules, unmatched = parse_text(text, guests, ev["venue"], db.get_rules(e))
    except RuntimeError as exc:
        print(json.dumps({"level": "error", "msg": "rules parse failed", "eventId": e, "error": str(exc)[:500]}))
        raise HttpError(502, "the AI could not read these rules, please try again") from exc
    print(json.dumps({"msg": "rules parsed", "eventId": e, "rules": len(rules), "unmatched": len(unmatched)}))
    return {"rules": rules, "unmatchedNames": unmatched}


def save(event) -> dict:
    e = path(event, "e")
    ev = require_owner(event, e)
    raw = body(event).get("rules")
    if not isinstance(raw, list):
        raise HttpError(400, "rules must be a list")
    if len(raw) > MAX_RULES:
        raise HttpError(400, f"at most {MAX_RULES} rules")
    guests = db.list_guests(e)
    rules, seen = [], set()
    for i, r in enumerate(raw, start=1):
        rule = clean_rule(r, guests, ev["venue"])
        if rule is None or (rule["kind"] == "apart" and len(rule["guests"]) != 2):
            raise HttpError(400, f"rule {i} is not valid (unknown guest, place or kind)")
        rid = r.get("id")
        if not isinstance(rid, str) or not re.fullmatch(r"r\d{2,5}", rid) or rid in seen:
            raise HttpError(400, f"rule {i} needs its own id like r01")
        seen.add(rid)
        rules.append({"id": rid, **rule, "source": str(r.get("source") or "")[:500]})
    db.put_rules(e, rules)
    print(json.dumps({"msg": "rules saved", "eventId": e, "count": len(rules)}))
    return {"rules": rules}


@handler
def lambda_handler(event, context):
    route = event.get("routeKey", "")
    if route == "POST /events/{e}/rules:parse":
        return parse(event)
    if route == "GET /events/{e}/rules":
        e = path(event, "e")
        require_owner(event, e)
        return {"rules": db.get_rules(e)}
    if route == "PUT /events/{e}/rules":
        return save(event)
    raise HttpError(404, f"no route {route}")
