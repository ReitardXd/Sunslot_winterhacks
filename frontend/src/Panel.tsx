import type { ReactNode } from "react";
import type {
  Availability,
  ForecastResp,
  PlanOut,
  RescheduleResp,
  ScheduleResp,
  SlotOut,
  Spot,
  Stats,
} from "./api";

type Props = {
  dates: string[];
  date: string;
  onDate: (d: string) => void;
  avail: Availability | null;
  forecast: ForecastResp | null;
  forecastError: string | null;
  onRetryForecast: () => void;
  spots: Spot[];
  selected: string | null;
  hour: number;
  plan: PlanOut | null;
  sched: ScheduleResp | null;
  resched: RescheduleResp | null;
  busy: string | null;
  error: string | null;
  onRun: () => void;
  onCancel: () => void;
  onReset: () => void;
};

const pad = (n: number) => String(n).padStart(2, "0");
const hhmm = (iso: string) => iso.slice(11, 16);
const f2 = (n: number) => n.toFixed(2);
const slot = (s: SlotOut) => `${s.spot} ${pad(s.start)}:00-${pad(s.end)}:00`;
const dayLabel = (d: string) =>
  new Date(`${d}T00:00:00`).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });

function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`rounded-2xl border border-white/60 bg-white/80 p-4 shadow-xl backdrop-blur-xl ${className}`}>
      {children}
    </div>
  );
}

function Title({ children }: { children: ReactNode }) {
  return <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">{children}</div>;
}

