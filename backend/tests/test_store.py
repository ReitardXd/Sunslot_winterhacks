from app.store import MemoryStore


def test_versions_increment_and_latest():
    s = MemoryStore()
    assert s.latest("d") is None
    assert s.save("d", {"h": {"spot": "A", "start": 9}}, "a") == 1
    assert s.save("d", {"h": {"spot": "A", "start": 10}}, "b") == 2
    v, a = s.latest("d")
    assert v == 2 and a["h"]["start"] == 10
    assert [h["version"] for h in s.history("d")] == [2, 1]
    assert s.latest("other") is None
