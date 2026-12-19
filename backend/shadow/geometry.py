"""Building footprints in a local metric frame, sunlit test for a spot, ground shadow polygons."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from shapely.affinity import translate
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree

from .sun import MIN_ALT

# Fixed local origin for the Chennai demo area; every module must use the same one.
ORIGIN_LAT, ORIGIN_LON = 12.9730, 80.2440
M_PER_DEG_LAT = 110540.0
M_PER_DEG_LON = 111320.0 * math.cos(math.radians(ORIGIN_LAT))


def to_xy(lon: float, lat: float) -> tuple[float, float]:
    return ((lon - ORIGIN_LON) * M_PER_DEG_LON, (lat - ORIGIN_LAT) * M_PER_DEG_LAT)


def to_lonlat(x: float, y: float) -> tuple[float, float]:
    return (ORIGIN_LON + x / M_PER_DEG_LON, ORIGIN_LAT + y / M_PER_DEG_LAT)


@dataclass(frozen=True)
class Building:
    id: int | str
    polygon: Polygon  # local metres (x east, y north)
    height: float  # metres


@dataclass(frozen=True)
class Spot:
    id: str
    lon: float
    lat: float
    height: float  # metres above ground (rooftop = building height)
    capacity: int = 1  # households per slot


class BuildingIndex:
    def __init__(self, buildings):
        self.buildings = list(buildings)
        self.tree = STRtree([b.polygon for b in self.buildings])
        self.max_height = max((b.height for b in self.buildings), default=0.0)


def load_buildings(path: str | Path) -> list[Building]:
    """Polygon and MultiPolygon features; holes (courtyards) are kept. A MultiPolygon becomes one
    Building per part with the same id, because the shadow code works on single polygons."""
    fc = json.loads(Path(path).read_text())
    out = []
    for f in fc["features"]:
        geom = f["geometry"]
        if geom["type"] == "Polygon":
            parts = [geom["coordinates"]]
        elif geom["type"] == "MultiPolygon":
            parts = geom["coordinates"]
        else:
            continue  # points and lines cast no building shadow
        for rings in parts:
            xy = [[to_xy(c[0], c[1]) for c in ring] for ring in rings]
            poly = Polygon(xy[0], xy[1:])
            if not poly.is_valid:
                poly = poly.buffer(0)
            # buffer(0) can split a self-touching outline into a MultiPolygon
            for p in getattr(poly, "geoms", [poly]):
                if not p.is_empty:
                    out.append(Building(id=f["properties"]["id"], polygon=p, height=float(f["properties"]["height"])))
    return out


def is_sunlit(index: BuildingIndex, x: float, y: float, z: float, alt_deg: float, az_deg: float) -> bool:
    """Cast a ground ray toward the sun. A building at horizontal distance d (first entry) blocks the
    spot if z + d*tan(alt) < building height. The building the spot sits on is ignored."""
    if alt_deg < MIN_ALT:
        return False
    t = math.tan(math.radians(alt_deg))
    reach = (index.max_height - z) / t
    if reach <= 0:
        return True  # nothing is tall enough to ever shade this spot
    az = math.radians(az_deg)
    ray = LineString([(x, y), (x + math.sin(az) * reach, y + math.cos(az) * reach)])
    origin = Point(x, y)
    for i in index.tree.query(ray):
        b = index.buildings[i]
        if b.height <= z:
            continue
        if b.polygon.contains(origin):
            continue  # host building
        hit = b.polygon.intersection(ray)
        if hit.is_empty:
            continue
        d = origin.distance(hit)  # nearest point of the intersection = where the ray enters
        if z + d * t < b.height:
            return False
    return True


def sunlit_series(index: BuildingIndex, spot: Spot, steps) -> list[bool]:
    """steps: list of (time, alt, az) from sun.day_steps. Returns one bool per step."""
    x, y = to_xy(spot.lon, spot.lat)
    return [is_sunlit(index, x, y, spot.height, alt, az) for _, alt, az in steps]


def shadow_polygon(poly, height: float, alt_deg: float, az_deg: float):
    """Ground shadow of a prism: the footprint swept along the shadow vector (length height/tan(alt),
    pointing away from the sun). Union of footprint, moved footprint, and one parallelogram per edge."""
    length = height / math.tan(math.radians(alt_deg))
    az = math.radians(az_deg)
    vx, vy = -math.sin(az) * length, -math.cos(az) * length
    parts = []
    for p in getattr(poly, "geoms", [poly]):
        parts.append(p)
        parts.append(translate(p, vx, vy))
        coords = list(p.exterior.coords)
        for (x1, y1), (x2, y2) in zip(coords[:-1], coords[1:]):
            q = Polygon([(x1, y1), (x2, y2), (x2 + vx, y2 + vy), (x1 + vx, y1 + vy)])
            if not q.is_valid:
                q = q.buffer(0)
            if not q.is_empty:
                parts.append(q)
    return unary_union(parts)


def _ring(r):
    return [list(to_lonlat(x, y)) for x, y in r.coords]


def _poly_coords(p):
    return [_ring(p.exterior)] + [_ring(i) for i in p.interiors]


def _geometry_to_geojson(geom):
    if geom.is_empty:
        return None
    if geom.geom_type == "Polygon":
        return {"type": "Polygon", "coordinates": _poly_coords(geom)}
    polys = [g for g in getattr(geom, "geoms", []) if g.geom_type == "Polygon"]
    return {"type": "MultiPolygon", "coordinates": [_poly_coords(p) for p in polys]}


def shadows_geojson(index: BuildingIndex, alt_deg: float, az_deg: float) -> dict:
    """One merged ground-shadow feature (lon/lat) for the whole neighbourhood at this sun position."""
    if alt_deg < MIN_ALT or not index.buildings:
        return {"type": "FeatureCollection", "features": []}
    merged = unary_union([shadow_polygon(b.polygon, b.height, alt_deg, az_deg) for b in index.buildings])
    geom = _geometry_to_geojson(merged)
    if geom is None:
        return {"type": "FeatureCollection", "features": []}
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"alt": round(alt_deg, 2), "az": round(az_deg, 2)}, "geometry": geom}
        ],
    }
