from datetime import date, datetime, timedelta

from shapely.geometry import box

from common.forecast import Hour
from shadow.availability import best_windows, hourly_scores
from shadow.geometry import ORIGIN_LAT, ORIGIN_LON, Building, BuildingIndex, Spot
from shadow.sun import IST

DAY = date(2026, 12, 18)
SPOT = Spot("A", ORIGIN_LON, ORIGIN_LAT, 0.0)
OPEN = BuildingIndex([])
# a very wide, very tall wall south of the spot: it shades the spot all day in December
WALL = BuildingIndex([Building(id=1, polygon=box(-300, -45, 300, -30), height=100.0)])


def forecast(direct=600.0, diffuse=100.0, rh=40.0, precip=None, wind=5.0, prob=0.0):
    precip = precip or {}
    out = {}
    for hr in range(6, 19):
        t = datetime(2026, 12, 18, hr, tzinfo=IST)
        out[t] = Hour(
            label=t, temp_c=28.0, rh=rh, precip_mm=precip.get(hr, 0.0), precip_prob=prob,
            cloud=0.0, wind_kmh=wind, direct=direct, diffuse=diffuse,
        )
    return out


def scores(index, fc):
    return hourly_scores(index, SPOT, DAY, fc, ORIGIN_LAT, ORIGIN_LON)


def test_open_spot_gets_beam_plus_diffuse():
    hs = scores(OPEN, forecast())
    assert hs and all(h.sunlit_frac == 1.0 for h in hs)
    assert all(abs(h.effective_wm2 - 700.0) < 1e-6 for h in hs)


def test_shaded_spot_only_gets_diffuse():
    hs = scores(WALL, forecast())
    assert all(h.sunlit_frac == 0.0 for h in hs)
    assert all(abs(h.effective_wm2 - 100.0) < 1e-6 for h in hs)
    assert max(h.score for h in hs) < max(h.score for h in scores(OPEN, forecast()))


def test_overcast_hours_make_shadows_irrelevant():
    fc = forecast(direct=0.0, diffuse=150.0)
    a, b = scores(OPEN, fc), scores(WALL, fc)
    assert [round(h.score, 6) for h in a] == [round(h.score, 6) for h in b]


def test_rain_vetoes_hour_and_windows_avoid_it():
    hs = scores(OPEN, forecast(precip={12: 1.0}))
    rainy = [h for h in hs if h.rain]
    assert len(rainy) == 1 and rainy[0].score == 0.0
    for w in best_windows(hs, 3, 5):
        assert w.end <= datetime(2026, 12, 18, 11, tzinfo=IST) or w.start >= datetime(2026, 12, 18, 12, tzinfo=IST)


def test_humidity_lowers_score():
    dry = max(h.score for h in scores(OPEN, forecast(rh=30.0)))
    humid = max(h.score for h in scores(OPEN, forecast(rh=90.0)))
    assert humid < dry


def test_scores_bounded_and_windows_do_not_overlap():
    hs = scores(OPEN, forecast())
    assert all(0.0 <= h.score <= 1.0 for h in hs)
    ws = best_windows(hs, 3, 3)
    assert len(ws) == 3
    for i, a in enumerate(ws):
        assert a.end - a.start == timedelta(hours=3)
        for b in ws[i + 1 :]:
            assert a.end <= b.start or b.end <= a.start


def test_direct_sun_hours_count_lit_steps_not_hours():
    from common.forecast import label_for
    from shadow.availability import day_report
    from shadow.sun import day_steps

    fc = forecast()
    rep = day_report(OPEN, [SPOT], fc, DAY, ORIGIN_LAT, ORIGIN_LON)["A"]
    lit_steps = sum(1 for t, _, _ in day_steps(DAY, ORIGIN_LAT, ORIGIN_LON) if label_for(t) in fc)
    assert rep["direct_sun_h"] == lit_steps / 4  # every daylight 15-min step is lit on an open spot
    # the old UI figure (sum of sunlit_frac) counts a sunrise hour with one lit step as a full hour
    assert sum(h.sunlit_frac for h in rep["hours"]) > rep["direct_sun_h"]
    assert day_report(WALL, [SPOT], fc, DAY, ORIGIN_LAT, ORIGIN_LON)["A"]["direct_sun_h"] == 0
