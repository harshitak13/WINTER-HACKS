"""The sample wedding everyone tests with, and the copies packaged with the Lambdas."""
import importlib.util
import json
from collections import Counter

import pytest

from kb.models import Need, age_band


@pytest.fixture(scope="module")
def guests(sample_event):
    return {g["id"]: g for g in sample_event["guests"]}


def test_400_unique_guests(sample_event, guests):
    assert len(sample_event["guests"]) == len(guests) == 400
    tokens = {g["token"] for g in guests.values()}
    assert len(tokens) == 400 and all(len(t) == 22 for t in tokens)
    assert all(g["eventId"] == sample_event["event"]["id"] == "edemo1" for g in guests.values())
    assert all(g["traits"]["ageBand"] == age_band(g["age"]) for g in guests.values())
    assert not any(c.isascii() and c.isalpha() for g in guests.values() for c in g["nameHi"])


def test_knows_is_mutual_and_outside_the_family(guests):
    for g in guests.values():
        for k in g["knows"]:
            assert g["id"] in guests[k]["knows"] and guests[k]["familyId"] != g["familyId"]


def test_rules_point_at_real_things(sample_event, guests):
    venue = sample_event["event"]["venue"]
    features = {f["id"] for f in venue["features"]}
    families = {g["familyId"] for g in guests.values()}
    for r in sample_event["rules"]:
        assert r["guests"] and set(r["guests"]) <= set(guests)
        assert r.get("feature", "STG") in features and r.get("family", "sharma-1") in families
    feuds = [r for r in sample_event["rules"] if r["kind"] == "apart"]
    assert len(feuds) == 6 and all(r["hard"] and r["outOfSight"] for r in feuds)
    assert feuds[0]["guests"] == ["g010", "g011"]
    assert all(b not in guests[a]["knows"] for a, b in (r["guests"] for r in feuds))


def test_needs_singles_families(guests):
    needs = Counter(n for g in guests.values() for n in g["needs"])
    assert set(needs) == set(Need.__args__)
    singles = [g for g in guests.values() if g["singlesOptIn"]]
    assert len(singles) == 14 and all(21 <= g["age"] <= 34 for g in singles)
    assert len({g["side"] for g in singles}) == 2 and len({g["gender"] for g in singles}) == 2
    sizes = Counter(g["familyId"] for g in guests.values())
    assert all(1 <= n <= 12 for n in sizes.values())
    assert all(sizes[g["familyId"]] == 1 for g in singles)   # the singles table only takes units of one


def test_wheelchairs_fit_the_lawn(sample_event, guests):
    slots = sum(t["wheelchairSlots"] for t in sample_event["event"]["venue"]["tables"])
    families = [g["familyId"] for g in guests.values() if "wheelchair" in g["needs"]]
    assert len(families) <= slots and len(set(families)) == len(families)


def test_story_characters(guests):
    dadi = guests["g001"]
    assert dadi["name"].startswith("Kamla") and dadi["vipLock"] and dadi["leaving"] == "after_dinner"
    assert {"wheelchair", "elderly_frail", "hearing"} <= set(dadi["needs"])
    assert guests["g002"]["leaving"] == "22:30" and "asthma" in guests["g002"]["needs"]
    assert {guests[f"g0{n}"]["familyId"] for n in (20, 21, 22, 23)} == {guests["g020"]["familyId"]}
    assert guests["g020"]["expectedArrival"] == "19:30"
    assert guests["g030"]["singlesOptIn"] and len(guests["g030"]["knows"]) <= 1
    assert guests["g040"]["age"] == 0 and guests["g040"]["familyId"] == guests["g041"]["familyId"]
    assert "pregnant" in guests["g050"]["needs"]
    assert all(guests[f"g06{n}"]["homeArea"] == "Ajmer" and guests[f"g06{n}"]["leaving"] == "23:30" for n in range(4))
    assert sum(g["vipLock"] for g in guests.values()) == 10
    assert sum(g["homeLatLng"] is None for g in guests.values()) == 40


def _load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generator_reproduces_the_committed_file(repo_root, sample_event):
    gen = _load(repo_root / "data" / "generate_guests.py")
    ev = sample_event["event"]
    assert gen.generate(json.loads(json.dumps(ev["venue"])), ev["date"]) == sample_event
    with_mail = gen.generate(ev["venue"], ev["date"], ["a@x.com", "b@x.com"])["guests"]
    assert {g["id"]: g["email"] for g in with_mail if g["email"]} == {"g001": "a@x.com", "g020": "b@x.com"}
    assert len(gen.generate(gen.fallback_venue(), ev["date"])["guests"]) == 400


def test_lambda_copies_are_in_sync(repo_root):
    for src, dst in _load(repo_root / "scripts" / "sync_ai_assets.py").COPIES:
        assert dst.exists() and src.read_text("utf-8") == dst.read_text("utf-8"), \
            f"{dst.name} is out of date: run python scripts/sync_ai_assets.py"
