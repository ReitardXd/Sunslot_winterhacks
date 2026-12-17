from datetime import datetime

from common.forecast import label_for, parse_response
from shadow.sun import IST

RAW = {
    "hourly": {
        "time": ["2026-12-18T09:00", "2026-12-18T10:00"],
        "temperature_2m": [27.1, 28.0],
        "relative_humidity_2m": [70, None],
        "precipitation": [0.0, 0.4],
        "precipitation_probability": [10, None],
        "cloud_cover": [20, 80],
        "wind_speed_10m": [8.0, 9.0],
        "direct_radiation": [300.0, None],
        "diffuse_radiation": [100.0, 90.0],
    }
}


def test_parse_values_tz_and_nulls():
    h = parse_response(RAW)
    t1 = datetime(2026, 12, 18, 9, tzinfo=IST)
    t2 = datetime(2026, 12, 18, 10, tzinfo=IST)
    assert h[t1].direct == 300.0 and h[t1].label == t1
    assert h[t2].direct == 0.0 and h[t2].rh == 50.0
    assert h[t2].precip_prob == 0.0 and h[t2].precip_mm == 0.4


def test_label_for_maps_step_to_hour_end():
    d = lambda hh, mm: datetime(2026, 12, 18, hh, mm, tzinfo=IST)
    assert label_for(d(8, 45)) == d(9, 0)
    assert label_for(d(9, 0)) == d(10, 0)
    assert label_for(d(9, 45)) == d(10, 0)
