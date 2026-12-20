"""Plan versions: household set kept with each plan, lineage, stale-base detection, visible storage failures."""
import os

os.environ["SUNSLOT_OFFLINE"] = "1"
os.environ.pop("SUNSLOT_TABLE", None)

from fastapi.testclient import TestClient  # noqa: E402

import app.main as main  # noqa: E402
from app.store import MemoryStore  # noqa: E402
from _dates import DAY  # noqa: E402

client = TestClient(main.app)
CUSTOM = [{"id": f"C{i:02d}", "avail_start": 9, "avail_end": 16} for i in range(20)]


def schedule(**body):
    r = client.post("/api/schedule", json={"date": DAY, "time_limit": 1, **body})
    assert r.status_code == 200, r.text
    return r.json()


def reschedule(**body):
    return client.post("/api/reschedule", json={"date": DAY, "time_limit": 1, **body})


def test_reschedule_reuses_the_households_the_plan_was_built_for():
    s = schedule(households=CUSTOM)
    cancelled = sorted(s["optimised"]["assignments"])[:2]
    r = reschedule(cancelled=cancelled)  # no households, no prev: rebuild from the stored plan
    assert r.status_code == 200, r.text
    j = r.json()
    ids = {h["id"] for h in CUSTOM}
    assert set(j["plan"]["assignments"]) <= ids - set(cancelled)
    st = j["plan"]["stats"]
    assert j["diff"]["added"] == [] and st["served"] + st["unserved"] == len(CUSTOM) - 2


def test_cancelling_a_custom_household_with_client_prev_and_base_version():
    s = schedule(households=CUSTOM)
    prev = {h: {"spot": a["spot"], "start": a["start"]} for h, a in s["optimised"]["assignments"].items()}
    r = reschedule(prev=prev, base_version=s["version"], cancelled=["C00"])
    assert r.status_code == 200, r.text
    assert "C00" not in r.json()["plan"]["assignments"]


def test_new_version_records_its_parent():
    s = schedule()
    r = reschedule(cancelled=sorted(s["optimised"]["assignments"])[:1]).json()
    assert r["prev_version"] == s["version"]
    top = client.get(f"/api/plans?date={DAY}").json()["versions"][0]
    assert top["version"] == r["version"] and top["parent"] == s["version"]


def test_stale_base_version_is_409():
    s = schedule()
    prev = {h: {"spot": a["spot"], "start": a["start"]} for h, a in s["optimised"]["assignments"].items()}
    one = sorted(prev)[:1]
    assert reschedule(prev=prev, base_version=s["version"], cancelled=one).status_code == 200
    # a second tab still holding the old version must not silently re-solve from it
    stale = reschedule(prev=prev, base_version=s["version"], cancelled=one)
    assert stale.status_code == 409 and "latest" in stale.text


def test_save_failure_is_reported_not_hidden(monkeypatch):
    def broken(*a, **k):
        raise ConnectionError("dynamodb down")

    monkeypatch.setattr(main.STORE, "save", broken)
    s = schedule()
    assert s["stored"] is False and s["version"] is None and "not saved" in s["warning"]


def test_health_is_503_when_table_configured_but_store_is_memory(monkeypatch):
    assert client.get("/health").status_code == 200
    monkeypatch.setenv("SUNSLOT_TABLE", "sunslot-plans")
    r = client.get("/health")
    assert r.status_code == 503 and r.json()["ok"] is False


def test_both_reschedule_solves_get_the_same_limit_and_warm_start(monkeypatch):
    calls = []
    real = main.solve

    def spy(*a, **k):
        calls.append((k["time_limit"], dict(k.get("prev") or {})))
        return real(*a, **{**k, "time_limit": 0.5})  # record the requested limit, solve fast

    monkeypatch.setattr(main, "solve", spy)
    s = schedule()
    calls.clear()
    reschedule(cancelled=sorted(s["optimised"]["assignments"])[:3], time_limit=6)  # above 5 s, where the old code cut the 2nd solve short
    assert len(calls) == 2 and calls[0] == calls[1] and calls[0][0] == 6


def test_memory_store_keeps_households_and_parent():
    st = MemoryStore()
    v1 = st.save("d", {"h": {"spot": "A", "start": 9}}, "a", households=[{"id": "h"}])
    v2 = st.save("d", {}, "b", parent=v1)
    assert st.get("d", v1)["households"] == [{"id": "h"}]
    assert st.get("d", v2)["parent"] == v1 and st.get("d", 99) is None
