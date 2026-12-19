import { useEffect, useMemo, useState } from "react";
import SunMap, { type ColorMode, type SpotFC } from "./SunMap";
import Panel from "./Panel";
import TimeBar from "./TimeBar";
import {
  getAvailability,
  getDates,
  getForecast,
  getSpots,
  runReschedule,
  runSchedule,
  type Availability,
  type ForecastResp,
  type RescheduleResp,
  type ScheduleResp,
  type Spot,
} from "./api";

const MAX_DATES = 3; // date buttons shown; the server lists every date its forecast covers
const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** Uniform random sample of k items (partial Fisher-Yates). sort(() => Math.random() - 0.5) is biased. */
function sample<T>(items: T[], k: number): T[] {
  const a = [...items];
  const n = Math.min(k, a.length);
  for (let i = 0; i < n; i++) {
    const j = i + Math.floor(Math.random() * (a.length - i));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a.slice(0, n);
}

type Fetched<T> = { date: string; data: T };

export default function App() {
  const [minutes, setMinutes] = useState(12 * 60); // minutes since midnight IST
  const [playing, setPlaying] = useState(false);
  const [colorMode, setColorMode] = useState<ColorMode>("height");
  const [dates, setDates] = useState<string[]>([]);
  const [date, setDate] = useState(""); // set once the server says which dates it has
  const [spots, setSpots] = useState<Spot[]>([]);
  const [availRes, setAvailRes] = useState<Fetched<Availability> | null>(null);
  const [fcRes, setFcRes] = useState<Fetched<ForecastResp> | null>(null);
  const [schedRes, setSchedRes] = useState<Fetched<ScheduleResp> | null>(null);
  const [reschedRes, setReschedRes] = useState<Fetched<RescheduleResp> | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fcErrRes, setFcErrRes] = useState<Fetched<string> | null>(null);
  const [fcRetry, setFcRetry] = useState(0); // bump to refetch the forecast

  // Results belong to the date they were fetched for; switching date simply hides the old ones.
  const avail = availRes?.date === date ? availRes.data : null;
  const forecast = fcRes?.date === date ? fcRes.data : null;
  const sched = schedRes?.date === date ? schedRes.data : null;
  const resched = reschedRes?.date === date ? reschedRes.data : null;
  const fcError = fcErrRes?.date === date ? fcErrRes.data : null;
  const cancelled = resched?.cancelled ?? [];
  const plan = resched?.plan ?? sched?.optimised ?? null;
  const hour = Math.floor(minutes / 60);

  useEffect(() => {
    getSpots()
      .then(setSpots)
      .catch((e) => setError(msg(e)));
    getDates()
      .then((d) => {
        const ds = d.dates.map((x) => x.date).slice(0, MAX_DATES);
        setDates(ds);
        setDate(ds.includes(d.today) ? d.today : (ds[0] ?? ""));
      })
      .catch((e) => setError(msg(e)));
  }, []);

  useEffect(() => {
    if (!date) return;
    let live = true;
    getAvailability(date)
      .then((a) => {
        if (live) {
          setAvailRes({ date, data: a });
          setError(null);
        }
      })
      .catch((e) => {
        if (live) setError(msg(e));
      });
    return () => {
      live = false;
    };
  }, [date]);

  // Separate from availability so a forecast failure shows in the Sky card (with Retry) instead of "Loading" forever.
  useEffect(() => {
    if (!date) return;
    let live = true;
    getForecast(date)
      .then((f) => {
        if (live) setFcRes({ date, data: f });
      })
      .catch((e) => {
        if (live) setFcErrRes({ date, data: msg(e) });
      });
    return () => {
      live = false;
    };
  }, [date, fcRetry]);

  // "Play the day": advance the slider every 140 ms and loop.
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => setMinutes((m) => (m >= 18 * 60 + 30 ? 6 * 60 : m + 15)), 140);
    return () => clearInterval(id);
  }, [playing]);

  const spotsFc = useMemo<SpotFC>(() => {
    const occ: Record<string, number> = {};
    if (plan) {
      for (const a of Object.values(plan.assignments)) {
        if (a.start <= hour && hour < a.end) occ[a.spot] = (occ[a.spot] ?? 0) + 1;
      }
    }
    return {
      type: "FeatureCollection",
      features: spots.map((s) => ({
        type: "Feature" as const,
        geometry: { type: "Point" as const, coordinates: [s.lon, s.lat] },
        properties: {
          id: s.id,
          capacity: s.capacity,
          day_score: avail?.spots[s.id]?.day_score ?? 0,
          occ: Math.min(1, (occ[s.id] ?? 0) / s.capacity),
          selected: s.id === selected,
        },
      })),
    };
  }, [spots, avail, plan, hour, selected]);

  const run = async () => {
    if (!date) return;
    setBusy("Solving with CP-SAT (up to ~15 s)...");
    setError(null);
    setReschedRes(null);
    try {
      const data = await runSchedule(date);
      setSchedRes({ date, data });
      if (!data.stored) setError(data.warning ?? "plan was not saved");
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    if (!plan) return;
    // cancel 8 random bookings from the 30 best slots (frees premium midday slots, so upgrades show up)
    const top = Object.entries(plan.assignments)
      .sort((a, b) => b[1].quality - a[1].quality)
      .slice(0, 30)
      .map(([h]) => h);
    const pick = sample(top, 8);
    const all = [...cancelled, ...pick];
    const prev = Object.fromEntries(
      Object.entries(plan.assignments).map(([h, a]) => [h, { spot: a.spot, start: a.start }]),
    );
    setBusy("Re-solving with a move penalty...");
    setError(null);
    try {
      const base = resched?.version ?? sched?.version ?? null;
      const data = await runReschedule(date, prev, all, base);
      setReschedRes({ date, data });
      if (!data.stored) setError(data.warning ?? "plan was not saved");
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(null);
    }
  };

  const reset = () => {
    setSchedRes(null);
    setReschedRes(null);
    setError(null);
  };

  return (
    <div className="relative h-full w-full overflow-hidden">
      <SunMap minutes={minutes} spots={spotsFc} colorMode={colorMode} onSelectSpot={setSelected} />
      <Panel
        dates={dates}
        date={date}
        onDate={setDate}
        avail={avail}
        forecast={forecast}
        forecastError={forecast ? null : fcError}
        onRetryForecast={() => {
          setFcErrRes(null);
          setFcRetry((n) => n + 1);
        }}
        spots={spots}
        selected={selected}
        hour={hour}
        plan={plan}
        sched={sched}
        resched={resched}
        busy={busy}
        error={error}
        onRun={run}
        onCancel={cancel}
        onReset={reset}
      />
      <TimeBar
        minutes={minutes}
        playing={playing}
        onChange={(m) => {
          setPlaying(false);
          setMinutes(m);
        }}
        onTogglePlay={() => setPlaying((v) => !v)}
      />
      <div className="absolute bottom-10 right-4 z-10 hidden w-56 rounded-xl border border-white/60 bg-white/80 p-3 text-[11px] text-slate-600 shadow-lg backdrop-blur-xl md:block">
        <div className="mb-1.5 font-semibold text-slate-700">Map key</div>
        <div className="mb-1 flex items-center gap-2">
          <span className="h-3 w-3 rounded-full bg-slate-400" /> rooftop, free
          <span className="ml-auto h-3 w-3 rounded-full bg-red-600" /> full
        </div>
        <div className="mb-2 flex items-center gap-2">
          <span className="h-3 w-5 rounded bg-slate-900/40" /> building shadow
        </div>
        <div className="flex overflow-hidden rounded-md border border-slate-200 text-center">
          <button
            onClick={() => setColorMode("height")}
            className={`flex-1 py-1 ${colorMode === "height" ? "bg-slate-900 text-white" : "hover:bg-slate-100"}`}
          >
            Height
          </button>
          <button
            onClick={() => setColorMode("source")}
            className={`flex-1 py-1 ${colorMode === "source" ? "bg-slate-900 text-white" : "hover:bg-slate-100"}`}
          >
            Data quality
          </button>
        </div>
        <div className="mt-1.5 text-[10px] leading-snug text-slate-400">
          Heights: a few hand-verified, the rest modelled from OSM and footprint size.
        </div>
      </div>
    </div>
  );
}
