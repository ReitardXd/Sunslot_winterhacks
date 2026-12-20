"""SunSlot API: FastAPI on Lambda via Mangum. Plan versions are stored in DynamoDB (or memory locally)."""
from __future__ import annotations

import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from mangum import Mangum
from pydantic import BaseModel, Field, field_validator, model_validator

from common.forecast import fetch_raw, parse_response
from scheduler.model import DUR, Household, Weights, baseline, diff, load_households, slot_table, solve, stats
from shadow.availability import best_windows, day_report, load_spots, to_jsonable
from shadow.geometry import ORIGIN_LAT, ORIGIN_LON, BuildingIndex, load_buildings
from shadow.sun import IST

from .store import make_store

DATA = Path(os.environ.get("SUNSLOT_DATA") or Path(__file__).resolve().parents[2] / "data")
INDEX = BuildingIndex(load_buildings(DATA / "buildings.geojson"))
SPOTS = load_spots(DATA / "spots.json")
HOUSEHOLDS = load_households(DATA / "households.json")
STORE = make_store()
FORECAST_TTL_S = 1800

app = FastAPI(title="SunSlot API", version="0.2")
# Comma-separated origins allowed to call the API from a browser. Defaults to the local Vite dev and
# preview servers; set SUNSLOT_CORS_ORIGINS to the hosted frontend's address when deploying.
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "SUNSLOT_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173"
    ).split(",")
    if o.strip()
]
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["content-type"])

FORECAST_RETRY_S = 120  # after a failed live fetch, try again soon instead of serving the snapshot for 30 min
LIVE, SNAPSHOT = "open-meteo-live", "snapshot"

_fc: dict = {}
_rep: dict = {}


@lru_cache(maxsize=1)
def snapshot_forecast():
    return parse_response(json.loads((DATA / "forecast-snapshot.json").read_text()))


def get_forecast():
    """Hourly forecast and the set of dates that came from live data.

    Live Open-Meteo is used for every hour it covers; the saved snapshot fills any other hour,
    so a date the live window misses (or a failed fetch) still works. Cached 30 min after a
    good fetch, but only FORECAST_RETRY_S after a failed one."""
    now = time.time()
    if _fc.get("data") is not None and now < _fc["until"]:
        return _fc["data"], _fc["live"]
    live, failed = {}, False
    if os.environ.get("SUNSLOT_OFFLINE") != "1":
        try:
            live = parse_response(fetch_raw(ORIGIN_LAT, ORIGIN_LON, days=5, timeout=8.0))
        except Exception as e:
            print(f"live forecast unavailable, using snapshot: {e!r}")
            failed = True
    live_dates = {h.label.date() for h in live.values()}
    _fc.update(
        until=now + (FORECAST_RETRY_S if failed else FORECAST_TTL_S),
        data={**snapshot_forecast(), **live},
        live=live_dates,
    )
    _rep.clear()
    return _fc["data"], live_dates


def source_for(day: date, live_dates) -> str:
    return LIVE if day in live_dates else SNAPSHOT


def daylight_dates(fc) -> list[date]:
    """Dates with forecast hours across the drying day (not just a stray midnight label)."""
    return sorted({h.label.date() for h in fc.values() if 6 <= h.label.hour <= 18})


