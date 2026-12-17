"""python -m shadow.make_spots [--n 12] [--center lon,lat] [--radius 300] [--force]
Picks demo rooftop spots stratified by December sunlit hours (so some are great, some poor),
into data/spots.json. Refuses to overwrite without --force."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .geometry import ORIGIN_LAT, ORIGIN_LON, BuildingIndex, is_sunlit, load_buildings, to_lonlat, to_xy
from .sun import day_steps


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12)
    ap.add_argument("--center", default="80.2465,12.9735")  # lon,lat of the dense cluster
    ap.add_argument("--radius", type=float, default=300.0)
    ap.add_argument("--min-dist", type=float, default=30.0)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[2]
    dest = root / "data" / "spots.json"
    if dest.exists() and not args.force:
        print(f"{dest} exists (may be hand-edited). Re-run with --force to overwrite.", file=sys.stderr)
        sys.exit(3)

    buildings = load_buildings(root / "data" / "buildings.geojson")
    index = BuildingIndex(buildings)
    steps = day_steps(date(2026, 12, 18), ORIGIN_LAT, ORIGIN_LON)
    clon, clat = (float(v) for v in args.center.split(","))
    cx, cy = to_xy(clon, clat)

    cands = []  # (sunlit_hours, building, point)
    for b in buildings:
        if not (4 <= b.height <= 21 and 50 <= b.polygon.area <= 500):
            continue
        p = b.polygon.representative_point()
        if ((p.x - cx) ** 2 + (p.y - cy) ** 2) ** 0.5 > args.radius:
            continue
        hrs = sum(is_sunlit(index, p.x, p.y, b.height, alt, az) for _, alt, az in steps) * 0.25
        cands.append((hrs, b, p))
    cands.sort(key=lambda c: (c[0], str(c[1].id)))
    if len(cands) < args.n:
        print(f"only {len(cands)} candidates; widen --radius", file=sys.stderr)
        sys.exit(1)

    picked = []
    for k in range(args.n):
        target = round(k * (len(cands) - 1) / max(1, args.n - 1))
        for i in sorted(range(len(cands)), key=lambda j: abs(j - target)):
            hrs, b, p = cands[i]
            if any(b is pb for _, pb, _ in picked):
                continue
            if all(((p.x - q.x) ** 2 + (p.y - q.y) ** 2) ** 0.5 >= args.min_dist for _, _, q in picked):
                picked.append(cands[i])
                break

    spots = []
    for i, (hrs, b, p) in enumerate(sorted(picked, key=lambda c: str(c[1].id)), 1):
        lon, lat = to_lonlat(p.x, p.y)
        spots.append(
            {
                "id": f"S{i:02d}",
                "building_id": b.id,
                "lon": round(lon, 7),
                "lat": round(lat, 7),
                "height": b.height,
                "capacity": max(2, min(6, round(b.polygon.area / 30))),
                "sun_hours_dec18": hrs,
            }
        )
    dest.write_text(json.dumps(spots, indent=2))
    hs = sorted(s["sun_hours_dec18"] for s in spots)
    print(f"{len(spots)} spots (of {len(cands)} candidates) -> {dest}")
    print(f"sunlit hours on 2026-12-18: min {hs[0]:.2f} | median {hs[len(hs)//2]:.2f} | max {hs[-1]:.2f}")


if __name__ == "__main__":
    main()
