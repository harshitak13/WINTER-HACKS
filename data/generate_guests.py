"""Build the sample wedding everyone tests with (Person B).

    python data/generate_guests.py --venue data/venues/open_lawn_40.json --out data/sample_event.json
        [--demo-emails a@x.com,b@y.com,c@z.com,d@w.com] [--date YYYY-MM-DD]

Python standard library only. Output is the same on every run (seed 42),
except `event.date`, which defaults to today in IST.

Writes { "event": Event, "guests": Guest[400], "rules": Rule[] }. Afterwards run
`python scripts/sync_ai_assets.py` so the Lambda folder gets the new copy.

Choices that keep the seating problem solvable on the 40-table lawn:
* Singles opt-ins are all one-person families (the singles table only takes size-1 units).
* 7 wheelchair guests, one per family: the lawn has 8 wheelchair slots, one per table.
* Friend groups are small cliques across families, so "nobody alone" has real answers.
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
TOTAL = 400
WHEELCHAIRS = 7
EVENT_ID = "edemo1"

# ---------- names (Devanagari comes from names_hi.json) ----------
NAMES = {k: v.split() for k, v in {
    "f_old": "Pushpa Saroj Urmila Vimla Sharda Gayatri Kusum Nirmala Sushila Leela Indira Parvati",
    "m_old": "Ramesh Suresh Gopal Kailash Jagdish Brijmohan Madan Shyam Hariram Devendra Radheshyam Govind",
    "f_mid": "Anita Rekha Seema Kavita Manju Sangeeta Geeta Renu Neelam Poonam Alka Vandana Archana Shobha Madhu",
    "m_mid": "Sanjay Vijay Anil Sunil Ashok Manoj Vinod Pankaj Deepak Naresh Dinesh Ajay Rajeev Sandeep Alok",
    "f_young": "Neha Pooja Priyanka Shreya Ankita Ritu Swati Nidhi Megha Divya Kritika Aditi Tanvi Sakshi Sneha Simran Ayesha",
    "m_young": "Rahul Amit Vikram Karan Nikhil Varun Siddharth Gaurav Ankur Akash Harsh Kunal Manish Yash Mohit Imran Abhishek",
    "f_kid": "Anvi Kiara Myra Diya Siya Avni Pari Riya Navya Ira",
    "m_kid": "Aarav Vivaan Reyansh Kabir Atharv Ishaan Vihaan Dhruv Krish Ayaan",
    "f_south": "Meenakshi Revathi Padma Kavya",
    "m_south": "Venkatesh Srinivas Karthik Raghav",
    "f_bengal": "Mousumi Sharmila Ananya",
    "m_bengal": "Subhash Debashish Sourav",
}.items()}
SOUTH, BENGAL = {"Iyer", "Reddy", "Rao"}, {"Das", "Banerjee"}
SURNAMES = ["Sharma", "Verma", "Agarwal", "Gupta", "Jain", "Mathur", "Saxena", "Rathore", "Shekhawat",
            "Khandelwal", "Joshi", "Mehta", "Kapoor", "Malhotra", "Iyer", "Reddy", "Rao", "Das", "Banerjee", "Singh"]

LOCALITIES = {
    "Malviya Nagar": (26.85, 75.80), "Vaishali Nagar": (26.91, 75.74), "Mansarovar": (26.87, 75.76),
    "C-Scheme": (26.91, 75.80), "Raja Park": (26.89, 75.83), "Jagatpura": (26.82, 75.86),
    "Bani Park": (26.93, 75.79), "Sanganer": (26.82, 75.79), "Sodala": (26.90, 75.77), "Tonk Road": (26.84, 75.81),
}
CITIES = {"Delhi": (28.6139, 77.2090), "Mumbai": (19.0760, 72.8777), "Bengaluru": (12.9716, 77.5946),
          "Kota": (25.2138, 75.8648), "Ajmer": (26.4499, 74.6399)}
COLLEGES = ["IIT Delhi", "MNIT Jaipur", "LSR"]

# (weight, shape). e = elder 62-79, g = grandparent 68-84, p = parent 44-58, y = young parent 28-39,
# a = adult child 18-25, t = teen, k = kid, b = baby.
SHAPES = [
    (8, "ee"), (8, "pp"), (3, "yy"),
    (6, "yyk"), (3, "yyb"), (6, "ppa"), (3, "eea"), (2, "yyg"),
    (6, "ppaa"), (9, "yykk"), (8, "ppta"), (3, "yygg"), (4, "yykg"), (3, "yybg"),
    (4, "ppaag"), (4, "pptag"), (4, "yykgg"),
    (3, "ppaagg"), (4, "yykkgg"), (2, "ppyykg"),
]
BIG_SHAPES = ["ppyyaagg", "ppyykkgg", "ppppaattg", "ppppyyaakg", "ppppyyaaktgg"]


def age_band(age: int) -> str:
    """Same as kb.models.age_band (this script has no dependencies)."""
    for top, band in ((12, "0-12"), (17, "13-17"), (25, "18-25"), (35, "26-35"), (50, "36-50"), (65, "51-65")):
        if age <= top:
            return band
    return "66+"


class Builder:
    def __init__(self, seed: int = 42):
        self.rng = random.Random(seed)
        self.hi = json.loads((HERE / "names_hi.json").read_text(encoding="utf-8"))
        self.guests: dict[str, dict] = {}
        self.families: dict[str, list[str]] = {}
        self.reserved = {f"g{n:03d}" for n in
                         (1, 2, 10, 11, 20, 21, 22, 23, 30, 40, 41, 42, 50, 60, 61, 62, 63)}
        self.next_no = 1
        self.used_names: dict[str, int] = {}

    # ---------- building blocks ----------
    def free_id(self) -> str:
        while True:
            gid = f"g{self.next_no:03d}"
            self.next_no += 1
            if gid not in self.reserved:
                return gid

    def name_hi(self, name: str) -> str:
        return re.sub(r"[A-Za-z]+", lambda m: self.hi[m.group()], name)

    def new_family(self, surname: str) -> str:
        n = 1
        while f"{surname.lower()}-{n}" in self.families:
            n += 1
        fid = f"{surname.lower()}-{n}"
        self.families[fid] = []
        return fid

    def add(self, fid: str, name: str, age: int, gender: str, side: str, gid: str | None = None, **over) -> dict:
        gid = gid or self.free_id()
        needs = list(over.pop("needs", []))
        if age <= 1:
            needs.append("infant")
        if 3 <= age <= 10:
            needs.append("diet_kids")
        if fid.startswith("jain-"):
            needs.append("diet_jain")
        token = base64.urlsafe_b64encode(self.rng.getrandbits(128).to_bytes(16, "big")).decode().rstrip("=")
        g = {
            "id": gid, "token": token, "eventId": EVENT_ID,
            "name": name, "nameHi": self.name_hi(name),
            "familyId": fid, "side": side, "age": age, "gender": gender,
            "needs": needs, "knows": [],
            "traits": {"city": "Jaipur", "work": None, "college": None, "ageBand": age_band(age)},
            "singlesOptIn": False, "vipLock": False,
            "expectedArrival": "19:45", "leaving": "after_dinner",
            "homeArea": None, "homeLatLng": None,
            "hasCar": 25 <= age <= 65 and self.rng.random() < 0.35,
            "email": None, "lang": "hi" if age >= 60 else "en",
            "rsvp": "yes", "tableId": None, "status": "expected",
        }
        g.update(over)
        self.guests[gid] = g
        self.families[fid].append(gid)
        return g

    def pick_name(self, surname: str, gender: str, group: str) -> str:
        pool = NAMES[f"{gender}_{group}"]
        if group in ("mid", "young") and surname in SOUTH:
            pool = NAMES[f"{gender}_south"]
        elif group in ("mid", "young") and surname in BENGAL:
            pool = NAMES[f"{gender}_bengal"]
        options = [f"{first} {surname}" for first in pool]
        self.rng.shuffle(options)
        best = min(options, key=lambda n: self.used_names.get(n, 0))  # least used full name first
        self.used_names[best] = self.used_names.get(best, 0) + 1
        return best

    def set_home(self, fid: str, area: str) -> None:
        """One address for the whole family. `area` is a Jaipur locality or a city."""
        if area in LOCALITIES:
            lat, lng = LOCALITIES[area]
            lat += self.rng.uniform(-560, 560) / 111_000
            lng += self.rng.uniform(-560, 560) / (111_000 * math.cos(math.radians(lat)))
            label, city = f"{area}, Jaipur", "Jaipur"
        else:
            (lat, lng), label, city = CITIES[area], area, area
        for gid in self.families[fid]:
            g = self.guests[gid]
            g["homeArea"], g["traits"]["city"] = label, city
            g["homeLatLng"] = {"lat": round(lat, 5), "lng": round(lng, 5)}

    def family_of_shape(self, shape: str, surname: str, side: str) -> str:
        r, fid = self.rng, self.new_family(surname)
        ages = {"e": (62, 79), "g": (68, 84), "p": (44, 58), "y": (28, 39), "a": (18, 25), "t": (13, 17),
                "k": (2, 8), "b": (0, 1)}
        groups = {"e": "old", "g": "old", "p": "mid", "y": "young", "a": "young", "t": "kid", "k": "kid", "b": "kid"}
        seen: dict[str, int] = {}
        for c in shape:
            n = seen[c] = seen.get(c, 0) + 1
            if c == "g" and shape.count("g") == 1:
                gender = "f"                       # a lone grandparent is the grandmother
            elif c in "epyg":
                gender = "m" if n % 2 else "f"     # couples
            else:
                gender = r.choice("fm")
            self.add(fid, self.pick_name(surname, gender, groups[c]), r.randint(*ages[c]), gender, side)
        return fid

    # ---------- the story characters ----------
    def story(self) -> None:
        add = self.add
        # Bride's immediate family
        f = self.new_family("Sharma")
        add(f, "Kamla Devi (Dadi)", 78, "f", "bride", "g001", vipLock=True,
            needs=["wheelchair", "elderly_frail", "hearing"], hasCar=False)
        add(f, "Omprakash Sharma", 82, "m", "bride", vipLock=True, needs=["elderly_frail"])
        add(f, "Mahesh Sharma", 55, "m", "bride", vipLock=True, hasCar=True)
        add(f, "Sunita Sharma", 51, "f", "bride", vipLock=True)
        add(f, "Arjun Sharma", 23, "m", "bride")
        self.set_home(f, "Malviya Nagar")
        # Groom's immediate family
        f = self.new_family("Verma")
        add(f, "Shanti Verma (Nani)", 81, "f", "groom", "g002", vipLock=True,
            needs=["asthma", "elderly_frail"], leaving="22:30", hasCar=False)
        add(f, "Harish Verma", 83, "m", "groom", vipLock=True, needs=["elderly_frail"])
        add(f, "Rakesh Verma", 57, "m", "groom", vipLock=True, hasCar=True)
        add(f, "Meena Verma", 54, "f", "groom", vipLock=True)
        add(f, "Ishita Verma", 22, "f", "groom")
        self.set_home(f, "C-Scheme")
        # Bride's maternal grandparents
        f = self.new_family("Joshi")
        add(f, "Ramnath Joshi", 80, "m", "bride", vipLock=True, needs=["elderly_frail", "hearing"])
        add(f, "Savitri Joshi", 76, "f", "bride", vipLock=True)
        self.set_home(f, "Bani Park")
        # The feuding uncles
        f = self.new_family("Sharma")
        add(f, "Rajesh Sharma (Bunty mama)", 52, "m", "bride", "g010", hasCar=True)
        add(f, "Rekha Sharma", 48, "f", "bride")
        add(f, "Yash Sharma", 21, "m", "bride")
        self.set_home(f, "Raja Park")
        f = self.new_family("Verma")
        add(f, "Pramod Verma (Pappu chacha)", 55, "m", "groom", "g011", hasCar=True)
        add(f, "Alka Verma", 50, "f", "groom")
        add(f, "Sneha Verma", 24, "f", "groom")
        self.set_home(f, "Vaishali Nagar")
        # Sharma ji's family: late, then "not coming"
        f = self.new_family("Sharma")
        add(f, "Mukesh Sharma (Sharma ji)", 49, "m", "bride", "g020", hasCar=True)
        add(f, "Seema Sharma", 45, "f", "bride", "g021")
        add(f, "Riya Sharma", 17, "f", "bride", "g022")
        add(f, "Dhruv Sharma", 13, "m", "bride", "g023")
        self.set_home(f, "Jagatpura")
        # Baby Anaya with her parents
        f = self.new_family("Gupta")
        add(f, "Anaya Gupta (Baby)", 0, "f", "bride", "g040")
        add(f, "Nidhi Gupta", 30, "f", "bride", "g041")
        add(f, "Ankur Gupta", 33, "m", "bride", "g042", hasCar=True)
        self.set_home(f, "Mansarovar")
        # Mrs Iyer, pregnant
        f = self.new_family("Iyer")
        add(f, "Lakshmi Iyer (Mrs Iyer)", 30, "f", "groom", "g050", needs=["pregnant"])
        add(f, "Karthik Iyer", 33, "m", "groom")
        self.set_home(f, "Tonk Road")
        # The Agarwals drive 135 km back to Ajmer in the fog
        f = self.new_family("Agarwal")
        add(f, "Dinesh Agarwal", 46, "m", "groom", "g060", leaving="23:30", hasCar=True)
        add(f, "Poonam Agarwal", 43, "f", "groom", "g061", leaving="23:30")
        add(f, "Kritika Agarwal", 19, "f", "groom", "g062", leaving="23:30")
        add(f, "Krish Agarwal", 9, "m", "groom", "g063", leaving="23:30")
        self.set_home(f, "Ajmer")

    def loners(self) -> list[str]:
        rows = [  # name, age, gender, side, work, college, home, opted in to the singles table, fixed id
            ("Rohit Kulkarni", 27, "m", "groom", "Infosys", "IIT Delhi", "Bengaluru", True, "g030"),
            ("Sameer Rao", 24, "m", "bride", "student", None, "Sodala", False, None),       # photographer's assistant
            ("Simran Kapoor", 26, "f", "bride", "Deloitte", None, "Delhi", True, None),     # bride's new colleague
            ("Farhan Das", 31, "m", "groom", "Infosys", None, "Mumbai", False, None),
            ("Tara Mehta", 38, "f", "bride", "teacher", None, "Kota", False, None),
            ("Subhash Banerjee", 59, "m", "groom", "business", None, "Delhi", False, None),
            ("Padma Reddy", 44, "f", "groom", "doctor", None, "Bengaluru", False, None),
            ("Leela Saxena", 67, "f", "bride", "retired", None, "Tonk Road", False, None),
        ]
        ids = []
        for name, age, gender, side, work, college, home, opted, gid in rows:
            fid = self.new_family(name.split()[-1])
            g = self.add(fid, name, age, gender, side, gid, singlesOptIn=opted)
            self.set_home(fid, home)
            g["traits"]["work"], g["traits"]["college"] = work, college
            ids.append(g["id"])
        return ids

    def singles(self) -> None:
        """15 one-person families; 12 opted in (+ 2 loners = 14), mixed sides and genders."""
        for i in range(15):
            gender, side = "fm"[i % 2], ("bride", "groom")[(i // 2) % 2]
            surname = SURNAMES[(i * 7 + 3) % len(SURNAMES)]
            opted = i < 12
            age = self.rng.randint(22, 33) if opted else self.rng.randint(40, 60)
            fid = self.new_family(surname)
            self.add(fid, self.pick_name(surname, gender, "young" if opted else "mid"), age, gender, side,
                     singlesOptIn=opted)
            self.set_home(fid, self.rng.choice(list(LOCALITIES)))

    def families_to_400(self) -> None:
        r = self.rng
        shapes = BIG_SHAPES[:]
        left = TOTAL - len(self.guests) - sum(map(len, shapes))
        pool = [s for weight, s in SHAPES for _ in range(weight)]
        r.shuffle(pool)
        i = 0
        while left > 0:
            shape = pool[i % len(pool)]
            i += 1
            if len(shape) > left or left - len(shape) == 1:
                shape = next(s for s in ("ee", "yyk", "ppaa") if len(s) == left or left - len(s) >= 2)
            shapes.append(shape)
            left -= len(shape)
        r.shuffle(shapes)
        bride = sum(g["side"] == "bride" for g in self.guests.values())
        for n, shape in enumerate(shapes):
            side = "bride" if bride * 2 <= len(self.guests) else "groom"
            fid = self.family_of_shape(shape, SURNAMES[n % len(SURNAMES)], side)
            bride += len(shape) if side == "bride" else 0
            self.set_home(fid, r.choice(list(CITIES) if r.random() < 0.18 else list(LOCALITIES)))

    # ---------- attributes ----------
    def work_and_college(self) -> None:
        r = self.rng
        for g in self.guests.values():
            t = g["traits"]
            if t["work"]:
                continue
            if g["age"] >= 62:
                t["work"] = "retired"
            elif g["age"] >= 24:
                office = "Infosys" if g["side"] == "groom" else "Deloitte"
                t["work"] = r.choice([office, office, "doctor", "teacher", "business", "business"])
            elif g["age"] >= 5:
                t["work"] = "student"
            if 18 <= g["age"] <= 35 and r.random() < 0.3:
                t["college"] = "LSR" if g["gender"] == "f" and r.random() < 0.4 else r.choice(COLLEGES[:2])

    def needs(self) -> None:
        r, gs = self.rng, list(self.guests.values())

        def give(need: str, total: int, ok) -> None:
            have = sum(need in g["needs"] for g in gs)
            candidates = [g for g in gs if need not in g["needs"] and ok(g)]
            for g in r.sample(candidates, min(len(candidates), max(0, total - have))):
                g["needs"].append(need)

        give("elderly_frail", 24, lambda g: g["age"] >= 75)
        give("hearing", 12, lambda g: g["age"] >= 70)
        give("asthma", 20, lambda g: g["age"] >= 6)
        give("pregnant", 4, lambda g: g["gender"] == "f" and 25 <= g["age"] <= 35 and not g["singlesOptIn"]
             and len(self.families[g["familyId"]]) > 1)
        # One wheelchair per family, and only families that fit at one table.
        elders = [g for g in gs if g["age"] >= 68 and len(self.families[g["familyId"]]) <= 6]
        r.shuffle(elders)
        taken = {g["familyId"] for g in gs if "wheelchair" in g["needs"]}
        for g in elders:
            if len(taken) >= WHEELCHAIRS:
                break
            if g["familyId"] not in taken:
                g["needs"].append("wheelchair")
                taken.add(g["familyId"])

    def arrival_and_leaving(self) -> None:
        r = self.rng
        fixed_leaving = {"g001", "g002", "g040", "g041", "g042", "g050", "g060", "g061", "g062", "g063"}
        scored = []
        for fid, ids in self.families.items():
            usual = ["19:30", "19:40", "19:45", "19:50", "20:00", "20:10", "20:15"]
            slot = r.choice(["19:00", "19:15", "20:30", "20:45", "21:00"] if r.random() < 0.25 else usual)
            for gid in ids:
                self.guests[gid]["expectedArrival"] = "19:30" if "g020" in ids else slot
            ages = [self.guests[g]["age"] for g in ids]
            early = 2 * (min(ages) <= 12) + 1.5 * (max(ages) >= 70) - 1.2 * (max(ages) <= 40) + r.uniform(-1.3, 1.3)
            scored.append((early, fid))
        # Earliest-leaning families first, cut at 35 / 20 / 25 / 20 % of guests.
        done = 0
        for _, fid in sorted(scored, reverse=True):
            share = done / TOTAL
            if share < 0.35:
                leaving = "after_dinner"
            elif share < 0.55:
                leaving = r.choice(["22:00", "22:15", "22:30", "22:45", "23:00", "23:15", "23:30"])
            else:
                leaving = "after_pheras" if share < 0.80 else "all_night"
            for gid in self.families[fid]:
                if gid not in fixed_leaving:
                    self.guests[gid]["leaving"] = leaving
            done += len(self.families[fid])

    def friendships(self, loners: list[str]) -> None:
        """Small cliques across families (both ways): singles, college, office, then locality."""
        r, gs = self.rng, self.guests
        loner_set, met = set(loners), set()

        def link(a: str, b: str) -> None:
            if (a != b and gs[a]["familyId"] != gs[b]["familyId"] and b not in gs[a]["knows"]
                    and len(gs[a]["knows"]) < 6 and len(gs[b]["knows"]) < 6):
                gs[a]["knows"].append(b)
                gs[b]["knows"].append(a)

        def cliques(test, size: int = 4) -> None:
            ids = [g for g in gs if g not in loner_set and g not in met and gs[g]["age"] >= 16 and test(gs[g])]
            r.shuffle(ids)
            for i in range(0, len(ids) - size + 1, size):
                group = ids[i:i + size]
                for j, a in enumerate(group):
                    for b in group[j + 1:]:
                        link(a, b)
                met.update(group)

        cliques(lambda g: g["singlesOptIn"])
        for college in COLLEGES:
            cliques(lambda g: g["traits"]["college"] == college)
        for office in ("Infosys", "Deloitte"):
            cliques(lambda g: g["traits"]["work"] == office)
        for area in LOCALITIES:
            cliques(lambda g: g["homeArea"] == f"{area}, Jaipur")
        cliques(lambda g: True)
        # Top up anyone still under 2 with someone from the same age band.
        for gid, g in gs.items():
            if gid in loner_set or g["age"] < 16:
                continue
            others = [o for o in gs if o not in loner_set and gs[o]["traits"]["ageBand"] == g["traits"]["ageBand"]]
            r.shuffle(others)
            for o in others:
                if len(g["knows"]) >= 2:
                    break
                link(gid, o)
        # Rohit and three other loners know exactly one person; the rest know nobody.
        for gid in loners[:4]:
            friends = [g for g in gs if g not in loner_set and gs[g]["age"] >= 20 and len(gs[g]["knows"]) < 6
                       and gs[g]["side"] == gs[gid]["side"]
                       and (gid != "g030" or gs[g]["traits"]["work"] == "Infosys")]
            link(gid, r.choice(friends))

    def unknown_homes(self) -> None:
        """Drop homeLatLng (not homeArea) for 10% of guests so geocoding has work to do."""
        story = {self.guests[g]["familyId"] for g in self.reserved if g in self.guests}
        fids = [f for f in self.families if f not in story]
        self.rng.shuffle(fids)
        left = TOTAL // 10
        for fid in fids:
            if len(self.families[fid]) <= left:
                for gid in self.families[fid]:
                    self.guests[gid]["homeLatLng"] = None
                left -= len(self.families[fid])

    # ---------- rules ----------
    def rules(self, venue: dict) -> list[dict]:
        r, gs, out = self.rng, self.guests, []

        def add(kind: str, guests: list[str], source: str, hard: bool, weight: int = 5, **extra) -> None:
            out.append({"id": f"r{len(out) + 1:02d}", "kind": kind, "guests": guests, "hard": hard,
                        "weight": 10 if hard else weight, "source": source, "confidence": 1.0, **extra})

        def first(gid: str) -> str:
            return gs[gid]["name"].split()[0]

        add("apart", ["g010", "g011"],
            "Bunty mama aur Pappu chacha ko alag bithao, ek dusre ko dikhne bhi nahi chahiye", True, outOfSight=True)
        sources = ["{a} aur {b} ko door rakhna, zameen ka jhagda chal raha hai, dikhna bhi nahi chahiye",
                   "{a} ji aur {b} ji ek dusre se baat nahi karte, alag table aur nazar bhi na aaye",
                   "{a} ko {b} ke saath mat bithana, ek dusre ko dikhne bhi na de",
                   "{a} aur {b} ka business ka jhagda hai, dono ko dikhne bhi mat dena",
                   "{a} aur {b} alag alag, bilkul saamne nahi aane chahiye"]
        pool = [g for g in gs.values() if 38 <= g["age"] <= 65 and not g["vipLock"] and g["id"] not in self.reserved
                and 2 <= len(self.families[g["familyId"]]) <= 6]
        r.shuffle(pool)
        used: set[str] = {gs[g]["familyId"] for g in ("g010", "g011")}
        for text in sources:
            pair: list[str] = []
            for g in pool:
                if g["familyId"] in used or (pair and first(g["id"]) == first(pair[0])):
                    continue
                pair.append(g["id"])
                used.add(g["familyId"])
                if len(pair) == 2:
                    break
            a, b = pair
            add("apart", pair, text.format(a=first(a), b=first(b)), True, outOfSight=True)
        for rule in out:  # feuding guests are not friends
            a, b = rule["guests"]
            gs[a]["knows"] = [x for x in gs[a]["knows"] if x != b]
            gs[b]["knows"] = [x for x in gs[b]["knows"] if x != a]

        add("together", list(self.families["sharma-1"]), "Dulhan ka pura parivaar ek saath baithega", True,
            family="sharma-1")
        add("together", list(self.families["verma-1"]), "Dulhe ke ghar wale sab ek table par", True,
            family="verma-1")
        feature = {f["type"]: f["id"] for f in reversed(venue["features"])}  # first of each type wins
        add("prefer_near", ["g001"], "Dadi ko stage ke paas bithana", False, 8, feature=feature["stage"])
        add("prefer_far", ["g001"], "Dadi ko main gate se door rakhna, thandi hawa aati hai", False, 8,
            feature=feature["gate"])
        return out


def fallback_venue() -> dict:
    """Minimal 40-table grid, only used when the venue file is missing."""
    tables = [{"id": f"T{i + 1:02d}", "x": round(8 + 6.2 * (i % 8), 1), "y": 8 + 6.5 * (i // 8), "seats": 10,
               "wheelchairSlots": 1 if i % 8 in (0, 1) and i < 32 else 0, "locked": i in (3, 4),
               "buffer": i in (35, 39), "singles": i == 6} for i in range(40)]
    return {"name": "Sample Lawn, Jaipur", "type": "open_lawn",
            "location": {"lat": 26.9124, "lng": 75.7873, "city": "Jaipur"}, "size": {"w": 60, "h": 40},
            "eventStart": "19:00", "pheraMuhurat": "01:30", "tables": tables,
            "features": [{"id": "G1", "type": "gate", "x": 0, "y": 21, "open": True, "label": "Main gate"},
                         {"id": "STG", "type": "stage", "x": 24, "y": 0.5, "w": 12, "h": 4, "label": "Stage"}]}


def generate(venue: dict, date: str, demo_emails: list[str] | None = None) -> dict:
    b = Builder()
    b.story()
    loners = b.loners()
    b.singles()
    b.families_to_400()
    b.work_and_college()
    b.needs()
    b.arrival_and_leaving()
    b.unknown_homes()
    b.friendships(loners)
    rules = b.rules(venue)
    maybes = [g for g in b.guests.values() if g["id"] not in b.reserved and not g["vipLock"]]
    for g in b.rng.sample(maybes, 5):
        g["rsvp"] = "maybe"
    for gid, email in zip(("g001", "g020", "g030", "g041"), demo_emails or []):
        b.guests[gid]["email"] = email
    event = {
        "id": EVENT_ID, "name": "Sharma–Verma Wedding", "date": date, "ownerSub": "demo-owner", "venue": venue,
        "dinnerStart": "20:30", "dinnerEnd": "22:00", "planVersion": 0, "pendingChanges": 0, "demoMode": True,
        "createdAt": f"{date}T10:00:00+05:30",
    }
    return {"event": event, "guests": sorted(b.guests.values(), key=lambda g: g["id"]), "rules": rules}


def main() -> None:
    p = argparse.ArgumentParser(description="Generate the 400-guest sample wedding")
    p.add_argument("--venue", default=str(HERE / "venues" / "open_lawn_40.json"))
    p.add_argument("--out", default=str(HERE / "sample_event.json"))
    p.add_argument("--demo-emails", default="", help="up to 4 verified SES emails for g001, g020, g030, g041")
    p.add_argument("--date", default=datetime.now(IST).strftime("%Y-%m-%d"))
    a = p.parse_args()
    venue_file = Path(a.venue)
    venue = json.loads(venue_file.read_text(encoding="utf-8")) if venue_file.exists() else fallback_venue()
    data = generate(venue, a.date, [e.strip() for e in a.demo_emails.split(",") if e.strip()])
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    families = {g["familyId"] for g in data["guests"]}
    print(f"{a.out}: {len(data['guests'])} guests, {len(families)} families, {len(data['rules'])} rules")


if __name__ == "__main__":
    main()
