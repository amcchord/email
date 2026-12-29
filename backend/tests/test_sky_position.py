"""The sun and moon arithmetic against published times for Boston."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from backend.services.eink.sky_position import horizon_crossing, moon_at, place_sun, sun_at

ZONE = ZoneInfo("America/New_York")
BOSTON = (42.36, -71.06)


@pytest.mark.parametrize("day, rise, fall", [
    ((2026, 12, 21), (7, 10), (16, 15)),
    ((2027, 3, 20), (6, 46), (18, 55)),
    ((2027, 6, 21), (5, 7), (20, 25)),
    ((2027, 11, 7), (6, 26), (16, 30)),  # the day the clocks go back
])
def test_sunrise_and_sunset_match_the_almanac(day, rise, fall):
    noon = datetime(*day, 12, tzinfo=ZONE)
    for rising, (hour, minute) in ((True, rise), (False, fall)):
        found = horizon_crossing(noon, *BOSTON, rising=rising)
        assert abs(found - noon.replace(hour=hour, minute=minute)) <= timedelta(minutes=2)


def test_sun_is_due_south_and_highest_at_solar_noon():
    sun = sun_at(datetime(2027, 6, 21, 12, 46, tzinfo=ZONE), *BOSTON)
    assert sun.hour_angle == pytest.approx(0, abs=0.5)
    assert sun.azimuth == pytest.approx(180, abs=1)
    assert sun.elevation == pytest.approx(71.1, abs=0.2)
    assert sun.declination == pytest.approx(23.4, abs=0.1)


def test_place_sun_agrees_with_sun_at():
    sun = sun_at(datetime(2027, 1, 2, 14, 10, tzinfo=ZONE), *BOSTON)
    assert place_sun(sun.declination, sun.hour_angle, BOSTON[0]) == pytest.approx(
        (sun.azimuth, sun.elevation))


def test_no_crossing_where_the_sun_stays_up():
    assert horizon_crossing(datetime(2027, 6, 21, 12, tzinfo=ZONE), 78.2, 15.6, rising=True) is None


@pytest.mark.parametrize("when, lit, waxing", [
    ((2026, 12, 23, 20), 1.0, None),   # full moon 2026-12-24 01:28 UTC
    ((2027, 1, 7, 15), 0.0, None),     # new moon 2027-01-07 20:24 UTC
    ((2027, 1, 15, 15), 0.5, True),    # first quarter 2027-01-15 20:34 UTC
    ((2026, 12, 30, 14), 0.5, False),  # last quarter 2026-12-30 18:59 UTC
])
def test_moon_phases_match_the_almanac(when, lit, waxing):
    moon = moon_at(datetime(*when, tzinfo=ZONE), *BOSTON)
    assert moon.lit == pytest.approx(lit, abs=0.02)
    if waxing is not None:
        assert moon.waxing is waxing
