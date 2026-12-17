import { readFileSync, writeFileSync } from "node:fs";

const SRC = "data/buildings.geojson";
const PUBLIC = "frontend/public/data/buildings.geojson";
const JITTER = process.env.JITTER !== "0"; // JITTER=0 disables the +/-1 storey variation

// [max footprint area in m^2, estimated height in m] (rough Chennai residential heuristic)
const BINS = [
  [30, 4],
  [80, 6],
  [150, 9],
  [300, 12],
  [600, 15],
  [Infinity, 18],
];

function areaM2(ring) {
  const [ox, oy] = ring[0];
  const kx = 111320 * Math.cos((oy * Math.PI) / 180);
  const ky = 110540;
  let s = 0;
  for (let i = 0; i < ring.length - 1; i++) {
    const x1 = (ring[i][0] - ox) * kx, y1 = (ring[i][1] - oy) * ky;
    const x2 = (ring[i + 1][0] - ox) * kx, y2 = (ring[i + 1][1] - oy) * ky;
    s += x1 * y2 - x2 * y1;
  }
  return Math.abs(s) / 2;
}

function jitter(id) {
  const h = Math.imul(Number(id) | 0, 2654435761) >>> 0;
  return [-3, 0, 0, 3][h % 4]; // deterministic: same id -> same offset
}

const fc = JSON.parse(readFileSync(SRC, "utf8"));
let touched = 0;
const hist = new Map();

for (const f of fc.features) {
  const p = f.properties;
  // Only estimate buildings with no real height info. Never touch manual / osm-height / levels.
  if (p.source === "manual") continue;
  if (p.source !== "default" && p.source !== "estimated" && p.height >= 3) continue;
  const area = areaM2(f.geometry.coordinates[0]);
  const base = BINS.find(([max]) => area < max)[1];
  const height = Math.max(3, base + (JITTER ? jitter(p.id) : 0));
  p.height = height;
  p.source = "estimated";
  p.verified = false;
  p.area_m2 = Math.round(area);
  hist.set(height, (hist.get(height) ?? 0) + 1);
  touched++;
}

const out = JSON.stringify(fc);
writeFileSync(SRC, out);
writeFileSync(PUBLIC, out);

console.log(`estimated ${touched} of ${fc.features.length} buildings`);
console.log(
  [...hist.entries()].sort((a, b) => a[0] - b[0]).map(([h, n]) => `${h}m: ${n}`).join(" | ")
);
