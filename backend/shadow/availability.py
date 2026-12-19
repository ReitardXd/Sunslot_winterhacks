"""Per-spot hourly sun availability from shadows + real forecast, and best drying windows."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from common.forecast import Hour, label_for

from .geometry import BuildingIndex, Spot, is_sunlit, to_xy
from .sun import day_steps

# Heuristic constants (documented so they can be defended and tuned).
PEAK_WM2 = 700.0  # about clear-sky winter noon on a horizontal surface at 13 N
RAIN_MM = 0.2  # an hour with at least this much rain is a hard veto


@dataclass(frozen=True)
class HourScore:
    label: datetime  # end of the hour
    sunlit_frac: float  # fraction of the hour's daylight 15-min steps in direct sun
    direct: float
    diffuse: float
    effective_wm2: float  # sunlit_frac * direct + diffuse
    rain: bool
    score: float  # 0..1
    sun_min: int = 0  # minutes of direct sun in this hour (lit 15-min steps x 15)


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    avg_score: float


def load_spots(path: str | Path) -> list[Spot]:
    raw = json.loads(Path(path).read_text())
    return [
        Spot(id=s["id"], lon=s["lon"], lat=s["lat"], height=float(s["height"]), capacity=int(s.get("capacity", 1)))
        for s in raw
    ]


def hourly_scores(
    index: BuildingIndex, spot: Spot, day: date, forecast: dict[datetime, Hour], lat: float, lon: float, steps=None
) -> list[HourScore]:
    if steps is None:
        steps = day_steps(day, lat, lon)
    x, y = to_xy(spot.lon, spot.lat)
    step_min = int((steps[1][0] - steps[0][0]).total_seconds() // 60) if len(steps) > 1 else 15
    lit: dict[datetime, int] = defaultdict(int)
    tot: dict[datetime, int] = defaultdict(int)
    for t, alt, az in steps:
        lab = label_for(t)
        tot[lab] += 1
        if is_sunlit(index, x, y, spot.height, alt, az):
            lit[lab] += 1

    out: list[HourScore] = []
    for lab in sorted(tot):
        h = forecast.get(lab)
        if h is None:
            continue
        frac = lit[lab] / tot[lab]
        eff = frac * h.direct + h.diffuse  # shadows only block the beam, not the sky
        rain = h.precip_mm >= RAIN_MM
        if rain:
            score = 0.0
        else:
            base = min(1.0, eff / PEAK_WM2)
            hf = max(0.35, min(1.0, 1.25 - h.rh / 100))  # humid air dries slowly
            wf = 1 + min(h.wind_kmh, 20.0) * 0.01  # a little wind helps
            pf = 1 - 0.5 * min(100.0, h.precip_prob) / 100  # rain risk
            score = max(0.0, min(1.0, base * hf * wf * pf))
        out.append(HourScore(lab, frac, h.direct, h.diffuse, eff, rain, score, lit[lab] * step_min))
    return out


def best_windows(hours: list[HourScore], length_h: int = 3, top: int = 3) -> list[Window]:
    hours = sorted(hours, key=lambda h: h.label)
    cands: list[Window] = []
    for i in range(len(hours) - length_h + 1):
        w = hours[i : i + length_h]
        if any(h.rain for h in w):
            continue
        if any(w[j + 1].label - w[j].label != timedelta(hours=1) for j in range(length_h - 1)):
            continue
        avg = sum(h.score for h in w) / length_h
        cands.append(Window(start=w[0].label - timedelta(hours=1), end=w[-1].label, avg_score=avg))
    cands.sort(key=lambda c: (-c.avg_score, c.start))
    chosen: list[Window] = []
    for c in cands:
        if all(c.end <= k.start or c.start >= k.end for k in chosen):
            chosen.append(c)
        if len(chosen) == top:
            break
    return chosen


def day_report(index, spots, forecast, day: date, lat: float, lon: float, length_h: int = 3, top: int = 3) -> dict:
    steps = day_steps(day, lat, lon)
    report = {}
    for s in spots:
        hs = hourly_scores(index, s, day, forecast, lat, lon, steps)
        report[s.id] = {
            "hours": hs,
            "windows": best_windows(hs, length_h, top),
            "day_score": round(sum(h.score for h in hs), 3),
            # Counted in lit steps, not summed sunlit_frac: a sunrise hour with one lit step is 15 min, not 1 h.
            "direct_sun_h": round(sum(h.sun_min for h in hs) / 60, 2),
        }
    return report


def _ser(o):
    if isinstance(o, datetime):
        return o.isoformat()
    if isinstance(o, dict):
        return {k: _ser(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_ser(v) for v in o]
    if hasattr(o, "__dataclass_fields__"):
        return {k: _ser(getattr(o, k)) for k in o.__dataclass_fields__}
    return o


def to_jsonable(report: dict) -> dict:
    return _ser(report)
