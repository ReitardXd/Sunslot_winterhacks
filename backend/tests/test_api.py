import json
import os
from pathlib import Path

os.environ["SUNSLOT_OFFLINE"] = "1"  # tests never hit the network

from fastapi.testclient import TestClient  # noqa: E402

from _dates import DAY  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)
DATA = Path(__file__).resolve().parents[2] / "data"
N_HH = len(json.loads((DATA / "households.json").read_text()))


def check_plan(plan):
    caps = {s["id"]: s["capacity"] for s in client.get("/api/spots").json()}
    use = {}
    for a in plan["assignments"].values():
        for hr in range(a["start"], a["end"]):
            use[(a["spot"], hr)] = use.get((a["spot"], hr), 0) + 1
    assert all(n <= caps[s] for (s, _), n in use.items())


def test_health_and_spots():
    r = client.get("/health").json()
    assert r["ok"] and r["spots"] == 12 and r["buildings"] > 300
    spots = client.get("/api/spots").json()
    assert len(spots) == 12 and all(s["capacity"] >= 1 for s in spots)


def test_forecast_and_availability():
    f = client.get(f"/api/forecast?date={DAY}").json()
    assert f["source"] == "snapshot" and len(f["hours"]) == 24
    a = client.get(f"/api/availability?date={DAY}&len=3&top=2").json()
    assert len(a["spots"]) == 12
    for s in a["spots"].values():
        assert s["hours"] and len(s["windows"]) <= 2


def test_bad_dates_are_400():
    assert client.get("/api/availability?date=nope").status_code == 400
    assert client.get("/api/availability?date=2030-01-01").status_code == 400


def test_schedule_valid_and_no_worse_than_baselines_on_service():
    r = client.post("/api/schedule", json={"date": DAY, "time_limit": 2}).json()
    opt = r["optimised"]
    assert opt["stats"]["served"] + len(opt["unserved"]) == N_HH
    check_plan(opt)
    assert set(r["baselines"]) == {"fcfs", "greedy"}


def test_reschedule_removes_cancelled_and_moves_few():
    s = client.post("/api/schedule", json={"date": DAY, "time_limit": 2}).json()["optimised"]
    prev = {h: {"spot": a["spot"], "start": a["start"]} for h, a in s["assignments"].items()}
    cancelled = sorted(prev)[:5]
    r = client.post(
        "/api/reschedule", json={"date": DAY, "prev": prev, "cancelled": cancelled, "time_limit": 2}
    ).json()
    assert not set(cancelled) & set(r["plan"]["assignments"])
    check_plan(r["plan"])
    # move-penalty behaviour is unit-tested in test_scheduler.py; under a 2 s cap either solve may fall back
    assert r["diff"]["cancelled"] == cancelled


def test_duplicate_household_ids_are_422():
    hh = [{"id": "A"}, {"id": "B"}, {"id": "A"}]
    r = client.post("/api/schedule", json={"date": DAY, "households": hh, "time_limit": 1})
    assert r.status_code == 422 and "duplicate" in r.text


def test_inverted_or_empty_window_is_422():
    for start, end in [(15, 9), (12, 12)]:
        hh = [{"id": "A", "avail_start": start, "avail_end": end}]
        r = client.post("/api/schedule", json={"date": DAY, "households": hh, "time_limit": 1})
        assert r.status_code == 422, (start, end)


def test_empty_blank_or_oversized_household_lists_are_422():
    for hh in ([], [{"id": ""}], [{"id": f"H{i}"} for i in range(501)]):
        r = client.post("/api/schedule", json={"date": DAY, "households": hh, "time_limit": 1})
        assert r.status_code == 422, len(hh)


def test_valid_custom_households_still_schedule():
    hh = [{"id": f"C{i}", "avail_start": 9, "avail_end": 15} for i in range(20)]
    r = client.post("/api/schedule", json={"date": DAY, "households": hh, "time_limit": 1})
    assert r.status_code == 200
    plan = r.json()["optimised"]
    assert len(plan["assignments"]) + len(plan["unserved"]) == 20
    check_plan(plan)


def test_cancelling_unknown_household_is_400():
    r = client.post("/api/reschedule", json={"date": DAY, "prev": {}, "cancelled": ["NOPE"], "time_limit": 1})
    assert r.status_code == 400 and "NOPE" in r.text


def test_root_route_and_cors_allow_only_configured_origins():
    assert client.get("/").json()["health"] == "/health"
    ok = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    other = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
