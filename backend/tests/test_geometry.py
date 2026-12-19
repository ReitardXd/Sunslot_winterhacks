from pathlib import Path

import pytest
from shapely.geometry import box

from shadow.geometry import (
    ORIGIN_LAT,
    ORIGIN_LON,
    Building,
    BuildingIndex,
    is_sunlit,
    load_buildings,
    shadow_polygon,
    shadows_geojson,
    to_lonlat,
    to_xy,
)

SOUTH = 180.0  # sun due south: the ray from the spot runs toward -y


def idx(*buildings):
    return BuildingIndex([Building(id=i, polygon=p, height=h) for i, (p, h) in enumerate(buildings)])


def test_projection_roundtrip():
    assert to_xy(ORIGIN_LON, ORIGIN_LAT) == pytest.approx((0, 0), abs=1e-9)
    x, y = to_xy(80.2461, 12.9741)
    assert to_lonlat(x, y) == pytest.approx((80.2461, 12.9741), abs=1e-9)


def test_tall_building_to_the_south_shades_ground_spot():
    # entry distance 10 m, alt 45 deg -> ray is 10 m high there; building is 20 m
    i = idx((box(-5, -20, 5, -10), 20.0))
    assert not is_sunlit(i, 0, 0, 0.0, 45, SOUTH)


def test_short_building_does_not_shade():
    i = idx((box(-5, -20, 5, -10), 8.0))
    assert is_sunlit(i, 0, 0, 0.0, 45, SOUTH)


def test_spot_above_roofline_is_sunlit():
    i = idx((box(-5, -20, 5, -10), 20.0))
    assert is_sunlit(i, 0, 0, 15.0, 45, SOUTH)  # 15 + 10 = 25 >= 20


def test_building_on_sun_far_side_does_not_shade():
    i = idx((box(-5, 10, 5, 20), 30.0))  # north of the spot, sun is south
    assert is_sunlit(i, 0, 0, 0.0, 45, SOUTH)


def test_building_off_the_ray_does_not_shade():
    i = idx((box(20, -20, 30, -10), 30.0))
    assert is_sunlit(i, 0, 0, 0.0, 45, SOUTH)


def test_host_building_is_ignored_on_its_own_roof():
    i = idx((box(-5, -5, 5, 5), 9.0))
    assert is_sunlit(i, 0, 0, 9.0, 10, SOUTH)


def test_sun_too_low_is_never_sunlit():
    i = idx((box(-5, -20, 5, -10), 1.0))
    assert not is_sunlit(i, 0, 0, 0.0, 2.0, SOUTH)
    assert not is_sunlit(i, 0, 0, 0.0, -5.0, SOUTH)


def test_shadow_polygon_length_and_direction():
    b = box(0, 0, 10, 10)
    s = shadow_polygon(b, 10.0, 45, SOUTH)  # length 10, pushed north
    assert s.bounds == pytest.approx((0, 0, 10, 20), abs=1e-6)
    s = shadow_polygon(b, 10.0, 45, 90.0)  # sun east, shadow pushed west
    assert s.bounds == pytest.approx((-10, 0, 10, 10), abs=1e-6)


def test_shadows_geojson_shape_and_coords():
    fc = shadows_geojson(idx((box(0, 0, 10, 10), 10.0)), 45, SOUTH)
    assert fc["type"] == "FeatureCollection" and len(fc["features"]) == 1
    lon, lat = fc["features"][0]["geometry"]["coordinates"][0][0]
    assert abs(lon - ORIGIN_LON) < 0.01 and abs(lat - ORIGIN_LAT) < 0.01
    assert shadows_geojson(idx((box(0, 0, 10, 10), 10.0)), 1.0, SOUTH)["features"] == []


DATA = Path(__file__).resolve().parents[2] / "data" / "buildings.geojson"


@pytest.mark.skipif(not DATA.exists(), reason="data/buildings.geojson missing")
def test_real_data_loads():
    bs = load_buildings(DATA)
    assert len(bs) > 300
    assert all(b.height >= 3 and not b.polygon.is_empty for b in bs)


def test_load_buildings_handles_multipolygons_and_courtyards(tmp_path):
    import json

    from shadow.geometry import ORIGIN_LAT, ORIGIN_LON

    d = 0.0005  # about 50 m

    def sq(x0, y0, s):
        return [[ORIGIN_LON + x0, ORIGIN_LAT + y0], [ORIGIN_LON + x0 + s, ORIGIN_LAT + y0],
                [ORIGIN_LON + x0 + s, ORIGIN_LAT + y0 + s], [ORIGIN_LON + x0, ORIGIN_LAT + y0 + s],
                [ORIGIN_LON + x0, ORIGIN_LAT + y0]]

    courtyard = {"type": "Polygon", "coordinates": [sq(0, 0, d), sq(d / 4, d / 4, d / 2)]}
    two_blocks = {"type": "MultiPolygon", "coordinates": [[sq(2 * d, 0, d / 2)], [sq(3 * d, 0, d / 2)]]}
    fc = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": g, "properties": {"id": i, "height": 10}}
        for i, g in enumerate([courtyard, two_blocks])
    ]}
    path = tmp_path / "b.geojson"
    path.write_text(json.dumps(fc))
    bs = load_buildings(path)
    assert [b.id for b in bs] == [0, 1, 1]  # the MultiPolygon is no longer dropped or crashed on
    outer = bs[0].polygon
    assert len(outer.interiors) == 1  # the courtyard is kept, not filled in
    assert outer.area < 0.8 * (outer.exterior.length / 4) ** 2
