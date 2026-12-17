"""NOAA solar position, no external deps. India has no DST, so IST is a fixed offset."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
MIN_ALT = 3.0  # degrees; below this the sun is too weak to dry clothes and shadows get absurdly long

_rad = math.radians
_deg = math.degrees


def _clamp(v: float) -> float:
    return max(-1.0, min(1.0, v))


def _julian_day(dt_utc: datetime) -> float:
    y, m = dt_utc.year, dt_utc.month
    d = dt_utc.day + (dt_utc.hour + (dt_utc.minute + dt_utc.second / 60) / 60) / 24
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + b - 1524.5


def solar_position(dt: datetime, lat: float, lon: float) -> tuple[float, float]:
    """Return (altitude_deg, azimuth_deg). Azimuth is clockwise from north (E=90, S=180, W=270)."""
    if dt.tzinfo is None:
        raise ValueError("dt must be timezone-aware")
    u = dt.astimezone(timezone.utc)
    jc = (_julian_day(u) - 2451545.0) / 36525.0

    l0 = (280.46646 + jc * (36000.76983 + jc * 0.0003032)) % 360
    m = 357.52911 + jc * (35999.05029 - 0.0001537 * jc)
    e = 0.016708634 - jc * (0.000042037 + 0.0000001267 * jc)
    c = (
        math.sin(_rad(m)) * (1.914602 - jc * (0.004817 + 0.000014 * jc))
        + math.sin(_rad(2 * m)) * (0.019993 - 0.000101 * jc)
        + math.sin(_rad(3 * m)) * 0.000289
    )
    true_long = l0 + c
    omega = 125.04 - 1934.136 * jc
    app_long = true_long - 0.00569 - 0.00478 * math.sin(_rad(omega))
    obliq = 23 + (26 + (21.448 - jc * (46.815 + jc * (0.00059 - jc * 0.001813))) / 60) / 60
    obliq_corr = obliq + 0.00256 * math.cos(_rad(omega))
    decl = math.asin(math.sin(_rad(obliq_corr)) * math.sin(_rad(app_long)))  # radians

    y = math.tan(_rad(obliq_corr / 2)) ** 2
    eq_time = 4 * _deg(
        y * math.sin(2 * _rad(l0))
        - 2 * e * math.sin(_rad(m))
        + 4 * e * y * math.sin(_rad(m)) * math.cos(2 * _rad(l0))
        - 0.5 * y * y * math.sin(4 * _rad(l0))
        - 1.25 * e * e * math.sin(2 * _rad(m))
    )  # minutes

    minutes_utc = u.hour * 60 + u.minute + u.second / 60
    true_solar_min = (minutes_utc + eq_time + 4 * lon) % 1440
    ha = true_solar_min / 4 - 180  # hour angle, degrees

    phi = _rad(lat)
    cos_zen = _clamp(
        math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(_rad(ha))
    )
    zen = math.acos(cos_zen)
    alt = 90 - _deg(zen)

    denom = math.cos(phi) * math.sin(zen)
    if abs(denom) < 1e-9:
        az = 180.0
    else:
        cos_az = _clamp((math.sin(phi) * math.cos(zen) - math.sin(decl)) / denom)
        a = _deg(math.acos(cos_az))
        az = (a + 180) % 360 if ha > 0 else (540 - a) % 360
    return alt, az


def day_steps(
    day: date, lat: float, lon: float, step_min: int = 15, min_alt: float = MIN_ALT
) -> list[tuple[datetime, float, float]]:
    """(time_IST, altitude, azimuth) for every step on `day` where the sun is above min_alt."""
    start = datetime(day.year, day.month, day.day, tzinfo=IST)
    out = []
    for i in range(0, 24 * 60, step_min):
        t = start + timedelta(minutes=i)
        alt, az = solar_position(t, lat, lon)
        if alt >= min_alt:
            out.append((t, alt, az))
    return out
