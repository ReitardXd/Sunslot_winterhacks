"""python -m scheduler.make_households [--n 90] [--force]
Writes synthetic demo households (availability windows, some with bad history) to data/households.json."""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

# ((avail_start, avail_end), weight): all-day, morning, afternoon, midday, late afternoon
WINDOWS = [((8, 17), 35), ((8, 13), 20), ((12, 17), 20), ((10, 15), 15), ((14, 17), 10)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=90)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    dest = Path(__file__).resolve().parents[2] / "data" / "households.json"
    if dest.exists() and not args.force:
        print(f"{dest} exists. Re-run with --force to overwrite.", file=sys.stderr)
        sys.exit(3)

    rng = random.Random(7)
    wins, wts = zip(*WINDOWS)
    out = []
    for i in range(1, args.n + 1):
        a, b = rng.choices(wins, weights=wts)[0]
        past = round(rng.uniform(0.3, 0.9), 2) if rng.random() < 0.6 else None
        out.append({"id": f"H{i:03d}", "avail_start": a, "avail_end": b, "past_avg": past})
    dest.write_text(json.dumps(out, indent=1))
    print(f"{len(out)} households -> {dest}")


if __name__ == "__main__":
    main()
