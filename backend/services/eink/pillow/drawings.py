"""The stored drawings of the house, read from a folder outside the repository.

They show a real home, so they are never committed. ``scripts/eink_drawings/build.py`` makes
the folder from the house model and ``EINK_DRAWINGS_PATH`` names it. Every drawing is a
1-bit mask the size it is printed, ink where it is set, so a render only pastes them.

Without the folder, or with one this code doesn't know, ``load`` returns None and the page
is set without a picture. A single unreadable file costs only that picture.

Shadows
-------
The sun's place in the sky depends on two things: its declination, which drifts over the
year, and its hour angle, which runs through the day. A drawing is stored for each step of
both, so spring and autumn share drawings and clock changes don't matter. ``DECLINATIONS``
is closer together in winter, when shadows are long and a small change shows.

In winter the roof ridge's shadow can be followed all day from the north side. In the longer
days its afternoon shadow falls behind the house, so from ``east_from`` the drawing is seen
from the east, where the chimney's shadow is in the open.
"""
from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Optional

from PIL import Image

from ..sky_position import SunPosition, place_sun

logger = logging.getLogger(__name__)

VERSION = 1
MANIFEST = "manifest.json"
GREY_PAGES = "grey/pages.json"  # what ``grey_days`` shows; optional
SUNNY_PAGES = "sunny/pages.json"  # what ``sunny_days`` shows; optional
GREY_VERSION = 1                # of both
PICTURE_SIZE = (496, 296)

DECLINATIONS = (-23.4, -22.0, -20.5, -19.0, -17.3, -15.5, -13.5, -11.5, -9.2, -7.0, -4.5,
                -2.0, 0.8, 3.5, 6.5, 9.5, 12.5, 15.5, 18.5, 21.0, 23.4)
HOUR_STEP = 2.5  # degrees of hour angle, ten minutes
# Below this the shadows run off the page and the night picture takes over.
LOWEST_SUN = 3.0


def shadow_file(day: int, slot: int) -> str:
    return f"shadows/{day:02d}_{slot:+03d}.png"


@dataclass(frozen=True)
class View:
    """Where a point of the house lands in a picture. The projection is parallel, so linear."""

    pointer: tuple[float, float, float]
    ground: float
    origin: tuple[float, float]
    axes: tuple[tuple[float, float], tuple[float, float], tuple[float, float]]

    def place(self, point: tuple[float, float, float]) -> tuple[float, float]:
        return tuple(self.origin[i] + sum(p * axis[i] for p, axis in zip(point, self.axes))
                     for i in (0, 1))

    def shadow_tip(self, azimuth: float, elevation: float) -> tuple[float, float]:
        """Where the pointer's shadow ends on the lawn. The model's +Y is northeast."""
        x, y, z = self.pointer
        length = (z - self.ground) / math.tan(math.radians(elevation))
        bearing = math.radians(azimuth - 45)
        return self.place((x - math.sin(bearing) * length, y - math.cos(bearing) * length,
                           self.ground))


@dataclass(frozen=True)
class Shadow:
    picture: Image.Image
    side: str          # "north" or "east"
    points: bool       # the pointer's shadow ends on open lawn inside the picture


