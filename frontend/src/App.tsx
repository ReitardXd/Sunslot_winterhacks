import { useState } from "react";
import SunMap from "./SunMap";

export default function App() {
  const [minutes, setMinutes] = useState(12 * 60); // minutes since midnight IST
  const hh = String(Math.floor(minutes / 60)).padStart(2, "0");
  const mm = String(minutes % 60).padStart(2, "0");

  return (
    <div className="relative h-full w-full">
      <SunMap minutes={minutes} />
      <div className="absolute bottom-6 left-1/2 z-10 w-[min(90vw,480px)] -translate-x-1/2 rounded-xl bg-white/90 p-4 shadow-lg backdrop-blur">
        <div className="mb-2 flex items-baseline justify-between">
          <span className="text-sm font-semibold text-slate-700">SunSlot</span>
          <span className="font-mono text-lg text-slate-900">{hh}:{mm}</span>
        </div>
        <input
          type="range"
          min={6 * 60}
          max={18 * 60 + 30}
          step={15}
          value={minutes}
          onChange={(e) => setMinutes(Number(e.target.value))}
          className="w-full accent-amber-500"
        />
      </div>
    </div>
  );
}
