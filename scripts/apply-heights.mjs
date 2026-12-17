import { readFileSync, writeFileSync, mkdirSync } from "node:fs";

const SRC = "data/buildings.geojson";
const OVERRIDES = "data/height-overrides.json";
const PUBLIC = "frontend/public/data/buildings.geojson";

const fc = JSON.parse(readFileSync(SRC, "utf8"));
const overrides = JSON.parse(readFileSync(OVERRIDES, "utf8"));

const byId = new Map(fc.features.map((f) => [String(f.properties.id), f]));
let applied = 0;
const unknown = [];

for (const [id, h] of Object.entries(overrides)) {
  if (id.startsWith("_")) continue; // allow "_comment" keys
  const height = Number(h);
  const f = byId.get(String(id));
  if (!f) {
    unknown.push(id);
    continue;
  }
  if (!Number.isFinite(height) || height <= 0) {
    console.error(`bad height for ${id}: ${h}`);
    process.exit(1);
  }
  f.properties.height = height;
  f.properties.source = "manual";
  f.properties.verified = true;
  applied++;
}

const out = JSON.stringify(fc);
mkdirSync("frontend/public/data", { recursive: true });
writeFileSync(SRC, out);
writeFileSync(PUBLIC, out);

const count = (s) => fc.features.filter((f) => f.properties.source === s).length;
console.log(
  `applied ${applied} overrides | total ${fc.features.length} | manual: ${count("manual")} | osm-height: ${count("osm-height")} | levels: ${count("levels")} | default: ${count("default")}`
);
if (unknown.length) console.warn(`unknown building ids (ignored): ${unknown.join(", ")}`);