class Drawings:
    """One installed folder. Recent masks stay decoded: a day's shadows and the rest of the
    pictures fit, at about 150 kB each."""

    def __init__(self, folder: str, manifest: dict[str, Any],
                 grey: Optional[dict[str, Any]] = None,
                 sunny: Optional[dict[str, Any]] = None):
        self.folder = folder
        self.grey, self.sunny = grey, sunny
        self.latitude = float(manifest["latitude"])
        self.longitude = float(manifest["longitude"])
        self.views = {
            side: View(tuple(v["pointer"]), float(v["ground"]), tuple(v["origin"]),
                       tuple(tuple(axis) for axis in v["axes"]))
            for side, v in manifest["views"].items()
        }
        self._days = manifest["days"]
        self._marks = manifest["marks"]
        self._picks = manifest["picks"]
        self.gaps = {room: [tuple(p) for p in gap] for room, gap in manifest["gaps"].items()}

    @lru_cache(maxsize=64)
    def mask(self, name: str) -> Optional[Image.Image]:
        """A stored drawing, or None when it can't be read."""
        try:
            with Image.open(os.path.join(self.folder, name)) as image:
                image.load()
                return image.copy()
        except (OSError, ValueError, SyntaxError) as e:
            logger.warning("E-ink drawing %s is unreadable: %s", name, e)
            return None

    def marks(self, name: str) -> dict[str, tuple[float, float]]:
        return {key: tuple(p) for key, p in self._marks[name].items()}

    def picked(self, name: str, wanted) -> Optional[Image.Image]:
        """The glass in drawing `name` that belongs to the rooms or machines in `wanted`."""
        index = self.mask(f"{name}-picks.png")
        if index is None:
            return None
        chosen = {i + 1 for i, key in enumerate(self._picks[name]) if key in wanted}
        return index.point([255 if i in chosen else 0 for i in range(256)], mode="1")

    def shadow(self, sun: SunPosition) -> Optional[Shadow]:
        """The nearest stored shadow, or None when the sun is too low to draw one."""
        day = min(range(len(DECLINATIONS)),
                  key=lambda i: abs(DECLINATIONS[i] - sun.declination))
        entry, slot = self._days[day], round(sun.hour_angle / HOUR_STEP)
        if sun.elevation < LOWEST_SUN or not entry["first"] <= slot <= entry["last"]:
            return None
        picture = self.mask(shadow_file(day, slot))
        if picture is None:
            return None
        turn = entry["east_from"]
        side = "east" if turn is not None and slot >= turn else "north"
        return Shadow(picture, side, entry["points"][slot - entry["first"]] == "1")

    def turns_east(self, sun: SunPosition) -> bool:
        """Whether a sun at this point of today is drawn from the east."""
        day = min(range(len(DECLINATIONS)),
                  key=lambda i: abs(DECLINATIONS[i] - sun.declination))
        turn = self._days[day]["east_from"]
        return turn is not None and round(sun.hour_angle / HOUR_STEP) >= turn


def slots(declination: float, latitude: float) -> range:
    """The hour-angle steps at which the sun is high enough to draw, on such a day."""
    reach = range(-72, 73)
    up = [s for s in reach
          if place_sun(declination, s * HOUR_STEP, latitude)[1] >= LOWEST_SUN]
    return range(up[0], up[-1] + 1) if up else range(0)


def load(folder: Optional[str]) -> Optional[Drawings]:
    """The drawings in `folder`, or None when there are none this code can use."""
    if not folder:
        return None
    try:
        stamp = os.stat(os.path.join(folder, MANIFEST)).st_mtime_ns
    except OSError:
        return None
    return _load(folder, stamp, *(_stamp(os.path.join(folder, book))
                                  for book in (GREY_PAGES, SUNNY_PAGES)))


def _stamp(path: str) -> Optional[int]:
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


@lru_cache(maxsize=2)
def _load(folder: str, _changed: int, grey: Optional[int],
          sunny: Optional[int]) -> Optional[Drawings]:
    try:
        with open(os.path.join(folder, MANIFEST), encoding="utf-8") as f:
            manifest = json.load(f)
        if manifest.get("version") != VERSION:
            logger.error("E-ink drawings in %s are version %s and this code reads %s; "
                         "rebuild them", folder, manifest.get("version"), VERSION)
            return None
        return Drawings(folder, manifest, *(
            _pages(folder, book) if stamp is not None else None
            for book, stamp in ((GREY_PAGES, grey), (SUNNY_PAGES, sunny))))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        logger.exception("E-ink drawings in %s are unusable; setting the page without them",
                         folder)
        return None


def _pages(folder: str, name: str) -> Optional[dict[str, Any]]:
    """The grey-day or sunny pages, or None. A fault here costs those pages and nothing else."""
    try:
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            book = json.load(f)
        if isinstance(book, dict) and book.get("version") == GREY_VERSION:
            return book
        logger.error("%s in %s isn't version %s", name, folder, GREY_VERSION)
    except (OSError, ValueError):
        logger.exception("%s in %s is unreadable", name, folder)
    return None