function Sky({ f, error, onRetry }: { f: ForecastResp | null; error: string | null; onRetry: () => void }) {
  if (!f) {
    return (
      <Card>
        <Title>Sky</Title>
        {error ? (
          <div className="flex items-center gap-2 text-xs text-red-700">
            <span>Forecast unavailable: {error}</span>
            <button onClick={onRetry} className="ml-auto rounded-full bg-slate-100 px-2 py-0.5 text-slate-700 hover:bg-slate-200">
              Retry
            </button>
          </div>
        ) : (
          <div className="text-xs text-slate-400">Loading forecast...</div>
        )}
      </Card>
    );
  }
  const hrs = f.hours.filter((h) => {
    const e = Number(h.label.slice(11, 13));
    return e >= 7 && e <= 18;
  });
  if (hrs.length === 0) return null;
  const max = Math.max(400, ...hrs.map((h) => h.direct + h.diffuse));
  const peak = hrs.reduce((a, b) => (b.direct > a.direct ? b : a), hrs[0]);
  const cloud = Math.round(hrs.reduce((s, h) => s + h.cloud, 0) / hrs.length);
  const rain = hrs.reduce((s, h) => s + h.precip_mm, 0);
  return (
    <Card>
      <Title>Sky · Open-Meteo hourly</Title>
      <div className="flex h-16 items-end gap-0.5">
        {hrs.map((h) => (
          <div
            key={h.label}
            className="flex h-full flex-1 flex-col justify-end"
            title={`${pad(Number(h.label.slice(11, 13)) - 1)}:00 · cloud ${Math.round(h.cloud)}% · beam ${Math.round(h.direct)} + sky ${Math.round(h.diffuse)} W/m2 · rain ${h.precip_mm} mm`}
          >
            {h.precip_mm >= 0.2 && <div className="mb-0.5 h-1 rounded bg-sky-500" />}
            <div className="rounded-t-sm bg-amber-400" style={{ height: `${(h.direct / max) * 100}%` }} />
            <div className="bg-slate-300" style={{ height: `${(h.diffuse / max) * 100}%` }} />
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-0.5 text-[9px] text-slate-400">
        {hrs.map((h) => (
          <div key={h.label} className="flex-1 text-center">
            {Number(h.label.slice(11, 13)) - 1}
          </div>
        ))}
      </div>
      <div className="mt-2 flex items-center gap-3 text-[11px] text-slate-500">
        <span className="flex items-center gap-1">
          <span className="h-2 w-2 rounded-sm bg-amber-400" /> direct beam
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2 w-2 rounded-sm bg-slate-300" /> sky light
        </span>
        <span className="flex items-center gap-1">
          <span className="h-1 w-2 rounded bg-sky-500" /> rain
        </span>
      </div>
      <div className="mt-2 text-xs text-slate-600">
        Peak sun {pad(Number(peak.label.slice(11, 13)) - 1)}:00 · avg cloud {cloud}% ·{" "}
        {rain >= 0.2 ? `${rain.toFixed(1)} mm rain` : "no rain"}
      </div>
    </Card>
  );
}

function Bar({ label, s, total, strong }: { label: string; s: Stats; total: number; strong?: boolean }) {
  return (
    <div className="mb-3">
      <div className="mb-1 flex justify-between text-xs">
        <span className={strong ? "font-semibold text-slate-900" : "text-slate-600"}>{label}</span>
        <span className="text-slate-500">
          {s.served}/{total} served · worst {f2(s.worst)}
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-200">
        <div
          className={`h-full rounded-full ${strong ? "bg-amber-500" : "bg-slate-400"}`}
          style={{ width: `${(s.served / total) * 100}%` }}
        />
      </div>
      <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-slate-100">
        <div
          className={`h-full rounded-full ${strong ? "bg-orange-400" : "bg-slate-300"}`}
          style={{ width: `${Math.min(100, (s.worst / 2) * 100)}%` }}
        />
      </div>
    </div>
  );
}

export default function Panel(p: Props) {
  const spot = p.selected ? p.spots.find((s) => s.id === p.selected) : undefined;
  const sa = p.selected && p.avail ? p.avail.spots[p.selected] : undefined;
  const here =
    p.plan && p.selected
      ? Object.values(p.plan.assignments).filter(
          (a) => a.spot === p.selected && a.start <= p.hour && p.hour < a.end,
        ).length
      : null;
  const moved = p.resched ? Object.entries(p.resched.diff.moved) : [];
  const g = p.sched?.baselines.greedy.stats;
  const o = p.sched?.optimised.stats;

  return (
    <div className="absolute left-4 top-4 z-10 flex max-h-[calc(100%-2rem)] w-[380px] max-w-[calc(100vw-2rem)] flex-col gap-3 overflow-y-auto pb-1">
      <Card>
        <div className="flex items-center gap-3">
          <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="#f59e0b" strokeWidth="2" strokeLinecap="round">
            <circle cx="12" cy="12" r="4.5" fill="#fbbf24" />
            <path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" />
          </svg>
          <div>
            <div className="text-lg font-bold leading-tight text-slate-900">SunSlot</div>
            <div className="text-xs text-slate-500">Where will your clothes actually dry?</div>
          </div>
        </div>
        <div className="mt-3 flex items-center gap-2">
          {p.dates.map((d) => (
            <button
              key={d}
              onClick={() => p.onDate(d)}
              className={`rounded-full px-3 py-1 text-xs font-medium transition ${
                d === p.date ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              {dayLabel(d)}
            </button>
          ))}
          <span className="ml-auto rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700">
            {p.avail ? (p.avail.source === "open-meteo-live" ? "live forecast" : "saved forecast") : "loading"}
          </span>
        </div>
      </Card>

      {p.error && <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">{p.error}</div>}

      <Sky f={p.forecast} error={p.forecastError} onRetry={p.onRetryForecast} />

      <Card>
        <Title>Rooftop</Title>
        {spot && sa ? (
          <>
            <div className="mb-0.5 flex items-baseline justify-between">
              <span className="text-base font-semibold text-slate-900">{spot.id}</span>
              <span className="text-xs text-slate-500">
                {spot.height} m · fits {spot.capacity} households
              </span>
            </div>
            <div className="mb-2 text-xs text-slate-500">
              {f2(sa.direct_sun_h)} h of direct sun · day score {f2(sa.day_score)}
              {here !== null && ` · ${here}/${spot.capacity} booked at ${pad(p.hour)}:00`}
            </div>
            <div className="flex h-14 items-end gap-0.5">
              {sa.hours.map((h) => (
                <div
                  key={h.label}
                  className="flex h-full flex-1 flex-col justify-end"
                  title={`${pad(Number(h.label.slice(11, 13)) - 1)}:00 · score ${f2(h.score)}${h.rain ? " (rain)" : ""}`}
                >
                  <div
                    className={`rounded-t-sm ${h.rain ? "bg-red-400" : "bg-amber-400"}`}
                    style={{ height: `${Math.max(4, h.score * 100)}%` }}
                  />
                </div>
              ))}
            </div>
            <div className="mb-3 mt-1 flex gap-0.5 text-[9px] text-slate-400">
              {sa.hours.map((h) => (
                <div key={h.label} className="flex-1 text-center">
                  {Number(h.label.slice(11, 13)) - 1}
                </div>
              ))}
            </div>
            <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">Best 3-hour windows</div>
            {sa.windows.length === 0 && <div className="text-xs text-slate-500">none (rain or no sun)</div>}
            {sa.windows.map((w, i) => (
              <div key={w.start} className="mb-1 flex items-center gap-2 text-xs">
                <span className="w-24 font-medium text-slate-800">
                  {hhmm(w.start)}-{hhmm(w.end)}
                </span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-slate-200">
                  <div
                    className={`h-full rounded-full ${i === 0 ? "bg-amber-500" : "bg-amber-300"}`}
                    style={{ width: `${w.avg_score * 100}%` }}
                  />
                </div>
                <span className="w-8 text-right text-slate-500">{f2(w.avg_score)}</span>
              </div>
            ))}
          </>
        ) : (
          <div className="text-xs text-slate-500">Click a rooftop dot on the map to see when its sun is best.</div>
        )}
      </Card>

      <Card>
        <Title>Scheduler</Title>
        <div className="flex gap-2">
          <button
            className="flex-1 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 px-3 py-2.5 text-sm font-semibold text-white shadow transition hover:brightness-105 disabled:opacity-50"
            disabled={!!p.busy || !p.avail}
            onClick={p.onRun}
          >
            Run scheduler
          </button>
          <button
            className="flex-1 rounded-xl bg-slate-800 px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-700 disabled:opacity-40"
            disabled={!!p.busy || !p.plan}
            onClick={p.onCancel}
          >
            Cancel 8 bookings
          </button>
          <button
            className="rounded-xl border border-slate-300 px-3 py-2.5 text-sm text-slate-600 transition hover:bg-slate-50 disabled:opacity-40"
            disabled={!!p.busy}
            onClick={p.onReset}
          >
            Reset
          </button>
        </div>
        {p.busy && (
          <div className="mt-3">
            <div className="h-1.5 animate-pulse rounded-full bg-gradient-to-r from-amber-300 via-orange-400 to-amber-300" />
            <div className="mt-1 text-xs text-slate-500">{p.busy}</div>
          </div>
        )}

        {p.sched && g && o && (
          <div className="mt-4">
            <div className="mb-2 text-xs text-slate-500">
              {p.sched.households} households · {p.sched.slots} usable 2-hour slots · plan v{p.sched.version ?? "-"} ·{" "}
              {p.sched.optimised.status.toLowerCase()} in {p.sched.optimised.solve_s}s
            </div>
            <Bar label="First-come, first-served" s={p.sched.baselines.fcfs.stats} total={p.sched.households} />
            <Bar label="Greedy best slot" s={g} total={p.sched.households} />
            <Bar label="SunSlot (CP-SAT)" s={o} total={p.sched.households} strong />
            <div className="text-[11px] leading-snug text-slate-500">
              Top bar: households served. Bottom bar: the worst-off household's effective drying hours (max 2.00). Worst-off
              household: {f2(g.worst)} with greedy → {f2(o.worst)} with CP-SAT.
            </div>
          </div>
        )}
      </Card>

      {p.resched && (
        <Card>
          <Title>After {p.resched.cancelled.length} cancellations</Title>
          <div className={`mb-3 grid gap-2 ${p.resched.without_move_penalty.moved === null ? "grid-cols-1" : "grid-cols-2"}`}>
            <div className="rounded-xl bg-emerald-50 p-3 text-center">
              <div className="text-2xl font-bold text-emerald-700">{moved.length}</div>
              <div className="text-[11px] text-emerald-700">households moved (with move penalty)</div>
            </div>
            {p.resched.without_move_penalty.moved !== null && (
              <div className="rounded-xl bg-slate-100 p-3 text-center">
                <div className="text-2xl font-bold text-slate-600">{p.resched.without_move_penalty.moved}</div>
                <div className="text-[11px] text-slate-500">would move without it</div>
              </div>
            )}
          </div>
          <div className="mb-1 text-xs text-slate-500">
            {p.resched.diff.kept.length} bookings kept · {p.resched.plan.stats.served} served · plan v{p.resched.version ?? "-"}
          </div>
          <ul className="max-h-32 overflow-y-auto text-xs text-slate-600">
            {moved.map(([h, m]) => {
              const d = m.to.quality - m.from.quality;
              return (
                <li key={h} className="flex justify-between py-0.5">
                  <span>
                    <b className="text-slate-800">{h}</b> {slot(m.from)} → {slot(m.to)}
                  </span>
                  <span className={d >= 0 ? "text-emerald-600" : "text-red-500"}>
                    {d >= 0 ? "+" : ""}
                    {f2(d)}
                  </span>
                </li>
              );
            })}
            {moved.length === 0 && <li>nobody had to move</li>}
          </ul>
        </Card>
      )}
    </div>
  );
}