def parse_day(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(400, "date must be YYYY-MM-DD")


def get_report(day: date):
    fc, live = get_forecast()
    covered = daylight_dates(fc)
    if day not in covered:
        raise HTTPException(400, f"{day} not covered by forecast ({covered[0]} to {covered[-1]}); see /api/dates")
    key = day.isoformat()
    if key not in _rep:
        _rep[key] = day_report(INDEX, SPOTS, fc, day, ORIGIN_LAT, ORIGIN_LON)
    return _rep[key], source_for(day, live)


def get_table(day: date):
    report, src = get_report(day)
    return slot_table(report, DUR), src


def slot_json(k, table) -> dict:
    return {"spot": k[0], "start": k[1], "end": k[1] + DUR, "quality": round(table.get(tuple(k), 0.0), 3)}


def plan_json(plan, table) -> dict:
    return {
        "status": plan.status,
        "solve_s": round(plan.solve_s, 2),
        "assignments": {h: slot_json(k, table) for h, k in sorted(plan.assign.items())},
        "unserved": plan.unserved,
        "stats": stats(plan, table),
    }


def save_plan(day: date, assign: dict, note: str, households, parent: int | None = None) -> dict:
    """Persist a plan version. Never fails the request, but says so in the response when saving failed."""
    try:
        v = STORE.save(
            day.isoformat(),
            {h: {"spot": k[0], "start": k[1]} for h, k in assign.items()},
            note,
            households=[asdict(h) for h in households],
            parent=parent,
        )
        return {"version": v, "stored": True}
    except Exception as e:
        print(f"plan store error: {e!r}")
        return {"version": None, "stored": False, "warning": "plan was not saved; it cannot be rescheduled from the server"}


def store_problem() -> str | None:
    """A deployment configured for DynamoDB that is running on the in-memory store is broken:
    plans differ per Lambda container and vanish when one is recycled."""
    if os.environ.get("SUNSLOT_TABLE") and STORE.kind != "dynamodb":
        return f"SUNSLOT_TABLE is set but the plan store is '{STORE.kind}'"
    return None


MAX_HOUSEHOLDS = 500  # the demo has 200; much larger payloads can outrun the Lambda timeout


class HouseholdIn(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    avail_start: int = Field(8, ge=0, le=23)
    avail_end: int = Field(17, ge=1, le=24)
    past_avg: float | None = Field(None, ge=0, le=1)

    @model_validator(mode="after")
    def window_not_inverted(self):
        if self.avail_end <= self.avail_start:
            raise ValueError("avail_end must be later than avail_start")
        return self


class Assignment(BaseModel):
    spot: str
    start: int


class ScheduleReq(BaseModel):
    date: str
    households: list[HouseholdIn] | None = Field(None, min_length=1, max_length=MAX_HOUSEHOLDS)
    time_limit: float = Field(15.0, ge=0.5, le=20.0)

    @field_validator("households")
    @classmethod
    def ids_unique(cls, v):
        # The solver keys variables by household id: a duplicate id silently books two slots as one household.
        if v is not None:
            seen, dups = set(), set()
            for h in v:
                (dups if h.id in seen else seen).add(h.id)
            if dups:
                raise ValueError(f"duplicate household ids: {sorted(dups)}")
        return v


class RescheduleReq(ScheduleReq):
    prev: dict[str, Assignment] | None = None  # omitted -> latest stored plan for this date
    # Version the client's plan came from. If the stored plan has moved on since, 409 instead of
    # silently re-solving from a stale base (two tabs overwriting each other's work).
    base_version: int | None = Field(None, ge=1)
    cancelled: list[str] = Field([], max_length=MAX_HOUSEHOLDS)
    time_limit: float = Field(8.0, ge=0.5, le=10.0)


def households_of(req: ScheduleReq, stored: list[dict] | None = None):
    """Request households if given, else the ones a stored plan was solved for, else the demo set."""
    if req.households is not None:
        return [Household(h.id, h.avail_start, h.avail_end, h.past_avg) for h in req.households]
    if stored:
        return [Household(**h) for h in stored]
    return HOUSEHOLDS


def run_solve(*args, **kwargs):
    try:
        return solve(*args, **kwargs)
    except RuntimeError as e:
        raise HTTPException(500, str(e))


@app.get("/")
def root():
    return {"name": "SunSlot API", "health": "/health", "docs": "/docs"}


@app.get("/health")
def health():
    body = {"ok": True, "buildings": len(INDEX.buildings), "spots": len(SPOTS), "households": len(HOUSEHOLDS), "store": STORE.kind}
    problem = store_problem()
    if problem:
        return JSONResponse({**body, "ok": False, "error": problem}, status_code=503)
    return body


@app.get("/api/spots")
def spots():
    return [asdict(s) for s in SPOTS]


@app.get("/api/dates")
def dates():
    """Dates the app can plan for: covered ones from today (IST) on, or all covered ones if none are."""
    fc, live = get_forecast()
    covered = daylight_dates(fc)
    today = datetime.now(IST).date()
    upcoming = [d for d in covered if d >= today] or covered
    return {"today": today.isoformat(), "dates": [{"date": d.isoformat(), "source": source_for(d, live)} for d in upcoming]}


@app.get("/api/forecast")
def forecast(date_: str = Query(alias="date")):
    day = parse_day(date_)
    fc, live = get_forecast()
    hours = sorted((h for h in fc.values() if h.label.date() == day), key=lambda h: h.label)
    if not hours:
        raise HTTPException(400, f"{day} not covered by forecast; see /api/dates")
    return {"date": day.isoformat(), "source": source_for(day, live), "hours": to_jsonable(hours)}


@app.get("/api/availability")
def availability(
    date_: str = Query(alias="date"),
    len_h: int = Query(3, alias="len", ge=1, le=6),
    top: int = Query(3, ge=1, le=5),
):
    day = parse_day(date_)
    report, src = get_report(day)
    out = {
        sid: {
            "day_score": r["day_score"],
            "direct_sun_h": r["direct_sun_h"],
            "hours": to_jsonable(r["hours"]),
            "windows": to_jsonable(best_windows(r["hours"], len_h, top)),
        }
        for sid, r in report.items()
    }
    return {"date": day.isoformat(), "source": src, "spots": out}


@app.get("/api/plans")
def plans(date_: str = Query(alias="date"), limit: int = Query(10, ge=1, le=50)):
    day = parse_day(date_)
    return {"date": day.isoformat(), "store": STORE.kind, "versions": STORE.history(day.isoformat(), limit)}


@app.post("/api/schedule")
def schedule(req: ScheduleReq):
    day = parse_day(req.date)
    table, src = get_table(day)
    hh = households_of(req)
    fcfs = baseline(hh, SPOTS, table, DUR, "fcfs")
    greedy = baseline(hh, SPOTS, table, DUR, "greedy")
    opt = run_solve(hh, SPOTS, table, DUR, time_limit=req.time_limit)
    saved = save_plan(day, opt.assign, "initial schedule", hh)
    return {
        "date": day.isoformat(),
        "source": src,
        "slots": len(table),
        "households": len(hh),
        **saved,
        "baselines": {
            "fcfs": {"stats": stats(fcfs, table), "unserved": fcfs.unserved},
            "greedy": {"stats": stats(greedy, table), "unserved": greedy.unserved},
        },
        "optimised": plan_json(opt, table),
    }


@app.post("/api/reschedule")
def reschedule(req: RescheduleReq):
    day = parse_day(req.date)
    table, src = get_table(day)
    key = day.isoformat()
    latest = STORE.latest(key)
    if req.base_version is not None and (latest is None or latest[0] != req.base_version):
        now = latest[0] if latest else None
        raise HTTPException(409, f"plan changed: you sent base_version {req.base_version}, latest is {now}; reload it")
    if req.prev is not None:
        prev_version = req.base_version
        prev_all = {h: (a.spot, a.start) for h, a in req.prev.items()}
    else:
        if latest is None:
            raise HTTPException(400, "no previous plan for this date; POST /api/schedule first")
        prev_version, stored = latest
        prev_all = {h: (a["spot"], a["start"]) for h, a in stored.items()}
    base = STORE.get(key, prev_version) if prev_version is not None else None

    cancelled = set(req.cancelled)
    hh = households_of(req, base and base.get("households"))
    unknown = cancelled - {h.id for h in hh}
    if unknown:
        raise HTTPException(400, f"cancelled ids are not households: {sorted(unknown)}")
    remaining = [h for h in hh if h.id not in cancelled]
    prev = {h: k for h, k in prev_all.items() if h not in cancelled}
    # Both solves run side by side with the same time limit and the same warm start, so the request
    # takes ~time_limit (not the sum of two solves) and the with/without move penalty comparison is fair.
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_stable = pool.submit(run_solve, remaining, SPOTS, table, DUR, prev=prev, time_limit=req.time_limit)
        f_free = pool.submit(run_solve, remaining, SPOTS, table, DUR, prev=prev, time_limit=req.time_limit, w=Weights(move=0))
        stable, free = f_stable.result(), f_free.result()
    d = diff(prev, stable.assign, cancelled)
    d_free = diff(prev, free.assign, cancelled)
    # Store the full household set (not just the remaining ones): clients send cancellations cumulatively.
    saved = save_plan(day, stable.assign, f"re-solve after {len(cancelled)} cancellations", hh, parent=prev_version)
    return {
        "date": day.isoformat(),
        "source": src,
        "cancelled": sorted(cancelled),
        "prev_version": prev_version,
        **saved,
        "plan": plan_json(stable, table),
        "diff": {
            "kept": d["kept"],
            "moved": {h: {"from": slot_json(a, table), "to": slot_json(b, table)} for h, (a, b) in d["moved"].items()},
            "added": d["added"],
            "dropped": d["dropped"],
            "cancelled": d["cancelled"],
        },
        "without_move_penalty": (
            {"moved": None, "stats": None, "status": "FALLBACK"}
            if free.status == "FALLBACK"
            else {"moved": len(d_free["moved"]), "stats": stats(free, table), "status": free.status}
        ),
    }


handler = Mangum(app, lifespan="off")
