"""Data shapes from contract Section 7 (TypedDicts) + small helpers.

JSON is camelCase everywhere, so the TypedDict field names are camelCase too.
"""
from __future__ import annotations

import secrets
import string
from typing import Any, Literal, NotRequired, TypedDict

# ---------- Event & venue ----------
VenueType = Literal["open_lawn", "tent", "banquet_hall", "farmhouse", "rooftop"]
FeatureType = Literal[
    "gate", "open_side", "stage", "mandap", "dj_speaker", "dance_floor", "buffet",
    "heater", "angithi", "bonfire", "washroom", "ramp", "pillar", "entrance_kiosk",
]


class LatLng(TypedDict):
    lat: float
    lng: float


class Location(TypedDict):
    lat: float
    lng: float
    city: str


class Size(TypedDict):
    w: float
    h: float


class Table(TypedDict):
    id: str
    x: float
    y: float
    seats: int
    wheelchairSlots: int
    locked: bool
    buffer: bool
    singles: bool


# Functional syntax because "from" is a Python keyword.
Feature = TypedDict("Feature", {
    "id": str,
    "type": FeatureType,
    "x": NotRequired[float],
    "y": NotRequired[float],
    "w": NotRequired[float],
    "h": NotRequired[float],
    "r": NotRequired[float],
    "from": NotRequired[list[float]],
    "to": NotRequired[list[float]],
    "open": NotRequired[bool],
    "kind": NotRequired[Literal["electric", "gas", "coal"]],
    "kw": NotRequired[float],
    "db": NotRequired[float],
    "portable": NotRequired[bool],
    "counters": NotRequired[list[Literal["main", "jain", "kids"]]],
    "label": NotRequired[str],
})


class Venue(TypedDict):
    name: str
    type: VenueType
    location: Location
    size: Size
    eventStart: str
    pheraMuhurat: str
    tables: list[Table]
    features: list[Feature]


class Event(TypedDict):
    id: str
    name: str
    date: str
    ownerSub: str
    venue: Venue
    dinnerStart: str
    dinnerEnd: str
    planVersion: int
    pendingChanges: int
    demoMode: bool
    createdAt: str


# ---------- Guests ----------
Need = Literal["wheelchair", "asthma", "pregnant", "infant", "hearing", "elderly_frail", "diet_jain", "diet_kids"]
Leaving = str  # "after_dinner" | "after_pheras" | "all_night" | "HH:MM"
GuestStatus = Literal["expected", "arrived", "held", "released", "no_show"]
AgeBand = Literal["0-12", "13-17", "18-25", "26-35", "36-50", "51-65", "66+"]


class Traits(TypedDict):
    city: str | None
    work: str | None
    college: str | None
    ageBand: AgeBand


class Guest(TypedDict):
    id: str
    token: str
    eventId: str
    name: str
    nameHi: str
    familyId: str
    side: Literal["bride", "groom"]
    age: int
    gender: Literal["f", "m", "o"]
    needs: list[Need]
    knows: list[str]
    traits: Traits
    singlesOptIn: bool
    vipLock: bool
    expectedArrival: str
    leaving: Leaving
    homeArea: str | None
    homeLatLng: LatLng | None
    hasCar: bool
    email: str | None
    lang: Literal["hi", "en"]
    rsvp: Literal["yes", "no", "maybe"]
    tableId: str | None
    status: GuestStatus


# ---------- Rules ----------
RuleKind = Literal["apart", "together", "same_table", "prefer_near", "prefer_far", "fixed_table"]


class Rule(TypedDict):
    id: str
    kind: RuleKind
    guests: list[str]
    family: NotRequired[str]
    feature: NotRequired[str]
    tableId: NotRequired[str]
    hard: bool
    outOfSight: NotRequired[bool]
    weight: int
    source: str
    confidence: float


# ---------- Scores ----------
class TableScore(TypedDict):
    warmth: float
    noise: float
    smoke: float


class WeatherHour(TypedDict):
    t: float
    wind: float
    windFrom: float
    vis: float
    humidity: float


class Plume(TypedDict):
    source: str
    x: float
    y: float
    dirTo: float
    len: float
    halfAngle: float


class Warning(TypedDict):
    code: Literal["CO_RISK", "KIDS_NEAR_FLAME", "FOG", "HIGH_WIND"]
    message: str
    featureId: NotRequired[str]
    tableId: NotRequired[str]


class Scores(TypedDict):
    hour: int
    weather: WeatherHour
    tables: dict[str, TableScore]
    plumes: list[Plume]
    warnings: list[Warning]


# ---------- Plan ----------
class PlanMetrics(TypedDict):
    knowsNobody: int
    warmSeatsToPriorityPct: float
    feudsSeparated: int
    solveSeconds: float
    objective: float


