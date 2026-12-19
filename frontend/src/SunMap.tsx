import { useEffect, useRef } from "react";
import {
  LngLatBounds,
  Map as MapLibreMap,
  NavigationControl,
  Popup,
  setWorkerUrl,
  type GeoJSONSource,
  type ExpressionSpecification,
  type StyleSpecification,
} from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection, Point, Polygon } from "geojson";

setWorkerUrl(workerUrl);

export type SpotProps = { id: string; capacity: number; day_score: number; occ: number; selected: boolean };
export type SpotFC = FeatureCollection<Point, SpotProps>;
export type ColorMode = "height" | "source";

type Props = { minutes: number; spots: SpotFC; colorMode: ColorMode; onSelectSpot: (id: string) => void };
type ShadowData = { date: string; step_min: number; steps: Record<string, FeatureCollection> };

const EMPTY: FeatureCollection = { type: "FeatureCollection", features: [] };
const STYLE_URL = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json";

// Used when the basemap can't be fetched (blocked network, offline demo). Buildings, shadows and spots still work.
const OFFLINE_STYLE: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [{ id: "bg", type: "background", paint: { "background-color": "#e8eef4" } }],
};

const HEIGHT_EXPR: ExpressionSpecification = [
  "interpolate", ["linear"], ["get", "height"],
  3, "#f6eddc",
  9, "#e9d6b3",
  15, "#d6b88c",
  21, "#bb976b",
  30, "#8f6a47",
];
const SOURCE_EXPR: ExpressionSpecification = [
  "match", ["get", "source"],
  "manual", "#0d9488",
  "estimated", "#d6c3a3",
  "osm-height", "#94a3b8",
  "levels", "#a8b5c7",
  "#cbd5e1",
];

