import json

import pytest

from kb import scoring, weather
from kb.scoring import compute, noise_at, plumes, smoke_at, table_scores, warmth_at, warnings

CALM = {"t": 8.0, "wind": 0.0, "windFrom": 270.0, "vis": 5000.0, "humidity": 80.0}
WEST_WIND = {"t": 8.0, "wind": 15.0, "windFrom": 270.0, "vis": 5000.0, "humidity": 80.0}  # blows from west to east


def lawn(features=(), tables=(), vtype="open_lawn"):
    return {"type": vtype, "size": {"w": 60, "h": 40}, "features": list(features), "tables": list(tables)}


def tbl(id_, x, y):
    return {"id": id_, "x": x, "y": y, "seats": 10, "wheelchairSlots": 0, "locked": False, "buffer": False, "singles": False}


# ---------- warmth ----------
def test_heater_raises_warmth_near_it():
    v = lawn([{"id": "H1", "type": "heater", "x": 10, "y": 10, "kind": "electric"}])
    near, far = warmth_at(11, 10, v, CALM), warmth_at(40, 30, v, CALM)
    assert near > far + 4
    assert far == pytest.approx(8.0, abs=0.01)


def test_open_side_facing_wind_is_colder():
    # Open side on the WEST edge, wind from the west -> blows straight in.
    v = lawn([{"id": "OS", "type": "open_side", "from": [0, 0], "to": [0, 40]}])
    by_open = warmth_at(2, 20, v, WEST_WIND)
    middle = warmth_at(30, 20, v, WEST_WIND)
    assert by_open < middle - 1
    # Same spot but the wind comes from the east: the open side is sheltered.
    east = dict(WEST_WIND, windFrom=90.0)
    assert warmth_at(2, 20, v, east) == pytest.approx(8.0, abs=0.01)


def test_indoor_bonus_and_exposure():
    v_open = lawn([{"id": "G1", "type": "gate", "x": 0, "y": 20, "open": True}])
    v_tent = dict(v_open, type="tent")
    assert warmth_at(30, 20, v_tent, CALM) == pytest.approx(12.0, abs=0.01)
    # wind chill through the gate hurts a tent less than a lawn
    drop_lawn = 8.0 - warmth_at(1, 20, v_open, WEST_WIND)
    drop_tent = 12.0 - warmth_at(1, 20, v_tent, WEST_WIND)
    assert drop_lawn > drop_tent > 0


def test_closed_gate_has_no_draught():
    v = lawn([{"id": "G1", "type": "gate", "x": 0, "y": 20, "open": False}])
    assert warmth_at(1, 20, v, WEST_WIND) == pytest.approx(8.0, abs=0.01)


# ---------- noise ----------
def test_noise_drops_6db_per_doubling():
    v = lawn([{"id": "DJ", "type": "dj_speaker", "x": 0, "y": 0, "db": 105}])
    assert noise_at(0, 2, v) == pytest.approx(105 - 6.02, abs=0.05)
    assert noise_at(0, 4, v) - noise_at(0, 8, v) == pytest.approx(6.02, abs=0.05)
    assert noise_at(0, 0.3, v) == pytest.approx(105, abs=0.01)  # clamp at 1 m


def test_noise_adds_sources_and_quiet_default():
    v = lawn([{"id": "DJ", "type": "dj_speaker", "x": 0, "y": 0, "db": 100},
              {"id": "DJ2", "type": "dj_speaker", "x": 0, "y": 0, "db": 100}])
    assert noise_at(0, 1, v) == pytest.approx(103.01, abs=0.05)
    assert noise_at(5, 5, lawn()) == scoring.QUIET_DB


# ---------- smoke ----------
def test_downwind_of_angithi_is_smoky_upwind_is_clean():
    v = lawn([{"id": "A1", "type": "angithi", "x": 20, "y": 20}])
    downwind = smoke_at(28, 20, v, WEST_WIND)   # 8 m east (wind blows west -> east)
    upwind = smoke_at(12, 20, v, WEST_WIND)
    assert downwind > 0.3
    assert upwind == 0
    assert smoke_at(40, 20, v, WEST_WIND) == 0       # beyond 15 m
    assert smoke_at(28, 30, v, WEST_WIND) == 0       # off to the side (> 30°)


def test_smoke_lingers_in_tent_and_clips():
    feats = [{"id": f"A{i}", "type": "angithi", "x": 20, "y": 20} for i in range(4)]
    assert smoke_at(22, 20, lawn(feats), WEST_WIND) == 1.0
    one = [{"id": "A1", "type": "angithi", "x": 20, "y": 20}]
    assert smoke_at(30, 20, lawn(one, vtype="tent"), WEST_WIND) == pytest.approx(
        1.5 * smoke_at(30, 20, lawn(one), WEST_WIND), abs=1e-9)


def test_electric_heater_makes_no_smoke_and_plumes():
    v = lawn([{"id": "H1", "type": "heater", "x": 20, "y": 20, "kind": "electric"},
              {"id": "B1", "type": "bonfire", "x": 5, "y": 5}])
    assert smoke_at(25, 20, v, WEST_WIND) == 0
    ps = plumes(v, WEST_WIND)
    assert ps == [{"source": "B1", "x": 5, "y": 5, "dirTo": 90.0, "len": 15.0, "halfAngle": 30.0}]


