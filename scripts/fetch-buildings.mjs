import { writeFileSync, mkdirSync, existsSync } from "node:fs";

const bbox = process.argv[2];
if (!bbox || !/^-?\d+(\.\d+)?(,-?\d+(\.\d+)?){3}$/.test(bbox)) {
  console.error("usage: node scripts/fetch-buildings.mjs south,west,north,east");
  process.exit(1);
}

const USER_AGENT =
  "SunSlot-Hackathon/0.1 (WeMakeDevs x AWS WinterHacks 2026; https://github.com/ReitardXd; pranav.k.roy161@gmail.com)";

const DEFAULT_ENDPOINTS = [
  "https://overpass-api.de/api/interpreter",
  "https://overpass.kumi.systems/api/interpreter",
  "https://overpass.private.coffee/api/interpreter",
];

// OVERPASS_URL may be a single URL or a comma-separated list; tried first.
const envEndpoints = (process.env.OVERPASS_URL ?? "")
  .split(",")
  .map((s) => s.trim())
  .filter(Boolean);
const ENDPOINTS = [...new Set([...envEndpoints, ...DEFAULT_ENDPOINTS])];

const MAX_ROUNDS = 4; // full passes over all endpoints
const BASE_DELAY_MS = 2000;
const REQUEST_TIMEOUT_MS = 100_000;
const RETRYABLE_STATUS = new Set([406, 429, 502, 503, 504]);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const query = `[out:json][timeout:90];way["building"](${bbox});out geom;`;

async function tryEndpoint(url) {
  let res;
  try {
    res = await fetch(url, {
      method: "POST",
      headers: {
        "User-Agent": USER_AGENT,
        Accept: "*/*",
        "Content-Type": "application/x-www-form-urlencoded",
      },
      body: "data=" + encodeURIComponent(query),
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    });
  } catch (e) {
    return { retry: true, error: `network error: ${e.cause?.code ?? e.name ?? e.message}` };
  }

  if (!res.ok) {
    const text = (await res.text().catch(() => "")).slice(0, 200).replace(/\s+/g, " ");
    if (RETRYABLE_STATUS.has(res.status)) return { retry: true, error: `HTTP ${res.status} ${text}` };
    throw new Error(`${url} -> HTTP ${res.status}: ${text}`); // e.g. 400 = bad query, not retryable
  }

  let json;
  try {
    json = await res.json();
  } catch {
    return { retry: true, error: "non-JSON response (server likely overloaded)" };
  }
  // Overpass can answer 200 with a runtime-error remark and no data.
  if (json.remark && (!json.elements || json.elements.length === 0)) {
    return { retry: true, error: `remark: ${String(json.remark).slice(0, 160)}` };
  }
  return { json };
}

async function fetchOverpass() {
  for (let round = 0; round < MAX_ROUNDS; round++) {
    for (const url of ENDPOINTS) {
      const host = new URL(url).host;
      console.log(`[round ${round + 1}/${MAX_ROUNDS}] ${host} ...`);
      const r = await tryEndpoint(url);
      if (r.json) {
        console.log(`  ok (${r.json.elements?.length ?? 0} elements)`);
        return r.json;
      }
      console.warn(`  failed: ${r.error}`);
    }
    if (round < MAX_ROUNDS - 1) {
      const delay = BASE_DELAY_MS * 2 ** round + Math.random() * 1000;
      console.log(`all endpoints failed; backing off ${(delay / 1000).toFixed(1)}s`);
      await sleep(delay);
    }
  }
  throw new Error(
    "All Overpass endpoints failed. Retry later, or set OVERPASS_URL=<your mirror>/api/interpreter"
  );
}

const { elements } = await fetchOverpass();

const features = [];
for (const el of elements) {
  if (el.type !== "way" || !el.geometry || el.geometry.length < 4) continue;
  const ring = el.geometry.map((p) => [p.lon, p.lat]);
  const [fx, fy] = ring[0];
  const [lx, ly] = ring[ring.length - 1];
  if (fx !== lx || fy !== ly) ring.push(ring[0]);
  if (ring.length < 4) continue;

  const t = el.tags ?? {};
  let height, source;
  if (t.height && !isNaN(parseFloat(t.height))) {
    height = parseFloat(t.height);
    source = "osm-height";
  } else if (t["building:levels"] && !isNaN(parseFloat(t["building:levels"]))) {
    height = parseFloat(t["building:levels"]) * 3;
    source = "levels";
  } else {
    height = 9;
    source = "default";
  }

  features.push({
    type: "Feature",
    id: el.id,
    properties: { id: el.id, height, source, name: t.name ?? null, verified: false },
    geometry: { type: "Polygon", coordinates: [ring] },
  });
}

if (features.length === 0) {
  console.error("0 buildings returned for this bbox; refusing to overwrite existing data.");
  process.exit(2);
}

mkdirSync("frontend/public/data", { recursive: true });
mkdirSync("data", { recursive: true });

// Don't clobber a hand-corrected file by accident.
if (existsSync("data/buildings.geojson") && process.env.FORCE !== "1") {
  console.error("data/buildings.geojson exists (may contain hand-fixed heights). Re-run with FORCE=1 to overwrite.");
  process.exit(3);
}

const out = JSON.stringify({ type: "FeatureCollection", features });
writeFileSync("frontend/public/data/buildings.geojson", out);
writeFileSync("data/buildings.geojson", out);

const n = (s) => features.filter((f) => f.properties.source === s).length;
console.log(
  `${features.length} buildings | osm-height: ${n("osm-height")} | levels: ${n("levels")} | default: ${n("default")}`
);
