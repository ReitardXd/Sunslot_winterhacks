"""python -m scheduler.demo [--date 2026-12-19] [--cancel 8] [--time 8]
Real shadows + saved forecast -> slot table -> FCFS vs greedy vs CP-SAT, then a cancellation re-solve."""
from __future__ import annotations

import argparse
import json
import random
from datetime import date
from pathlib import Path

from common.forecast import parse_response
from shadow.availability import day_report, load_spots
from shadow.geometry import ORIGIN_LAT, ORIGIN_LON, BuildingIndex, load_buildings

from .model import DUR, Weights, baseline, diff, load_households, slot_table, solve, stats


def row(name: str, plan, table) -> None:
    s = stats(plan, table)
    print(f"{name:<14}{s['served']:>7}{s['unserved']:>7}{s['total']:>9.2f}{s['mean']:>8.3f}{s['p10']:>8.3f}{s['worst']:>8.3f}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-12-19")
    ap.add_argument("--cancel", type=int, default=8)
    ap.add_argument("--time", type=float, default=8.0, help="solver time limit, seconds")
    args = ap.parse_args()

    root = Path(__file__).resolve().parents[2]
    index = BuildingIndex(load_buildings(root / "data" / "buildings.geojson"))
    spots = load_spots(root / "data" / "spots.json")
    forecast = parse_response(json.loads((root / "data" / "forecast-snapshot.json").read_text()))
    households = load_households(root / "data" / "households.json")

    report = day_report(index, spots, forecast, date.fromisoformat(args.date), ORIGIN_LAT, ORIGIN_LON)
    table = slot_table(report, DUR)
    cap_total = sum(s.capacity for s in spots)
    print(f"{args.date}: {len(households)} households | {len(spots)} spots (capacity {cap_total}/hour) | {len(table)} usable {DUR}h slots")

    fcfs = baseline(households, spots, table, DUR, "fcfs")
    greedy = baseline(households, spots, table, DUR, "greedy")
    opt = solve(households, spots, table, DUR, time_limit=args.time)

    print(f"\n{'plan':<14}{'served':>7}{'unserv':>7}{'total':>9}{'mean':>8}{'p10':>8}{'worst':>8}   (slot quality 0..{DUR})")
    row("FCFS", fcfs, table)
    row("greedy-best", greedy, table)
    row(f"CP-SAT ({opt.status})", opt, table)
    f, g, o = stats(fcfs, table), stats(greedy, table), stats(opt, table)
    print(f"\nCP-SAT vs FCFS:   total {100 * (o['total'] / f['total'] - 1):+.1f}%  mean {100 * (o['mean'] / f['mean'] - 1):+.1f}%  worst {o['worst'] - f['worst']:+.2f}")
    print(f"CP-SAT vs greedy: total {100 * (o['total'] / g['total'] - 1):+.1f}%  mean {100 * (o['mean'] / g['mean'] - 1):+.1f}%  worst {o['worst'] - g['worst']:+.2f}")
    print(f"solve time {opt.solve_s:.2f}s")

    k = min(args.cancel, len(opt.assign))
    cancelled = sorted(random.Random(1).sample(sorted(opt.assign), k))
    remaining = [h for h in households if h.id not in cancelled]
    prev = {h: v for h, v in opt.assign.items() if h not in cancelled}
    stable = solve(remaining, spots, table, DUR, prev=prev, time_limit=args.time)
    free = solve(remaining, spots, table, DUR, prev=prev, time_limit=args.time, w=Weights(move=0))

    print(f"\ncancel {k} bookings ({', '.join(cancelled)}) and re-solve:")
    print(f"{'re-solve':<22}{'moved':>6}{'served':>8}{'total':>9}")
    for name, p in (("with move penalty", stable), ("no move penalty", free)):
        d = diff(prev, p.assign, cancelled)
        s = stats(p, table)
        print(f"{name:<22}{len(d['moved']):>6}{s['served']:>8}{s['total']:>9.2f}")

    d = diff(prev, stable.assign, cancelled)
    print(f"\ndiff (with move penalty): kept {len(d['kept'])}, moved {len(d['moved'])}, added {len(d['added'])}, dropped {len(d['dropped'])}")
    for hid, (a, b) in list(d["moved"].items())[:10]:
        print(f"  {hid}: {a[0]} {a[1]:02d}:00 -> {b[0]} {b[1]:02d}:00")


if __name__ == "__main__":
    main()
