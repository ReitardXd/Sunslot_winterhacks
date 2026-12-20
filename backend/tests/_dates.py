"""Test dates come from the saved forecast snapshot, so refreshing the snapshot never breaks the suite."""
import json
from pathlib import Path

_raw = json.loads((Path(__file__).resolve().parents[2] / "data" / "forecast-snapshot.json").read_text())
_times = _raw["hourly"]["time"]
_full = [d for d in sorted({t[:10] for t in _times}) if sum(t.startswith(d) for t in _times) == 24]
assert len(_full) >= 2, "snapshot needs 2+ full days; refresh: python -m shadow.recommend --save ../data/forecast-snapshot.json"

DAY = _full[1] if len(_full) >= 3 else _full[0]  # a date the API can schedule
OTHER_DAY = _full[-1]  # a covered date that no test ever schedules (used for "no stored plan" checks)
