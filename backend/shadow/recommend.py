"""python -m shadow.recommend [--date 2026-12-18] [--len 3] [--snapshot FILE] [--save FILE]
Live Open-Meteo forecast (or a saved snapshot) + shadows -> best drying window per rooftop."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from common.forecast import fetch_raw, parse_response

from .availability import day_report, load_spots
from .geometry import ORIGIN_LAT, ORIGIN_LON, BuildingIndex, load_buildings


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-12-18")
    ap.add_argument("--len", type=int, default=3, dest="length", help="drying window length in hours")
    ap.add_argument("--snapshot", help="read forecast JSON from this file instead of the network")
    ap.add_argument("--save", help="after fetching live, save the raw forecast JSON here")
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[2]
    index = BuildingIndex(load_buildings(root / "data" / "buildings.geojson"))
    spots = load_spots(root / "data" / "spots.json")
    day = date.fromisoformat(args.date)

    if args.snapshot:
        raw = json.loads(Path(args.snapshot).read_text())
        src = f"snapshot {args.snapshot}"
    else:
        raw = fetch_raw(ORIGIN_LAT, ORIGIN_LON)
        src = "Open-Meteo live"
        if args.save:
            Path(args.save).write_text(json.dumps(raw))
            print(f"saved raw forecast -> {args.save}")
    forecast = parse_response(raw)

    rows = [h for h in sorted(forecast.values(), key=lambda h: h.label) if h.label.date() == day and 7 <= h.label.hour <= 18]
    if not rows:
        print(f"{args.date} is not in the forecast ({src}); forecast covers {min(forecast):%Y-%m-%d} to {max(forecast):%Y-%m-%d}", file=sys.stderr)
        sys.exit(1)

    print(f"forecast: {src} | hour label = END of hour")
    for h in rows:
        print(f"  {h.label:%H:%M}  cloud {h.cloud:3.0f}%  direct {h.direct:4.0f}  diffuse {h.diffuse:4.0f} W/m2  rain {h.precip_mm:.1f} mm ({h.precip_prob:.0f}%)  rh {h.rh:.0f}%")

    report = day_report(index, spots, forecast, day, ORIGIN_LAT, ORIGIN_LON, args.length)
    print(f"\n{args.date}: best {args.length} h drying window per rooftop (strip = hourly score 0-9, hours 07..18)")
    print(f"{'spot':>5} {'roof':>5} {'cap':>3} {'day':>5}  {'strip':<12}  best window")
    by_id = {s.id: s for s in spots}
    for sid, r in sorted(report.items(), key=lambda kv: -kv[1]["day_score"]):
        strip = "".join(str(min(9, int(h.score * 10))) for h in r["hours"])
        w = r["windows"][0] if r["windows"] else None
        best = f"{w.start:%H:%M}-{w.end:%H:%M}  avg {w.avg_score:.2f}" if w else "none (rain or no sun)"
        s = by_id[sid]
        print(f"{sid:>5} {s.height:>4.0f}m {s.capacity:>3} {r['day_score']:>5.2f}  {strip:<12}  {best}")


if __name__ == "__main__":
    main()
