"""python -m shadow.demo [--date 2026-12-18] [--n 8]
Prints a per-rooftop sunlit strip for the day: '#' = sun, '.' = shade."""
from __future__ import annotations

import argparse
import random
from datetime import date
from pathlib import Path

from .geometry import ORIGIN_LAT, ORIGIN_LON, BuildingIndex, is_sunlit, load_buildings
from .sun import day_steps


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-12-18")
    ap.add_argument("--n", type=int, default=8)
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[2]
    buildings = load_buildings(root / "data" / "buildings.geojson")
    index = BuildingIndex(buildings)
    steps = day_steps(date.fromisoformat(args.date), ORIGIN_LAT, ORIGIN_LON)

    cand = [b for b in buildings if 9 <= b.height <= 15]
    picks = random.Random(0).sample(cand, min(args.n, len(cand)))

    print(f"{len(buildings)} buildings | max height {index.max_height:.0f} m")
    print(f"{args.date}: sun above 3 deg {steps[0][0]:%H:%M}-{steps[-1][0]:%H:%M} IST, 15-min steps")
    print(f"{'building':>11} {'roof':>5}  {'#=sun .=shade':<{len(steps)}}  hours")
    for b in picks:
        c = b.polygon.representative_point()
        series = [is_sunlit(index, c.x, c.y, b.height, alt, az) for _, alt, az in steps]
        strip = "".join("#" if s else "." for s in series)
        print(f"{str(b.id):>11} {b.height:>4.0f}m  {strip}  {sum(series) * 0.25:4.1f}")


if __name__ == "__main__":
    main()