class Plan(TypedDict):
    version: int
    status: Literal["solving", "done", "failed"]
    mode: Literal["full", "replan"]
    relaxed: bool
    assign: dict[str, str]
    moved: list[str]
    metrics: PlanMetrics
    reasons: dict[str, list[str]]
    explanations: dict[str, str]
    createdAt: str
    error: NotRequired[str]


# ---------- Live night ----------
class Hold(TypedDict):
    guestId: str
    familyId: str
    tableId: str
    state: Literal["asking", "waiting_eta", "arrived", "released", "locked"]
    attempt: int
    etaMin: NotRequired[int]
    until: NotRequired[str]
    taskToken: NotRequired[str]
    executionArn: str
    updatedAt: str


class Offer(TypedDict):
    id: str
    tableId: str
    seats: int
    offeredTo: list[str]
    acceptedBy: str | None
    createdAt: str
    expiresAt: str


class Feedback(TypedDict):
    tableId: str
    type: Literal["cold", "loud", "access"]
    token: str | None
    ts: str


class Fix(TypedDict):
    id: str
    kind: Literal["shawls", "heater_move", "swap", "chair", "wheelchair_space", "replan_guest"]
    text: str
    textHi: NotRequired[str]
    params: dict[str, Any]
    effort: Literal[1, 2, 3]
    needsConsent: bool


class AlertCounts(TypedDict):
    cold: int
    loud: int
    access: int


class Alert(TypedDict):
    tableId: str
    counts: AlertCounts
    fixes: list[Fix]
    status: Literal["open", "resolved"]
    updatedAt: str


class Swap(TypedDict):
    id: str
    a: str
    b: str
    fromTable: str
    toTable: str
    state: Literal["pending", "accepted", "declined"]
    createdAt: str


Direction = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


class Ride(TypedDict):
    id: str
    guests: list[str]
    leaveAt: str
    gateId: str
    driverId: str | None
    area: str
    direction: Direction
    distanceKm: float
    fogAdvice: str | None


class VoiceCandidate(TypedDict):
    guestId: str
    name: str
    hint: str


class VoiceQuery(TypedDict):
    id: str
    eventId: str
    status: Literal["uploaded", "transcribing", "thinking", "ask_which", "done", "failed"]
    transcript: NotRequired[str]
    intent: NotRequired[Literal["table", "dinner", "ride", "cold", "photo", "other"]]
    guestId: NotRequired[str | None]
    candidates: NotRequired[list[VoiceCandidate]]
    answerText: NotRequired[str]
    answerTextHi: NotRequired[str]
    audioUrl: NotRequired[str]
    error: NotRequired[str]


# ---------- Helpers ----------
_ID_ALPHABET = string.ascii_lowercase + string.digits
# Lengths of the random part after the prefix (contract Section 12).
_ID_LENGTHS = {"e": 6, "o": 8, "s": 8, "v": 10}


def age_band(age: int) -> str:
    """Age in years -> AgeBand."""
    if age <= 12:
        return "0-12"
    if age <= 17:
        return "13-17"
    if age <= 25:
        return "18-25"
    if age <= 35:
        return "26-35"
    if age <= 50:
        return "36-50"
    if age <= 65:
        return "51-65"
    return "66+"


def new_id(prefix: str) -> str:
    """Short random id: "e"+6 chars, "o"+8, "s"+8, "v"+10 (others: 8)."""
    n = _ID_LENGTHS.get(prefix, 8)
    return prefix + "".join(secrets.choice(_ID_ALPHABET) for _ in range(n))


def new_token() -> str:
    """22-char url-safe random token for guest links and QR codes."""
    return secrets.token_urlsafe(16)


def hhmm_to_hour(hhmm: str) -> float:
    """"19:30" -> 19.5. Times before 12:00 count as the next day: "01:30" -> 25.5."""
    try:
        h_str, m_str = hhmm.strip().split(":")
        h, m = int(h_str), int(m_str)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"bad time {hhmm!r}, expected HH:MM") from exc
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError(f"bad time {hhmm!r}, expected HH:MM")
    hour = h + m / 60
    if h < 12:
        hour += 24
    return hour


def leaving_to_hour(leaving: str, event: dict) -> float:
    """Guest.leaving -> hour on the 18..26 scale.

    after_dinner -> event.dinnerEnd; after_pheras -> venue.pheraMuhurat + 1 h;
    all_night -> 26; "HH:MM" -> hhmm_to_hour.
    """
    if leaving == "after_dinner":
        return hhmm_to_hour(event.get("dinnerEnd") or "22:00")
    if leaving == "after_pheras":
        venue = event.get("venue") or {}
        return hhmm_to_hour(venue.get("pheraMuhurat") or "01:30") + 1
    if leaving == "all_night":
        return 26.0
    return hhmm_to_hour(leaving)
