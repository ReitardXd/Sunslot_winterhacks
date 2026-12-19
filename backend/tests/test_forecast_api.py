"""Live forecast failure modes: the API must fall back to the snapshot, per date, and retry soon."""
import json
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

os.environ["SUNSLOT_OFFLINE"] = "1"  # tests never hit the network

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402

client = TestClient(main.app)
SNAP = json.loads((Path(__file__).resolve().parents[2] / "data" / "forecast-snapshot.json").read_text())
SNAP_DAYS = sorted({t[:10] for t in SNAP["hourly"]["time"]})


def shifted(days: int) -> dict:
    """The snapshot moved forward by `days`, standing in for a live response."""
    raw = json.loads(json.dumps(SNAP))
    raw["hourly"]["time"] = [
        (datetime.fromisoformat(t) + timedelta(days=days)).isoformat(timespec="minutes") for t in raw["hourly"]["time"]
    ]
    return raw


@pytest.fixture
def live(monkeypatch):
    """Turn live fetching on and let a test choose what Open-Meteo returns."""
    calls = []

    def use(payload):
        def fake_fetch(*a, **k):
            calls.append(1)
            if isinstance(payload, Exception):
                raise payload
            return payload

        monkeypatch.setattr(main, "fetch_raw", fake_fetch)

    monkeypatch.setenv("SUNSLOT_OFFLINE", "0")
    main._fc.clear()
    yield use, calls
    main._fc.clear()


def test_date_missing_from_live_window_comes_from_snapshot(live):
    use, _ = live
    use(shifted(2))  # live covers only the last snapshot day onwards
    first, last = SNAP_DAYS[0], SNAP_DAYS[-1]
    old = client.get(f"/api/availability?date={first}")
    assert old.status_code == 200 and old.json()["source"] == "snapshot"
    new = client.get(f"/api/availability?date={last}")
    assert new.status_code == 200 and new.json()["source"] == "open-meteo-live"


@pytest.mark.parametrize(
    "payload",
    [
        {"error": True, "reason": "Parameter 'hourly' is invalid"},  # error body sent with HTTP 200
        {"hourly": {**SNAP["hourly"], "direct_radiation": SNAP["hourly"]["direct_radiation"][:10]}},  # truncated
        {"hourly": {"time": []}},
        TimeoutError("network down"),
    ],
    ids=["error-body", "truncated-column", "empty", "timeout"],
)
def test_bad_live_payload_falls_back_to_snapshot(live, payload):
    use, _ = live
    use(payload)
    r = client.get(f"/api/forecast?date={SNAP_DAYS[-1]}")
    assert r.status_code == 200 and r.json()["source"] == "snapshot"


def test_failed_fetch_is_retried_soon_not_after_30_min(live):
    use, calls = live
    use(TimeoutError("network down"))
    client.get(f"/api/forecast?date={SNAP_DAYS[-1]}")
    assert main._fc["until"] - time.time() <= main.FORECAST_RETRY_S
    main._fc["until"] = 0  # pretend the retry delay has passed
    use(shifted(0))
    r = client.get(f"/api/forecast?date={SNAP_DAYS[-1]}")
    assert r.json()["source"] == "open-meteo-live" and len(calls) == 2
    assert main._fc["until"] - time.time() > main.FORECAST_RETRY_S  # good data is kept for the full TTL


def test_dates_endpoint_lists_only_plannable_days(live):
    use, _ = live
    use(TimeoutError("offline"))
    d = client.get("/api/dates").json()
    assert d["dates"], "at least one date"
    for item in d["dates"]:
        assert client.get(f"/api/availability?date={item['date']}").status_code == 200
    assert [x["date"] for x in d["dates"]] == sorted(x["date"] for x in d["dates"])


def test_dates_endpoint_prefers_today_onwards(live, monkeypatch):
    use, _ = live
    use(shifted(0))
    today = datetime.fromisoformat(SNAP_DAYS[-1]).replace(tzinfo=main.IST)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return today

    monkeypatch.setattr(main, "datetime", Clock)
    d = client.get("/api/dates").json()
    assert [x["date"] for x in d["dates"]] == [SNAP_DAYS[-1]]
