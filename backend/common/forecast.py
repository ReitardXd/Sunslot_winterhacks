"""Open-Meteo hourly forecast. Radiation and precipitation values are for the PRECEDING hour,
so an hourly timestamp T describes the interval (T-1h, T]."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta

from shadow.sun import IST

URL = "https://api.open-meteo.com/v1/forecast"
HOURLY = [
    "temperature_2m",
    "relative_humidity_2m",
    "precipitation",
    "precipitation_probability",
    "cloud_cover",
    "wind_speed_10m",
    "direct_radiation",
    "diffuse_radiation",
]


@dataclass(frozen=True)
class Hour:
    label: datetime  # END of the hour the values cover, IST-aware
    temp_c: float
    rh: float
    precip_mm: float
    precip_prob: float
    cloud: float
    wind_kmh: float
    direct: float  # W/m^2 on a horizontal surface
    diffuse: float  # W/m^2


def fetch_raw(lat: float, lon: float, days: int = 3, timeout: float = 20.0) -> dict:
    q = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join(HOURLY),
            "timezone": "Asia/Kolkata",
            "forecast_days": days,
        }
    )
    req = urllib.request.Request(
        f"{URL}?{q}", headers={"User-Agent": "SunSlot-Hackathon/0.1 (WeMakeDevs x AWS WinterHacks 2026)"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def parse_response(data: dict) -> dict[datetime, Hour]:
    """Raises ValueError on a malformed payload (error body, missing or truncated columns),
    so callers can fall back to another source instead of failing on every request."""
    h = data.get("hourly") if isinstance(data, dict) else None
    if not isinstance(h, dict) or not isinstance(h.get("time"), list) or not h["time"]:
        reason = data.get("reason") if isinstance(data, dict) else None
        raise ValueError(f"forecast payload has no hourly data{f': {reason}' if reason else ''}")
    n = len(h["time"])
    short = [name for name in HOURLY if isinstance(h.get(name), list) and len(h[name]) != n]
    if short:
        raise ValueError(f"forecast columns do not match the {n} timestamps: {short}")

    def col(name: str, i: int, default: float) -> float:
        v = h.get(name)
        if v is None or v[i] is None:
            return default
        return float(v[i])

    out: dict[datetime, Hour] = {}
    for i, ts in enumerate(h["time"]):
        t = datetime.fromisoformat(ts).replace(tzinfo=IST)
        out[t] = Hour(
            label=t,
            temp_c=col("temperature_2m", i, 25.0),
            rh=col("relative_humidity_2m", i, 50.0),
            precip_mm=col("precipitation", i, 0.0),
            precip_prob=col("precipitation_probability", i, 0.0),
            cloud=col("cloud_cover", i, 0.0),
            wind_kmh=col("wind_speed_10m", i, 0.0),
            direct=col("direct_radiation", i, 0.0),
            diffuse=col("diffuse_radiation", i, 0.0),
        )
    return out


def fetch_forecast(lat: float, lon: float, days: int = 3) -> dict[datetime, Hour]:
    return parse_response(fetch_raw(lat, lon, days))


def label_for(step_start: datetime) -> datetime:
    """Forecast hour label covering a 15-min step that starts at step_start."""
    mid = step_start + timedelta(minutes=7.5)
    return mid.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
