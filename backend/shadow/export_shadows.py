"""python -m shadow.export_shadows [--date 2026-12-18]
Precomputes merged ground shadows for every 15-min step of the day and writes
frontend/public/data/shadows.json, keyed by minutes since midnight IST."""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from .geometry import ORIGIN_LAT, ORIGIN_LON, BuildingIndex, load_buildings, shadows_geojson
from .sun import day_steps


def round_coords(c, nd: int = 6):
    if isinstance(c, (int, float)):
        return round(c, nd)
    return [round_coords(x, nd) for x in c]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-12-18")
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[2]
    index = BuildingIndex(load_buildings(root / "data" / "buildings.geojson"))
    steps = day_steps(date.fromisoformat(args.date), ORIGIN_LAT, ORIGIN_LON)

    out = {"date": args.date, "step_min": 15, "steps": {}}
    for t, alt, az in steps:
        fc = shadows_geojson(index, alt, az)
        for f in fc["features"]:
            f["geometry"]["coordinates"] = round_coords(f["geometry"]["coordinates"])
        out["steps"][str(t.hour * 60 + t.minute)] = fc

    dest = root / "frontend" / "public" / "data" / "shadows.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, separators=(",", ":")))
    keys = sorted(int(k) for k in out["steps"])
    print(f"{len(keys)} steps ({keys[0] // 60:02d}:{keys[0] % 60:02d}-{keys[-1] // 60:02d}:{keys[-1] % 60:02d} IST), {dest.stat().st_size / 1e6:.2f} MB -> {dest}")


if __name__ == "__main__":
    main()
