"""Slot scheduler: CP-SAT assignment of households to (spot, start-hour) slots, plus baselines.

A slot is (spot_id, start_hour) lasting DUR hours. Capacity is households per spot per hour.
Slot quality comes from shadows + real forecast (shadow.availability); slots with rain are excluded.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from ortools.sat.python import cp_model

DUR = 2  # drying slot length in hours
SCALE = 1000  # CP-SAT needs integers


@dataclass(frozen=True)
class Household:
    id: str
    avail_start: int = 8  # earliest start hour
    avail_end: int = 17  # slot must finish by this hour
    past_avg: float | None = None  # mean quality (0..1) of slots received on earlier days


@dataclass(frozen=True)
class Weights:
    serve: int = 1500  # bonus per household that gets any slot (nobody starved)
    fair: int = 3  # penalty per unit of the worst household's regret (min-max fairness)
    move: int = 400  # bonus for keeping a household on its previous slot (= move penalty)
    priority: float = 0.5  # households with poor past slots get up to +50% weight


@dataclass
class Plan:
    assign: dict[str, tuple[str, int]]
    unserved: list[str]
    status: str = "BASELINE"
    solve_s: float = 0.0


def load_households(path: str | Path) -> list[Household]:
    return [
        Household(
            id=h["id"],
            avail_start=int(h.get("avail_start", 8)),
            avail_end=int(h.get("avail_end", 17)),
            past_avg=h.get("past_avg"),
        )
        for h in json.loads(Path(path).read_text())
    ]


def slot_table(report: dict, duration: int = DUR) -> dict[tuple[str, int], float]:
    """(spot_id, start_hour) -> quality in 'effective drying hours' (0..duration).
    A slot is dropped if any of its hours is missing from the forecast or rains."""
    table: dict[tuple[str, int], float] = {}
    for sid, r in report.items():
        by_start = {h.label.hour - 1: h for h in r["hours"]}  # label = END of hour
        for t in sorted(by_start):
            hrs = [by_start.get(t + k) for k in range(duration)]
            if any(x is None or x.rain for x in hrs):
                continue
            table[(sid, t)] = sum(x.score for x in hrs)
    return table


def _allowed(h: Household, table, duration: int):
    return [k for k in table if h.avail_start <= k[1] and k[1] + duration <= h.avail_end]


def solve(
    households,
    spots,
    table,
    duration: int = DUR,
    prev: dict | None = None,
    time_limit: float = 8.0,
    w: Weights = Weights(),
    workers: int = 4,
) -> Plan:
    cap = {s.id: s.capacity for s in spots}
    prev = {h: tuple(v) for h, v in (prev or {}).items()}

    m = cp_model.CpModel()
    x: dict[tuple[str, tuple[str, int]], cp_model.IntVar] = {}
    by_h: dict[str, list] = {}
    best: dict[str, int] = {}
    unserved: list[str] = []
    cover = defaultdict(list)
    terms = []

    for h in households:
        keys = _allowed(h, table, duration)
        if not keys:
            unserved.append(h.id)
            continue
        wt = 1.0 + (w.priority * (1.0 - h.past_avg) if h.past_avg is not None else 0.0)
        best[h.id] = max(round(table[k] * SCALE) for k in keys)
        by_h[h.id] = []
        for k in keys:
            v = m.new_bool_var(f"x_{h.id}_{k[0]}_{k[1]}")
            x[h.id, k] = v
            by_h[h.id].append((k, v))
            coef = round(table[k] * SCALE * wt) + w.serve + (w.move if prev.get(h.id) == k else 0)
            terms.append(coef * v)
            for hr in range(k[1], k[1] + duration):
                cover[k[0], hr].append(v)
        m.add_at_most_one([v for _, v in by_h[h.id]])

    for (sid, _hr), vs in cover.items():
        m.add(sum(vs) <= cap[sid])

    max_reg = m.new_int_var(0, max(best.values(), default=0), "max_regret")
    for hid, kv in by_h.items():
        got = sum(round(table[k] * SCALE) * v for k, v in kv)
        m.add(max_reg >= best[hid] - got)  # unassigned household: regret = its best possible
    m.maximize(sum(terms) - w.fair * max_reg)

    # Warm start: previous plan if re-solving, else the greedy plan. Keeps short time limits reliable.
    hint = prev if prev else baseline(households, spots, table, duration, "greedy").assign
    for (hid, k), v in x.items():
        m.add_hint(v, 1 if hint.get(hid) == k else 0)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = workers
    solver.parameters.random_seed = 1
    status = solver.solve(m)
    name = solver.status_name(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        # No solution within the time limit: return the warm-start plan instead of failing.
        # Re-check capacity while copying it, because a client-supplied prev plan may not respect it.
        fallback: dict[str, tuple[str, int]] = {}
        used: dict[tuple[str, int], int] = defaultdict(int)
        for hid, k in hint.items():
            k = tuple(k)
            if (hid, k) not in x:
                continue
            hours = [(k[0], hr) for hr in range(k[1], k[1] + duration)]
            if all(used[c] < cap[k[0]] for c in hours):
                fallback[hid] = k
                for c in hours:
                    used[c] += 1
        unserved += [hid for hid in by_h if hid not in fallback]
        return Plan(assign=fallback, unserved=sorted(unserved), status="FALLBACK", solve_s=solver.wall_time)

    assign = {}
    for (hid, k), v in x.items():
        if solver.value(v) == 1:
            assign[hid] = k
    unserved += [hid for hid in by_h if hid not in assign]
    return Plan(assign=assign, unserved=sorted(unserved), status=name, solve_s=solver.wall_time)


def baseline(households, spots, table, duration: int = DUR, mode: str = "fcfs") -> Plan:
    """fcfs: each household in arrival order takes the EARLIEST slot with room (ignores quality).
    greedy: each household in arrival order takes its BEST slot with room."""
    cap = {s.id: s.capacity for s in spots}
    used: dict[tuple[str, int], int] = defaultdict(int)
    assign: dict[str, tuple[str, int]] = {}
    unserved: list[str] = []
    for h in households:
        cands = _allowed(h, table, duration)
        if mode == "fcfs":
            cands.sort(key=lambda k: (k[1], k[0]))
        else:
            cands.sort(key=lambda k: (-table[k], k[1], k[0]))
        for sid, t in cands:
            if all(used[sid, t + i] < cap[sid] for i in range(duration)):
                assign[h.id] = (sid, t)
                for i in range(duration):
                    used[sid, t + i] += 1
                break
        else:
            unserved.append(h.id)
    return Plan(assign=assign, unserved=unserved, status=mode.upper())


def stats(plan: Plan, table) -> dict:
    s = sorted(table[v] for v in plan.assign.values())
    n = len(s)
    return {
        "served": n,
        "unserved": len(plan.unserved),
        "total": sum(s),
        "mean": sum(s) / n if n else 0.0,
        "p10": s[int(0.1 * n)] if n else 0.0,
        "worst": s[0] if n else 0.0,
    }


def diff(prev: dict, new: dict, cancelled=()) -> dict:
    prev = {h: tuple(v) for h, v in prev.items()}
    new = {h: tuple(v) for h, v in new.items()}
    cancelled = set(cancelled)
    return {
        "kept": sorted(h for h in new if prev.get(h) == new[h]),
        "moved": {h: (prev[h], new[h]) for h in sorted(new) if h in prev and prev[h] != new[h]},
        "added": sorted(h for h in new if h not in prev),
        "dropped": sorted(h for h in prev if h not in new and h not in cancelled),
        "cancelled": sorted(cancelled),
    }
