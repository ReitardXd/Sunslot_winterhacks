const BASE: string = String(import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export type Spot = { id: string; lon: number; lat: number; height: number; capacity: number };
export type HourScore = {
  label: string;
  sunlit_frac: number;
  direct: number;
  diffuse: number;
  effective_wm2: number;
  rain: boolean;
  score: number;
};
export type Win = { start: string; end: string; avg_score: number };
export type SpotAvail = { day_score: number; direct_sun_h: number; hours: HourScore[]; windows: Win[] };
export type Availability = { date: string; source: string; spots: Record<string, SpotAvail> };
export type Stats = { served: number; unserved: number; total: number; mean: number; p10: number; worst: number };
export type SlotOut = { spot: string; start: number; end: number; quality: number };
export type PlanOut = {
  status: string;
  solve_s: number;
  assignments: Record<string, SlotOut>;
  unserved: string[];
  stats: Stats;
};
export type BaselineOut = { stats: Stats; unserved: string[] };
/** Every plan-producing response says whether the plan was saved. */
export type Saved = { version: number | null; stored: boolean; warning?: string };
export type ScheduleResp = Saved & {
  date: string;
  source: string;
  slots: number;
  households: number;
  baselines: { fcfs: BaselineOut; greedy: BaselineOut };
  optimised: PlanOut;
};
export type RescheduleResp = Saved & {
  date: string;
  source: string;
  cancelled: string[];
  prev_version: number | null;
  plan: PlanOut;
  diff: {
    kept: string[];
    moved: Record<string, { from: SlotOut; to: SlotOut }>;
    added: string[];
    dropped: string[];
    cancelled: string[];
  };
  without_move_penalty: { moved: number | null; stats: Stats | null; status: string };
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const j = await res.json();
      if (j?.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* keep the status text */
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

function post<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
}

export type DatesResp = { today: string; dates: { date: string; source: string }[] };

export const getSpots = () => request<Spot[]>("/api/spots");
export const getDates = () => request<DatesResp>("/api/dates");
export const getAvailability = (date: string) => request<Availability>(`/api/availability?date=${date}&len=3&top=3`);
export const runSchedule = (date: string) => post<ScheduleResp>("/api/schedule", { date });
export const runReschedule = (
  date: string,
  prev: Record<string, { spot: string; start: number }>,
  cancelled: string[],
  baseVersion: number | null, // server answers 409 if its latest plan is newer
) => post<RescheduleResp>("/api/reschedule", { date, prev, cancelled, base_version: baseVersion });

export type ForecastHour = {
  label: string;
  temp_c: number;
  rh: number;
  precip_mm: number;
  precip_prob: number;
  cloud: number;
  wind_kmh: number;
  direct: number;
  diffuse: number;
};
export type ForecastResp = { date: string; source: string; hours: ForecastHour[] };
export const getForecast = (date: string) => request<ForecastResp>(`/api/forecast?date=${date}`);
