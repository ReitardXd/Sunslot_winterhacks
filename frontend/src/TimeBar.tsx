type Props = {
  minutes: number;
  playing: boolean;
  onChange: (m: number) => void;
  onTogglePlay: () => void;
};

function phase(minutes: number): string {
  if (minutes < 405 || minutes > 1035) return "No direct sun";
  if (minutes < 660) return "Morning";
  if (minutes < 840) return "Midday";
  return "Afternoon";
}

export default function TimeBar({ minutes, playing, onChange, onTogglePlay }: Props) {
  const hh = String(Math.floor(minutes / 60)).padStart(2, "0");
  const mm = String(minutes % 60).padStart(2, "0");
  return (
    <div className="absolute bottom-6 left-1/2 z-20 w-[min(92vw,560px)] -translate-x-1/2 rounded-2xl border border-white/60 bg-white/80 p-4 shadow-xl backdrop-blur-xl">
      <div className="mb-3 flex items-center gap-3">
        <button
          onClick={onTogglePlay}
          aria-label={playing ? "Pause" : "Play the day"}
          className="flex h-11 w-11 items-center justify-center rounded-full bg-gradient-to-br from-amber-400 to-orange-500 text-white shadow-md transition hover:scale-105"
        >
          {playing ? (
            <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
              <rect x="6" y="5" width="4" height="14" rx="1" />
              <rect x="14" y="5" width="4" height="14" rx="1" />
            </svg>
          ) : (
            <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor">
              <path d="M7 4.5v15a1 1 0 0 0 1.5.86l12-7.5a1 1 0 0 0 0-1.72l-12-7.5A1 1 0 0 0 7 4.5z" />
            </svg>
          )}
        </button>
        <div className="flex-1">
          <div className="font-mono text-2xl font-semibold leading-none text-slate-900">
            {hh}:{mm}
          </div>
          <div className="mt-1 text-xs text-slate-500">{phase(minutes)} · building shadows follow the sun</div>
        </div>
      </div>
      <input
        type="range"
        className="sun-range w-full"
        min={6 * 60}
        max={18 * 60 + 30}
        step={15}
        value={minutes}
        onChange={(e) => onChange(Number(e.target.value))}
      />
      <div className="mt-1.5 flex justify-between text-[10px] text-slate-400">
        <span>6 AM</span>
        <span>9 AM</span>
        <span>12 PM</span>
        <span>3 PM</span>
        <span>6 PM</span>
      </div>
    </div>
  );
}
