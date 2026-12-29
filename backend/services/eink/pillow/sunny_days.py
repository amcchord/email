"""What the front page shows when nothing is running and the sun is out.

The house's own shadow is one of four pages that take turns by the clock:

* ``shadow``: the house from above, drawn by ``front_page`` as it always was;
* ``field``: a scene with a caption, out in the sun or in a patch of it indoors;
* ``spot``: a cutaway of the house with the sun that is on its floors at this hour;
* ``path``: the sun's way across today's sky, between the year's shortest day and its longest.

As in ``grey_days``, the pictures and words are private, in ``sunny/`` with the other drawings,
and everything follows from the time. ``field`` pictures come in the light of the morning, the
middle of the day and the afternoon, and a scene is only used when the sun can reach it. ``spot``
pictures are kept by the sun's place in the sky, as the shadows are, with how much sun each room
has at every step, so the page can say how long it will stay.
"""
from __future__ import annotations

import hashlib
import logging
import math
from collections.abc import Callable, Iterable
from datetime import datetime, timedelta
from typing import Any, Optional

from ..sky_position import SunPosition, horizon_crossing, sun_at
from .drawings import LOWEST_SUN, Drawings
from .flavor import _rotate
from .grey_days import GreyPage, applies, headline, own_quote, pick
from .helpers import fmt_clock, parse_iso
from .render_ctx import RenderContext

logger = logging.getLogger(__name__)

_SKIES = {"sunny": "sun", "clear": "sun", "partlycloudy": "some", "windy": "wind"}
WORTH_SAYING = 4.0  # square feet of sun; a room with less doesn't count as having it


def kind_of_sky(state: str) -> Optional[str]:
    """"sun", "some" or "wind", or None when no shadow would fall."""
    return _SKIES.get(state)


