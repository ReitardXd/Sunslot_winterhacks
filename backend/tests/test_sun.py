from datetime import date, datetime, timedelta

import pytest

from shadow.sun import IST, day_steps, solar_position

LAT, LON = 12.973, 80.244


def at(h, m=0):
    return datetime(2026, 12, 17, h, m, tzinfo=IST)


def test_night_is_below_horizon():
    assert solar_position(at(3), LAT, LON)[0] < 0
    assert solar_position(at(22), LAT, LON)[0] < 0


def test_solar_noon_altitude_and_time():
    best_alt, best_i = max(
        (solar_position(at(11) + timedelta(minutes=i), LAT, LON)[0], i) for i in range(120)
    )
    assert best_alt == pytest.approx(53.7, abs=0.7)  # 90 - |lat - declination(-23.3)|
    assert 58 <= best_i <= 76  # about 12:06 IST at this longitude


def test_morning_sun_is_south_east():
    alt, az = solar_position(at(9), LAT, LON)
    assert 25 < alt < 40
    assert 115 < az < 140


def test_afternoon_sun_is_south_west():
    alt, az = solar_position(at(15), LAT, LON)
    assert 25 < alt < 42
    assert 215 < az < 245


def test_day_steps_cover_winter_day():
    steps = day_steps(date(2026, 12, 17), LAT, LON)
    assert 40 <= len(steps) <= 48
    assert 105 < steps[0][2] < 125  # sunrise is ESE in December
    assert all(alt >= 3 for _, alt, _ in steps)
