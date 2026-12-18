"""Tonight's weather from Open-Meteo (free, no key), hours 18..26.

hourly(lat, lng, date) -> {18: WeatherHour, …, 26: WeatherHour}
  18..23 are hours of `date`; 24, 25, 26 are 00:00, 01:00, 02:00 of the next day.
  WeatherHour = {t: °C, wind: km/h, windFrom: degrees, vis: metres, humidity: %}

If the API fails, times out, the date is out of the forecast range, or any
value is missing, a fixed cold foggy north-Indian winter night is returned
(see fallback_night) so the app always has something to show.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date as date_cls, timedelta

API = "https://api.open-meteo.com/v1/forecast"
HOURS = list(range(18, 27))
_FIELDS = ("temperature_2m", "wind_speed_10m", "wind_direction_10m", "visibility", "relative_humidity_2m")
_FALLBACK_VIS = {18: 2000, 19: 1700, 20: 1300, 21: 900, 22: 600, 23: 300, 24: 150, 25: 150, 26: 150}


def fallback_night() -> dict[int, dict]:
    """Cold foggy night: 9°C at 6 PM down to 4°C at 2 AM, light WNW wind, fog from midnight."""
    out = {}
    for i, h in enumerate(HOURS):
        out[h] = {
            "t": round(9 - 5 * i / (len(HOURS) - 1), 1),
            "wind": 8.0,
            "windFrom": 300.0,
            "vis": float(_FALLBACK_VIS[h]),
            "humidity": round(85 + 10 * i / (len(HOURS) - 1), 1),
        }
    return out


def _url(lat: float, lng: float, d: date_cls) -> str:
    params = {
        "latitude": f"{lat:.4f}",
        "longitude": f"{lng:.4f}",
        "hourly": ",".join(_FIELDS),
        "timezone": "Asia/Kolkata",
        "start_date": d.isoformat(),
        "end_date": (d + timedelta(days=1)).isoformat(),
    }
    return API + "?" + urllib.parse.urlencode(params, safe=",")


def _fetch(url: str, timeout: float) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310 (fixed https host)
        return json.loads(resp.read().decode("utf-8"))


def parse(data: dict, d: date_cls) -> dict[int, dict]:
    """Open-Meteo JSON -> {18..26: WeatherHour}. Raises ValueError if anything is missing."""
    hourly_data = data["hourly"]
    index = {t: i for i, t in enumerate(hourly_data["time"])}
    nxt = d + timedelta(days=1)
    out: dict[int, dict] = {}
    for h in HOURS:
        day, hh = (d, h) if h < 24 else (nxt, h - 24)
        i = index.get(f"{day.isoformat()}T{hh:02d}:00")
        if i is None:
            raise ValueError(f"hour {h} missing")
        vals = [hourly_data[f][i] for f in _FIELDS]
        if any(v is None for v in vals):
            raise ValueError(f"hour {h} has missing values")
        t, wind, wdir, vis, hum = (float(v) for v in vals)
        out[h] = {"t": round(t, 1), "wind": round(wind, 1), "windFrom": round(wdir % 360, 0),
                  "vis": round(vis, 0), "humidity": round(hum, 0)}
    return out


def hourly(lat: float, lng: float, date: str, timeout: float = 6.0) -> dict[int, dict]:
    try:
        d = date_cls.fromisoformat(date)
        return parse(_fetch(_url(lat, lng, d), timeout), d)
    except Exception as exc:  # noqa: BLE001 - any failure -> fallback
        print(json.dumps({"msg": "weather fallback", "date": date, "error": str(exc)[:200]}))
        return fallback_night()


def is_fallback(weather: dict) -> bool:
    """True if `weather` is exactly the fallback night (useful for a UI hint)."""
    return weather == fallback_night()