async function pickStyle(): Promise<StyleSpecification> {
  try {
    const res = await fetch(STYLE_URL, { signal: AbortSignal.timeout(4000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return (await res.json()) as StyleSpecification;
  } catch (e) {
    console.warn("basemap style unavailable, using plain background:", e);
    return OFFLINE_STYLE;
  }
}

function getBounds(fc: FeatureCollection<Polygon>): LngLatBounds {
  const b = new LngLatBounds();
  for (const f of fc.features) for (const c of f.geometry.coordinates[0]) b.extend(c as [number, number]);
  return b;
}

async function loadJson<T>(url: string): Promise<T | null> {
  try {
    const res = await fetch(url);
    const type = res.headers.get("content-type") ?? "";
    // Vite dev serves index.html (200) for missing files, so check content type too.
    if (!res.ok || type.includes("text/html")) {
      console.warn(`${url} missing`);
      return null;
    }
    return (await res.json()) as T;
  } catch (e) {
    console.warn(`failed to load ${url}`, e);
    return null;
  }
}

function applyShadows(map: MapLibreMap, data: ShadowData | null, minutes: number) {
  const src = map.getSource("shadows") as GeoJSONSource | undefined;
  if (!src) return;
  src.setData(data?.steps[String(minutes)] ?? EMPTY);
}

function applySpots(map: MapLibreMap, spots: SpotFC) {
  const src = map.getSource("spots") as GeoJSONSource | undefined;
  if (src) src.setData(spots);
}

function setBuildingColor(map: MapLibreMap, mode: ColorMode) {
  if (!map.getLayer("buildings-3d")) return;
  map.setPaintProperty("buildings-3d", "fill-extrusion-color", mode === "height" ? HEIGHT_EXPR : SOURCE_EXPR);
}

export default function SunMap({ minutes, spots, colorMode, onSelectSpot }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const shadowsRef = useRef<ShadowData | null>(null);
  const minutesRef = useRef(minutes);
  const spotsRef = useRef<SpotFC>(spots);
  const selectRef = useRef(onSelectSpot);
  const colorRef = useRef<ColorMode>(colorMode);

  useEffect(() => {
    if (!container.current) return;
    let cancelled = false;

    (async () => {
      const style = await pickStyle();
      if (cancelled || !container.current) return;

      const map = new MapLibreMap({
        container: container.current,
        style,
        center: [80.2440, 12.9730],
        zoom: 15,
        pitch: 60,
        bearing: -20,
        maxPitch: 80,
      });
      mapRef.current = map;
      map.addControl(new NavigationControl({ visualizePitch: true }), "top-right");

      map.on("load", async () => {
        const fc = await loadJson<FeatureCollection<Polygon>>("/data/buildings.geojson");
        if (cancelled) return; // unmounted (StrictMode)

        // Buildings are optional: without them the map still shows shadows and the rooftop spots (from the API).
        map.addSource("shadows", { type: "geojson", data: EMPTY });
        if (fc) {
          map.addSource("buildings", { type: "geojson", data: fc });
          map.addLayer({
            id: "buildings-3d",
            type: "fill-extrusion",
            source: "buildings",
            paint: {
              "fill-extrusion-height": ["get", "height"],
              "fill-extrusion-base": 0,
              "fill-extrusion-opacity": 0.95,
              "fill-extrusion-color": "#e9d6b3",
            },
          });
          setBuildingColor(map, colorRef.current);
        }

        // ground shadows sit under the extruded buildings
        map.addLayer(
          {
            id: "shadows-ground",
            type: "fill",
            source: "shadows",
            paint: { "fill-color": "#0f172a", "fill-opacity": 0.38 },
          },
          fc ? "buildings-3d" : undefined
        );

        // rooftop spots: size = capacity, colour = how full at the slider's hour (grey -> amber -> red)
        map.addSource("spots", { type: "geojson", data: spotsRef.current });
        map.addLayer({
          id: "spots-halo",
          type: "circle",
          source: "spots",
          paint: {
            "circle-radius": ["interpolate", ["linear"], ["get", "capacity"], 1, 15, 6, 24],
            "circle-color": ["interpolate", ["linear"], ["get", "occ"], 0, "#94a3b8", 0.5, "#fbbf24", 1, "#dc2626"],
            "circle-opacity": 0.28,
            "circle-blur": 0.6,
          },
        });
        map.addLayer({
          id: "spots-circle",
          type: "circle",
          source: "spots",
          paint: {
            "circle-radius": ["interpolate", ["linear"], ["get", "capacity"], 1, 8, 6, 15],
            "circle-color": ["interpolate", ["linear"], ["get", "occ"], 0, "#94a3b8", 0.5, "#fbbf24", 1, "#dc2626"],
            "circle-stroke-width": ["case", ["get", "selected"], 4, 2.5],
            "circle-stroke-color": ["case", ["get", "selected"], "#0f172a", "#ffffff"],
          },
        });
        map.on("click", "spots-circle", (e) => {
          const f = e.features?.[0];
          const id = f?.properties?.id;
          if (typeof id === "string") selectRef.current(id);
          if (f?.geometry.type === "Point") {
            map.easeTo({ center: f.geometry.coordinates as [number, number], duration: 600 });
          }
        });
        map.on("mouseenter", "spots-circle", () => (map.getCanvas().style.cursor = "pointer"));
        map.on("mouseleave", "spots-circle", () => (map.getCanvas().style.cursor = ""));

        if (fc) {
          // Click a building to see its id/height/source (copy the id into data/height-overrides.json).
          map.on("click", "buildings-3d", (e) => {
            if (map.queryRenderedFeatures(e.point, { layers: ["spots-circle"] }).length) return;
            const p = e.features?.[0]?.properties;
            if (!p) return;
            new Popup({ closeButton: false })
              .setLngLat(e.lngLat)
              .setText(`id ${p.id} | ${p.height} m | ${p.source}`)
              .addTo(map);
          });
        }

        if (fc?.features.length) map.fitBounds(getBounds(fc), { padding: 60, duration: 0 });

        const sh = await loadJson<ShadowData>("/data/shadows.json");
        if (cancelled) return;
        shadowsRef.current = sh;
        applyShadows(map, sh, minutesRef.current);
      });
    })();

    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  // Slider -> swap in the precomputed shadow set for that 15-min step.
  useEffect(() => {
    minutesRef.current = minutes;
    const map = mapRef.current;
    if (map) applyShadows(map, shadowsRef.current, minutes);
  }, [minutes]);

  // New spot data (occupancy, selection) -> update the layer.
  useEffect(() => {
    spotsRef.current = spots;
    const map = mapRef.current;
    if (map) applySpots(map, spots);
  }, [spots]);

  useEffect(() => {
    colorRef.current = colorMode;
    const map = mapRef.current;
    if (map) setBuildingColor(map, colorMode);
  }, [colorMode]);

  useEffect(() => {
    selectRef.current = onSelectSpot;
  }, [onSelectSpot]);

  return <div ref={container} className="h-full w-full" />;
}
