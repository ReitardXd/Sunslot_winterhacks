from datetime import datetime

from shadow.availability import HourScore
from shadow.geometry import Spot
from shadow.sun import IST
from scheduler.model import Household, Weights, baseline, diff, slot_table, solve


def spot(sid, cap=1):
    return Spot(sid, 0.0, 0.0, 0.0, cap)


def hs(start, rain=False, score=0.5):
    return HourScore(datetime(2026, 12, 18, start + 1, tzinfo=IST), 1.0, 0.0, 0.0, 0.0, rain, score)


def test_slot_table_excludes_rain_and_missing_hours():
    report = {"S": {"hours": [hs(9), hs(10, rain=True), hs(11), hs(12), hs(13)]}}
    table = slot_table(report, 2)
    assert set(table) == {("S", 11), ("S", 12)}
    assert abs(table[("S", 11)] - 1.0) < 1e-9


def test_capacity_respected():
    table = {("A", 10): 1.0, ("B", 10): 0.5, ("A", 11): 0.2}
    hh = [Household("h1"), Household("h2")]
    p = solve(hh, [spot("A"), spot("B")], table, 1, time_limit=5, workers=1)
    assert set(p.assign.values()) == {("A", 10), ("B", 10)}


def test_optimiser_beats_greedy_when_order_matters():
    table = {("A", 10): 1.0, ("A", 11): 0.9}
    hh = [Household("h1"), Household("h2", avail_start=10, avail_end=11)]  # h2 only fits 10:00
    g = baseline(hh, [spot("A")], table, 1, "greedy")
    assert g.unserved == ["h2"]
    p = solve(hh, [spot("A")], table, 1, time_limit=5, workers=1)
    assert p.assign == {"h1": ("A", 11), "h2": ("A", 10)}


def test_availability_window_respected():
    table = {("A", 10): 1.0, ("A", 11): 0.5}
    p = solve([Household("h", avail_start=11, avail_end=12)], [spot("A")], table, 1, time_limit=5, workers=1)
    assert p.assign == {"h": ("A", 11)}


def test_no_usable_slot_means_unserved():
    p = solve([Household("h")], [spot("A")], {}, 1, time_limit=5, workers=1)
    assert p.assign == {} and p.unserved == ["h"]


def test_move_penalty_keeps_booking_unless_disabled():
    table = {("A", 10): 0.8, ("A", 11): 0.85}
    prev = {"h": ("A", 10)}
    keep = solve([Household("h")], [spot("A")], table, 1, prev=prev, time_limit=5, workers=1)
    assert keep.assign == {"h": ("A", 10)}
    free = solve([Household("h")], [spot("A")], table, 1, prev=prev, time_limit=5, workers=1, w=Weights(move=0))
    assert free.assign == {"h": ("A", 11)}


def test_fcfs_takes_earliest_greedy_takes_best():
    table = {("A", 9): 0.1, ("A", 12): 1.0}
    hh = [Household("h")]
    assert baseline(hh, [spot("A")], table, 1, "fcfs").assign == {"h": ("A", 9)}
    assert baseline(hh, [spot("A")], table, 1, "greedy").assign == {"h": ("A", 12)}


def test_diff():
    prev = {"a": ("A", 10), "b": ("A", 11), "c": ("B", 10)}
    new = {"a": ("A", 10), "b": ("B", 11), "d": ("A", 12)}
    d = diff(prev, new, cancelled=["c"])
    assert d["kept"] == ["a"]
    assert d["moved"] == {"b": (("A", 11), ("B", 11))}
    assert d["added"] == ["d"] and d["dropped"] == [] and d["cancelled"] == ["c"]


def _force_no_solution(monkeypatch):
    """Make CP-SAT report UNKNOWN, as it does when it runs out of time."""
    from ortools.sat.python import cp_model
    import scheduler.model as model

    class TimedOut(cp_model.CpSolver):
        def Solve(self, *a, **k):
            super().Solve(*a, **k)  # run for real so WallTime() works, then report a timeout
            return cp_model.UNKNOWN

    monkeypatch.setattr(model.cp_model, "CpSolver", TimedOut)


def test_no_solution_returns_greedy_fallback_not_error(monkeypatch):
    _force_no_solution(monkeypatch)
    hh = [Household(f"h{i}") for i in range(5)]
    table = {(s, t): 1.0 for s in ("A", "B") for t in range(10, 12)}
    p = solve(hh, [spot("A"), spot("B")], table, 1, workers=1)
    assert p.status == "FALLBACK"
    assert len(p.assign) == 4 and len(p.unserved) == 1  # 2 spots x 2 hours, cap 1
    assert len(set(p.assign.values())) == 4


def test_fallback_drops_prev_bookings_that_break_capacity(monkeypatch):
    _force_no_solution(monkeypatch)
    table = {("A", 10): 1.0}
    prev = {"a": ("A", 10), "b": ("A", 10)}  # overbooked: capacity is 1
    p = solve([Household("a"), Household("b")], [spot("A")], table, 1, prev=prev, workers=1)
    assert p.status == "FALLBACK"
    assert p.assign == {"a": ("A", 10)} and p.unserved == ["b"]
