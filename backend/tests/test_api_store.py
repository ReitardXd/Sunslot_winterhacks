import os

os.environ["SUNSLOT_OFFLINE"] = "1"
os.environ.pop("SUNSLOT_TABLE", None)

from fastapi.testclient import TestClient  # noqa: E402

from _dates import DAY, OTHER_DAY  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def test_reschedule_uses_stored_plan_when_prev_omitted():
    s = client.post("/api/schedule", json={"date": DAY, "time_limit": 2}).json()
    assert s["version"] is not None
    cancelled = sorted(s["optimised"]["assignments"])[:3]
    r = client.post("/api/reschedule", json={"date": DAY, "cancelled": cancelled, "time_limit": 2}).json()
    assert r["prev_version"] == s["version"] and r["version"] == s["version"] + 1
    assert not set(cancelled) & set(r["plan"]["assignments"])


def test_plans_endpoint_lists_versions():
    client.post("/api/schedule", json={"date": DAY, "time_limit": 2})
    p = client.get(f"/api/plans?date={DAY}").json()
    assert p["store"] == "memory" and len(p["versions"]) >= 1
    assert p["versions"][0]["version"] >= p["versions"][-1]["version"]


def test_reschedule_without_any_plan_is_400():
    assert client.post("/api/reschedule", json={"date": OTHER_DAY, "cancelled": []}).status_code == 400