class _Turn:
    """One quarter of an hour: whose it is, and the light in it."""

    def __init__(self, number: int, pages: list[dict], minutes: float, ha: dict,
                 ctx: RenderContext, store: Drawings, sky: str):
        self.number, self.pages, self.minutes = number, pages, minutes
        self.ha, self.ctx, self.store, self.sky = ha, ctx, store, sky
        self.now, self.sun = ctx.now_local, self._sun(ctx.now_utc)
        self.middle = self._sun(self._at(number + 0.5))
        weather = ha.get("weather") or {}
        outside = weather.get("outdoorTemp")
        self.degrees = weather.get("temperature") if outside is None else outside

    def whose(self, number: int) -> int:
        """Each hour starts one page further on, so none is tied to a quarter of the hour."""
        return (number + number // len(self.pages)) % len(self.pages)

    def _sun(self, when: datetime) -> SunPosition:
        return sun_at(when, self.store.latitude, self.store.longitude)

    def _at(self, number: float) -> datetime:
        return datetime.fromtimestamp(number * self.minutes * 60, self.now.tzinfo)

    def so_far(self, page: dict) -> Iterable[tuple[datetime, SunPosition]]:
        """The middle of each of this page's daylight turns today, up to and with this one.

        Going by the middle keeps a picture in place for its whole quarter of an hour.
        """
        midnight = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        first = math.ceil(midnight.timestamp() / (self.minutes * 60))
        for number in range(first, self.number + 1):
            if number == self.number or self.pages[self.whose(number)] is page and any(
                    self._sun(self._at(edge)).elevation >= LOWEST_SUN for edge in (number, number + 1)):
                when = self._at(number + 0.5)
                yield when, self._sun(when)


def choose(ha: dict, ctx: RenderContext, store: Drawings, *,
           captioned: bool = True) -> Optional[GreyPage]:
    """The page whose turn it is. None is the house's shadow, or no sun, or no pages.

    ``captioned`` is False when the line under the picture is needed for something else.
    """
    sky = kind_of_sky(str((ha.get("weather") or {}).get("state") or "").lower())
    book = store.sunny
    if sky is None or book is None:
        return None
    try:
        pages = [p for p in book["pages"] if captioned or p["kind"] != "field"]
        minutes = float(book["minutes"])
        turn = _Turn(int(ctx.now_utc.timestamp() // (minutes * 60)), pages, minutes, ha, ctx,
                     store, sky)
        for i in range(len(pages)):
            chosen = pages[(turn.whose(turn.number) + i) % len(pages)]
            if chosen["kind"] == "shadow":
                return None
            page = _SETTERS[chosen["kind"]](chosen, turn.number // len(pages), turn, book)
            if page is not None:
                return page
    except (LookupError, TypeError, ValueError, ArithmeticError, AttributeError):
        logger.exception("The sunny pages can't be read; setting the shadow")
    return None


def _least_seen(turn: _Turn, page: dict, on_offer: Callable[[datetime, SunPosition], list],
                name: Callable[[Any], str],
                favoured: Callable[[Any, int], bool] = lambda _thing, _i: False) -> Any:
    """What to show now: whatever today's earlier turns showed longest ago, or not at all.

    The day is played through from its start, so nothing needs to be stored. Among things not
    yet seen, those ``favoured`` on the day's i-th turn come first, then a daily shuffle.
    """
    seen: dict[str, int] = {}

    def best(offer: list, i: int) -> Any:
        return min(offer, default=None, key=lambda thing: (
            seen.get(name(thing), -1), not favoured(thing, i),
            hashlib.sha1(f"{turn.now.toordinal()}|{name(thing)}".encode()).digest()))

    shown = None
    for i, (when, sun) in enumerate(turn.so_far(page)):
        shown = best(on_offer(when, sun), i)
        if shown is not None:
            seen[name(shown)] = i
    return shown


# ── A scene with a caption ─────────────────────────────────────────────


def _part(sun: SunPosition) -> str:
    return "am" if sun.hour_angle < -20 else "noon" if sun.hour_angle < 25 else "pm"


def _field(page: dict, n: int, turn: _Turn, _book: dict) -> Optional[GreyPage]:
    def on_offer(when: datetime, sun: SunPosition) -> list:
        return [scene for scene in page["scenes"]
                if _part(sun) in scene["parts"] and applies(scene, when, turn.sky)]

    def favoured(scene: dict, i: int) -> bool:
        """In the warm months two scenes in three are out of doors, while there are any."""
        return (turn.now.month in page.get("outdoors", ()) and i % 3 != 2
                and bool(scene.get("out")))

    scene = _least_seen(turn, page, on_offer, lambda s: s["picture"], favoured)
    ink = scene and turn.store.mask(f"sunny/{scene['picture']}-{_part(turn.middle)}.png")
    if ink is None:
        return None
    line = pick(scene["lines"], scene["picture"], turn.now.toordinal(), turn.now, turn.sky,
                turn.degrees)
    heads = [h for h in page["heads"] if h.get("out") in (None, bool(scene.get("out")))]
    return GreyPage("field", headline({**page, "heads": heads}, n, turn.now, turn.sky, turn.degrees,
                                      where=scene["where"]),
                    f"\u201c{line['text']}\u201d", "",
                    own_quote(page, n, turn.now, turn.sky), ink)


# ── Where the sun is indoors ───────────────────────────────────────────


def _spot(page: dict, n: int, turn: _Turn, book: dict) -> Optional[GreyPage]:
    seasons, pace, suns = page["seasons"], float(page["pace"]), page["suns"]
    season = min(range(len(seasons)), key=lambda i: abs(seasons[i] - turn.sun.declination))

    def step(sun: SunPosition) -> int:
        return round(sun.hour_angle / pace)

    def at(k: int) -> dict:
        return suns.get(f"{season:02d}_{k:+03d}") or {"spots": [], "light": {}}

    spot = _least_seen(turn, page, lambda _when, sun: at(step(sun))["spots"], lambda s: s[1])
    ink = spot and turn.store.mask(f"sunny/{spot[0]}.png")
    if ink is None:
        return None
    room, now = spot[1], step(turn.middle)

    def has(k: int, where: str) -> bool:
        return at(k)["light"].get(where, 0) >= WORTH_SAYING

    last = now
    while has(last + 1, room):
        last += 1
    after = at(last + 1)["light"]
    if after:
        gone = turn.now + timedelta(minutes=((last + 0.5) * pace - turn.sun.hour_angle) * 4)
        gone += timedelta(minutes=-gone.minute % 10)
        following = [r for r in after if r != room and r in book["rooms"] and has(last + 1, r)]
        # Somewhere the sun isn't yet, if there is such a room; failing that, the sunniest.
        following.sort(key=lambda r: (has(now, r), -after[r]))
        caption, aside = _rotate(page["captions"], "caption", n)
        caption = caption.format(until=_short(gone))
        aside = aside.format(next=book["rooms"][following[0]][0]) if following else ""
    else:
        caption, aside = page["last"], _sunset(turn)
    name, there = book["rooms"][room]    # "the landing", "on the landing"
    return GreyPage("spot", headline(page, n, turn.now, turn.sky, turn.degrees,
                                     room=name, there=there),
                    caption, aside, own_quote(page, n, turn.now, turn.sky), ink)


# ── The sun's way across the sky ───────────────────────────────────────


def _path(page: dict, n: int, turn: _Turn, _book: dict) -> Optional[GreyPage]:
    name = _rotate(page["pictures"], f"path {turn.now.toordinal()}", n)
    ink, cover = (turn.store.mask(f"sunny/{name}-{part}.png") for part in ("ink", "cover"))
    if ink is None or cover is None:
        return None
    today, before = (_daylight(turn.now - timedelta(days=d), turn.store) for d in (0, 1))
    change = round((today - before).total_seconds() / 60)
    minutes = round(today.total_seconds() / 60)
    peak = turn.now - timedelta(minutes=turn.sun.hour_angle * 4 - 0.5)  # to the nearest minute
    reach = 1 / math.tan(math.radians(turn.sun.elevation))
    facts = {
        "length": f"{minutes // 60} hours {minutes % 60} minutes" if minutes % 60 else
                  f"{minutes // 60} hours",
        "change": page["change"][(change > 0) - (change < 0) + 1].format(
            minutes="A minute" if abs(change) == 1 else f"{abs(change)} minutes"),
        "height": round(turn.sun.elevation),
        "peak": page["peak"][turn.sun.hour_angle > 0].format(noon=_short(peak)),
        "shade": page["shade"][0 if reach < 0.95 else 1 if reach < 1.05 else 2].format(
            times=f"{reach:.1f}"),
        "sunset": _sunset(turn),
    }
    caption, aside = (part.format(**facts) for part in _rotate(page["captions"], "caption", n))
    return GreyPage("path", headline(page, n, turn.now, turn.sky, turn.degrees), caption, aside,
                    own_quote(page, n, turn.now, turn.sky), ink, cover,
                    horizon=float(page["horizon"]))


def _daylight(day: datetime, store: Drawings) -> timedelta:
    up, down = (horizon_crossing(day, store.latitude, store.longitude, rising=rising)
                for rising in (True, False))
    return down - up


def _short(when: datetime) -> str:
    return fmt_clock(when).split(" ")[0]


def _sunset(turn: _Turn) -> str:
    when = parse_iso((turn.ha.get("sun") or {}).get("nextSetting"))
    return "" if when is None else f"Sunset {fmt_clock(when, tz=turn.ctx.zone).split(' ')[0]}."


_SETTERS = {"field": _field, "spot": _spot, "path": _path}