# ---------- warnings ----------
def test_tent_gas_heater_co_risk():
    v = lawn([{"id": "H3", "type": "heater", "x": 10, "y": 10, "kind": "gas"}], vtype="tent")
    codes = [w["code"] for w in warnings(v, CALM)]
    assert "CO_RISK" in codes
    assert "CO_RISK" not in [w["code"] for w in warnings(dict(v, type="open_lawn"), CALM)]


def test_fog_and_wind_warnings():
    foggy = dict(CALM, vis=200.0)
    assert [w["code"] for w in warnings(lawn(), foggy, 24)] == ["FOG"]
    assert "12 AM" in warnings(lawn(), foggy, 24)[0]["message"]
    assert warnings(lawn(), dict(CALM, wind=30.0)) [0]["code"] == "HIGH_WIND"
    assert warnings(lawn(), CALM) == []


def test_kids_near_flame_per_table():
    v = lawn([{"id": "A1", "type": "angithi", "x": 10, "y": 10}],
             [tbl("T12", 12, 10), tbl("T13", 20, 10)])
    ws = [w for w in warnings(v, CALM) if w["code"] == "KIDS_NEAR_FLAME"]
    assert len(ws) == 1 and ws[0]["tableId"] == "T12" and ws[0]["featureId"] == "A1"
    assert scoring.kids_unsafe_tables(v) == ["T12"]


# ---------- full compute on the real template ----------
@pytest.fixture(scope="module")
def lawn40(request):
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "data" / "venues" / "open_lawn_40.json"
    return json.loads(p.read_text())


def test_compute_open_lawn_template(lawn40):
    wx = weather.fallback_night()
    s = compute(lawn40, wx, 22)
    assert s["hour"] == 22 and s["weather"] == wx[22]
    assert set(s["tables"]) == {t["id"] for t in lawn40["tables"]}
    for sc in s["tables"].values():
        assert -10 < sc["warmth"] < 40 and 40 <= sc["noise"] <= 110 and 0 <= sc["smoke"] <= 1
    warmths = [sc["warmth"] for sc in s["tables"].values()]
    assert max(warmths) - min(warmths) > 2          # heaters make a visible difference
    assert any(sc["smoke"] > 0 for sc in s["tables"].values())
    assert {p["source"] for p in s["plumes"]} == {"A1", "A2", "BF1"}
    assert any(w["code"] == "KIDS_NEAR_FLAME" for w in s["warnings"])
    assert any(w["code"] == "FOG" for w in compute(lawn40, wx, 25)["warnings"])
    json.dumps(s)  # serialisable


def test_table_scores_accepts_hourly_dict_with_string_keys(lawn40):
    wx = {str(k): v for k, v in weather.fallback_night().items()}
    assert table_scores(lawn40, wx, 20) == table_scores(lawn40, wx["20"], 20)


# ---------- weather ----------
def test_fallback_night_shape():
    fb = weather.fallback_night()
    assert list(fb) == list(range(18, 27))
    assert fb[18]["t"] == 9 and fb[26]["t"] == 4
    assert fb[18]["vis"] == 2000 and fb[24]["vis"] == 150 and fb[26]["vis"] == 150
    assert all(w["windFrom"] == 300 and w["wind"] == 8 for w in fb.values())
    assert all(85 <= w["humidity"] <= 95 for w in fb.values())


def _fake_open_meteo(date="2026-12-20"):
    from datetime import date as d, timedelta
    d0 = d.fromisoformat(date)
    times, temps = [], []
    for day in (d0, d0 + timedelta(days=1)):
        for h in range(24):
            times.append(f"{day.isoformat()}T{h:02d}:00")
            temps.append(float(h))
    n = len(times)
    return {"hourly": {"time": times, "temperature_2m": temps, "wind_speed_10m": [5.0] * n,
                       "wind_direction_10m": [370.0] * n, "visibility": [800.0] * n,
                       "relative_humidity_2m": [90.0] * n}}


def test_parse_maps_next_day_hours():
    from datetime import date as d
    out = weather.parse(_fake_open_meteo(), d(2026, 12, 20))
    assert out[18]["t"] == 18 and out[23]["t"] == 23
    assert out[24]["t"] == 0 and out[26]["t"] == 2   # 00:00 and 02:00 next day
    assert out[20]["windFrom"] == 10                  # normalised to 0..360


def test_hourly_uses_api_and_falls_back(monkeypatch):
    seen = {}

    def fake_fetch(url, timeout):
        seen["url"] = url
        return _fake_open_meteo()

    monkeypatch.setattr(weather, "_fetch", fake_fetch)
    out = weather.hourly(26.9124, 75.7873, "2026-12-20")
    assert out[25]["t"] == 1
    assert "start_date=2026-12-20" in seen["url"] and "end_date=2026-12-21" in seen["url"]
    assert "timezone=Asia%2FKolkata" in seen["url"]

    def boom(url, timeout):
        raise OSError("network down")

    monkeypatch.setattr(weather, "_fetch", boom)
    assert weather.hourly(26.9, 75.8, "2026-12-20") == weather.fallback_night()
    assert weather.hourly(26.9, 75.8, "not-a-date") == weather.fallback_night()
