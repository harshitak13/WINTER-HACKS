"""Find the guest who is speaking (Person B). Pure functions, no AWS."""
from __future__ import annotations

import re

from rapidfuzz import fuzz, process

MIN_SCORE = 75
MAX_RESULTS = 3

# relation -> (gender of the speaker, age difference test against the person they mention)
_OLDER = lambda speaker, ref: speaker >= ref + 12            # noqa: E731
_MUCH_OLDER = lambda speaker, ref: speaker >= ref + 33       # noqa: E731
_YOUNGER = lambda speaker, ref: speaker <= ref - 12          # noqa: E731
_PEER = lambda speaker, ref: abs(speaker - ref) <= 20        # noqa: E731
RELATIONS = {
    "saas": ("f", _OLDER), "sasur": ("m", _OLDER),
    "mummy": ("f", _OLDER), "papa": ("m", _OLDER),
    "nani": ("f", _MUCH_OLDER), "dadi": ("f", _MUCH_OLDER),
    "nana": ("m", _MUCH_OLDER), "dada": ("m", _MUCH_OLDER),
    "beta": ("m", _YOUNGER), "beti": ("f", _YOUNGER), "bahu": ("f", _YOUNGER),
    "pati": ("m", _PEER), "patni": ("f", _PEER), "bhai": ("m", _PEER), "behen": ("f", _PEER),
    "chacha": ("m", None), "mama": ("m", None), "chachi": ("f", None), "mami": ("f", None),
    "bua": ("f", None), "mausi": ("f", None),
}
_ALIASES = {"maa": "mummy", "ma": "mummy", "mom": "mummy", "mata": "mummy", "pita": "papa", "pitaji": "papa",
            "dad": "papa", "husband": "pati", "wife": "patni", "biwi": "patni", "son": "beta", "daughter": "beti",
            "bahen": "behen", "sister": "behen", "brother": "bhai", "maasi": "mausi", "daadi": "dadi", "naani": "nani"}
_GRANDPARENTS = {"nani", "dadi", "nana", "dada"}


def _labels(guest: dict) -> list[str]:
    """Everything this guest may be called: names, first names, nickname; Latin and Devanagari."""
    out = []
    for full in (guest["name"], guest.get("nameHi") or ""):
        plain = re.sub(r"\(.*?\)", "", full).strip()
        out += [plain, plain.split(" ")[0]]
        for nick in re.findall(r"\((.*?)\)", full):
            out += [nick, nick.split(" ")[0]]
    return [x.lower() for x in out if x]


def _match(guests: list[dict], name: str | None) -> list[tuple[dict, float]]:
    """(guest, score) for guests whose name sounds like `name`, best first."""
    query = re.sub(r"\s+(ji|जी)$", "", (name or "").strip().lower())
    if not query:
        return []
    labels = [(label, g) for g in guests for label in _labels(g)]
    hits = process.extract(query, [label for label, _ in labels], scorer=fuzz.ratio, score_cutoff=MIN_SCORE, limit=None)
    best: dict[str, tuple[dict, float]] = {}
    for _, score, i in hits:
        g = labels[i][1]
        if score > best.get(g["id"], (g, 0))[1]:
            best[g["id"]] = (g, score)
    return sorted(best.values(), key=lambda x: (-x[1], x[0]["id"]))


def _top(matches: list[tuple[dict, float]]) -> list[dict]:
    """Drop weak matches when there is a clearly better one (Kamla beats Kamal)."""
    return [g for g, score in matches if score >= matches[0][1] - 8]


def _fits(guest: dict, relation: str, ref: dict | None) -> bool:
    gender, age_test = RELATIONS[relation]
    if guest["gender"] not in (gender, "o"):
        return False
    if ref is not None:
        return age_test is None or age_test(guest["age"], ref["age"])
    return guest["age"] >= 55 if relation in _GRANDPARENTS else True


def find(guests: list[dict], name: str | None, relation: str | None = None,
         ref_person: str | None = None) -> list[dict]:
    """Up to 3 guests who could be the speaker, best first. Empty when nobody fits."""
    relation = (relation or "").strip().lower()
    relation = _ALIASES.get(relation, relation)
    refs = _top(m) if (m := _match(guests, ref_person)) else []

    if name:
        matches = _match(guests, name)
        if not matches:
            return []
        candidates = _top(matches)
    elif refs and relation in RELATIONS:          # "Sunita ki saas" without a name
        candidates = guests
    elif relation and not ref_person:             # "Main Dadi hoon": the nickname is the name
        candidates = [g for g, score in _match(guests, relation) if score >= 95]
    else:
        return []

    if refs:
        ref_ids = {r["id"] for r in refs}
        family = [g for g in candidates if g["id"] not in ref_ids
                  and any(r["familyId"] == g["familyId"] for r in refs)]
        if family:
            candidates = family
        elif not name:
            return []
    if relation in RELATIONS:
        def fits(g: dict) -> bool:
            own = [r for r in refs if r["familyId"] == g["familyId"]]
            return any(_fits(g, relation, r) for r in own) if own else _fits(g, relation, None)
        narrowed = [g for g in candidates if fits(g)]
        if narrowed or not name:
            candidates = narrowed
    return candidates[:MAX_RESULTS]


def hint(guest: dict) -> str:
    """For the "which one are you?" buttons: "Sharma family, 78 saal"."""
    surname = re.sub(r"-\d+$", "", guest["familyId"]).replace("-", " ").title()
    return f"{surname} family, {guest['age']} saal"
