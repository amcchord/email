"""Where the sun and moon stand over a place, from arithmetic alone.

Home Assistant reports sunrise and sunset but not the sun's path through the day, which the
front page's shadow follows, nor the moon. These are the standard low-precision formulas:
the sun is good to about 0.01 degree and the moon to about 0.3, far finer than a pixel.
Bearings are degrees clockwise from true north.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

_J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
# The sun's centre is this far down when its upper edge touches the horizon.
_HORIZON = -0.833


@dataclass(frozen=True)
class SunPosition:
    azimuth: float
    elevation: float
    declination: float
    hour_angle: float  # 0 when the sun is highest, 15 for each hour after


@dataclass(frozen=True)
class MoonPosition:
    elevation: float
    lit: float     # the lit share of the disc, 0 to 1
    waxing: bool   # lit on the right, seen from the northern hemisphere


def _days(when: datetime) -> float:
    return (when.astimezone(timezone.utc) - _J2000).total_seconds() / 86400


def _sidereal(days: float, longitude: float) -> float:
    return (280.46061837 + 360.98564736629 * days + longitude) % 360


def _obliquity(days: float) -> float:
    return math.radians(23.439 - 3.6e-7 * days)


def _sun_longitude(days: float) -> float:
    anomaly = math.radians(357.529 + 0.98560028 * days)
    mean = 280.459 + 0.98564736 * days
    return (mean + 1.915 * math.sin(anomaly) + 0.02 * math.sin(2 * anomaly)) % 360


def place_sun(declination: float, hour_angle: float, latitude: float) -> tuple[float, float]:
    """(azimuth, elevation) of a sun at this declination and hour angle."""
    lat, dec, h = (math.radians(v) for v in (latitude, declination, hour_angle))
    elevation = math.asin(math.sin(lat) * math.sin(dec)
                          + math.cos(lat) * math.cos(dec) * math.cos(h))
    azimuth = math.atan2(-math.sin(h),
                         math.tan(dec) * math.cos(lat) - math.sin(lat) * math.cos(h))
    return math.degrees(azimuth) % 360, math.degrees(elevation)


def sun_at(when: datetime, latitude: float, longitude: float) -> SunPosition:
    days = _days(when)
    along, tilt = math.radians(_sun_longitude(days)), _obliquity(days)
    ascension = math.degrees(math.atan2(math.cos(tilt) * math.sin(along), math.cos(along)))
    declination = math.degrees(math.asin(math.sin(tilt) * math.sin(along)))
    hour_angle = (_sidereal(days, longitude) - ascension + 180) % 360 - 180
    azimuth, elevation = place_sun(declination, hour_angle, latitude)
    return SunPosition(azimuth, elevation, declination, hour_angle)


def moon_at(when: datetime, latitude: float, longitude: float) -> MoonPosition:
    days = _days(when)
    anomaly = math.radians(134.963 + 13.064993 * days)
    argument = math.radians(93.272 + 13.229350 * days)
    along = math.radians(218.316 + 13.176396 * days + 6.289 * math.sin(anomaly))
    above = math.radians(5.128 * math.sin(argument))
    tilt = _obliquity(days)
    ascension = math.atan2(math.sin(along) * math.cos(tilt) - math.tan(above) * math.sin(tilt),
                           math.cos(along))
    declination = math.asin(math.sin(above) * math.cos(tilt)
                            + math.cos(above) * math.sin(tilt) * math.sin(along))
    hour_angle = _sidereal(days, longitude) - math.degrees(ascension)
    _, elevation = place_sun(math.degrees(declination), hour_angle, latitude)
    ahead = (math.degrees(along) - _sun_longitude(days)) % 360
    return MoonPosition(elevation, (1 - math.cos(math.radians(ahead))) / 2, ahead < 180)


def horizon_crossing(day: datetime, latitude: float, longitude: float, *,
                     rising: bool) -> Optional[datetime]:
    """Sunrise or sunset on the local calendar day of `day`; None where the sun does neither."""
    noon = day.replace(hour=12, minute=0, second=0, microsecond=0)
    noon -= timedelta(minutes=4 * sun_at(noon, latitude, longitude).hour_angle)
    dark = noon + timedelta(hours=-12 if rising else 12)
    if (sun_at(noon, latitude, longitude).elevation < _HORIZON
            or sun_at(dark, latitude, longitude).elevation > _HORIZON):
        return None
    light = noon
    for _ in range(24):  # to within a second
        middle = dark + (light - dark) / 2
        if sun_at(middle, latitude, longitude).elevation < _HORIZON:
            dark = middle
        else:
            light = middle
    return light
