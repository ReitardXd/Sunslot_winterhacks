import { useEffect, useRef } from "react";
import { LngLatBounds, Map as MapLibreMap, NavigationControl, Popup, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection, Polygon } from "geojson";

setWorkerUrl(workerUrl);

type Props = { minutes: number };

function getBounds(fc: FeatureCollection<Polygon>): LngLatBounds {
  const b = new LngLatBounds();
  for (const f of fc.features) for (const c of f.geometry.coordinates[0]) b.extend(c as [number, number]);
  return b;
}

async function loadBuildings(): Promise<FeatureCollection<Polygon> | null> {
  try {
    const res = await fetch("/data/buildings.geojson");
    const type = res.headers.get("content-type") ?? "";
    // Vite dev serves index.html (200) for missing files, so check content type too.
    if (!res.ok || type.includes("text/html")) {
      console.warn("buildings.geojson missing: run scripts/fetch-buildings.mjs");
      return null;
    }
    return (await res.json()) as FeatureCollection<Polygon>;
  } catch (e) {
    console.warn("failed to load buildings.geojson", e);
    return null;
  }
}

export default function SunMap({ minutes }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);

  useEffect(() => {
    if (!container.current) return;
    let cancelled = false;

    const map = new MapLibreMap({
      container: container.current,
      style: "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json",
      center: [80.2440, 12.9730],
      zoom: 15,
      pitch: 60,
      bearing: -20,
      maxPitch: 80,
    });
    mapRef.current = map;
    map.addControl(new NavigationControl({ visualizePitch: true }), "top-right");

    map.on("load", async () => {
      const fc = await loadBuildings();
      if (cancelled || !fc) return; // unmounted (StrictMode) or no data

      map.addSource("buildings", { type: "geojson", data: fc });
      map.addLayer({
        id: "buildings-3d",
        type: "fill-extrusion",
        source: "buildings",
        paint: {
          "fill-extrusion-height": ["get", "height"],
          "fill-extrusion-base": 0,
          "fill-extrusion-opacity": 0.9,
          // colour by height source so patchy data is visible while hand-checking
          "fill-extrusion-color": [
            "match", ["get", "source"],
            "manual", "#0d9488",
            "estimated", "#d6c3a3",
            "osm-height", "#94a3b8",
            "levels", "#a8b5c7",
            "#cbd5e1",
          ],
        },
      });

      // Click a building to see its id/height/source (copy the id into data/height-overrides.json).
      map.on("click", "buildings-3d", (e) => {
        const p = e.features?.[0]?.properties;
        if (!p) return;
        console.log(`"${p.id}": ${p.height},`);
        new Popup({ closeButton: false })
          .setLngLat(e.lngLat)
          .setText(`id ${p.id} | ${p.height} m | ${p.source}`)
          .addTo(map);
      });
      map.on("mouseenter", "buildings-3d", () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", "buildings-3d", () => (map.getCanvas().style.cursor = ""));

      if (fc.features.length) map.fitBounds(getBounds(fc), { padding: 60, duration: 0 });
    });

    return () => {
      cancelled = true;
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Placeholder: swing MapLibre's light with the time slider (real shadows come from the backend).
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const apply = () => {
      const t = (minutes - 6 * 60) / (12 * 60);
      const azimuth = 90 + t * 180;
      const polar = 90 - Math.sin(Math.PI * Math.min(Math.max(t, 0), 1)) * 70;
      map.setLight({ anchor: "map", position: [1.5, azimuth, polar], intensity: 0.5 });
    };
    if (map.isStyleLoaded()) apply();
    else map.once("load", apply);
  }, [minutes]);

  return <div ref={container} className="h-full w-full" />;
}
