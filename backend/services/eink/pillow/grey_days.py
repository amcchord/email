"""What the front page shows when nothing is running and the sky is grey.

With no shadow to draw, the quiet picture gives way to a set of pages that take turns by the
clock. There are three kinds:

* ``cartoon``: a room with a caption, whose window shows the weather outside;
* ``hiding``: a floor of the house with someone to find, in a new place every time;
* ``above``: the house rising out of the cloud, with the sun where it is behind the grey.

The pictures and every word on them are kept with the other private drawings, in ``grey/``
and ``grey/pages.json``, so this module only picks. Everything follows from the time, so API
workers agree and nothing is stored. A page that can't be read gives up its turn.

An entry in ``pages.json`` can say when it applies: ``sky`` lists any of "dry", "wet" and
"fog"; ``from`` and ``until`` are local hours, 13.5 being half past one; ``months`` are numbers.
``sunny_days`` shares these rules and adds ``below`` and ``above``, in degrees outside.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from PIL import Image

from ..sky_position import sun_at
from .drawings import LOWEST_SUN, Drawings
from .flavor import _rotate
from .helpers import fmt_clock, forecast_day_date, parse_iso
from .render_ctx import RenderContext

logger = logging.getLogger(__name__)

_WET = {"rainy", "pouring", "lightning", "lightning-rainy", "hail"}
_DRY = {"cloudy", "windy-variant"}
_SUNNY = {"sunny", "clear", "partlycloudy", "windy"}


@dataclass(frozen=True)
class GreyPage:
    kind: str
    headline: tuple[str, str, str]
    caption: str
    aside: str                               # at the right, under the picture; may be empty
    quote: Optional[dict[str, str]]          # None leaves the hourly line in place
    ink: Image.Image
    cover: Optional[Image.Image] = None      # what stands in front of the sun
    perch: tuple[float, float] = (0, 0)      # who keeps watch, for the hours to keep clear of
    horizon: float = 0                       # where the sun's path comes down to


def kind_of_sky(state: str) -> Optional[str]:
    """"dry", "wet" or "fog", or None for a sky that isn't grey. Snow has its own picture."""
    return ("wet" if state in _WET else "fog" if state == "fog" else
            "dry" if state in _DRY else None)


def choose(ha: dict, ctx: RenderContext, store: Drawings, *,
           captioned: bool = True) -> Optional[GreyPage]:
    """The page whose turn it is, or None when the sky isn't grey or no page can be set.

    ``captioned`` is False when the line under the picture is needed for something else; a
    cartoon is nothing without its caption, so the other pages share its turns.
    """
    sky = kind_of_sky(str((ha.get("weather") or {}).get("state") or "").lower())
    book = store.grey
    if sky is None or book is None:
        return None
    try:
        pages = [p for p in book["pages"] if captioned or p["kind"] != "cartoon"]
        turn = int(ctx.now_utc.timestamp() // (float(book["minutes"]) * 60))
        for i in range(len(pages)):
            chosen = pages[(turn + i) % len(pages)]
            page = _SETTERS[chosen["kind"]](chosen, turn // len(pages), sky, ha, ctx, store)
            if page is not None:
                return page
    except (LookupError, TypeError, ValueError, ArithmeticError, AttributeError):
        logger.exception("The grey-day pages can't be read; setting the plain picture")
    return None


# ── Choosing ───────────────────────────────────────────────────────────


def applies(rule: dict[str, Any], now: datetime, sky: str,
            degrees: Optional[float] = None) -> bool:
    hour = now.hour + now.minute / 60
    if degrees is None and ("below" in rule or "above" in rule):
        return False
    return (sky in rule.get("sky", (sky,)) and rule.get("from", 0) <= hour < rule.get("until", 24)
            and now.month in rule.get("months", (now.month,))
            and (degrees is None
                 or rule.get("above", -999) < degrees < rule.get("below", 999)))


def pick(rules: list[dict], seed: str, n: int, now: datetime, sky: str,
         degrees: Optional[float] = None) -> Optional[dict]:
    """The nth of those that apply now, in a shuffled order that never repeats early."""
    fitting = [rule for rule in rules if applies(rule, now, sky, degrees)]
    return _rotate(fitting, seed, n) if fitting else None


def headline(page: dict, n: int, now: datetime, sky: str, degrees: Optional[float] = None,
             **words: str) -> tuple[str, str, str]:
    head = pick(page["heads"], "head", n, now, sky, degrees)
    upright, slanted = head["head"]
    return upright, f" {slanted}", (head.get("deck") or page["deck"]).format(**words).strip()


def own_quote(page: dict, n: int, now: datetime, sky: str) -> Optional[dict[str, str]]:
    """Every other time the page comes round, a line of its own instead of the hourly one."""
    line = pick(page["quotes"], "quote", n // 2, now, sky) if n % 2 == 0 else None
    return line and {"kind": "quote", "text": line["text"], "byline": line["byline"]}


# ── The pages ──────────────────────────────────────────────────────────


def _cartoon(page: dict, n: int, sky: str, _ha: dict, ctx: RenderContext,
             store: Drawings) -> Optional[GreyPage]:
    now = ctx.now_local
    scenes = [s for s in page["scenes"] if any(applies(line, now, sky) for line in s["lines"])]
    scene = _rotate(scenes, "scene", n)
    ink = store.mask(f"grey/{scene['picture']}-{'wet' if sky == 'wet' else 'dry'}.png")
    if ink is None:
        return None
    line = pick(scene["lines"], scene["picture"], n // len(scenes), now, sky)
    return GreyPage("cartoon", headline(page, n, now, sky, where=scene["where"]),
                    f"\u201c{line['text']}\u201d", "", own_quote(page, n, now, sky), ink)


def _hiding(page: dict, n: int, sky: str, _ha: dict, ctx: RenderContext,
            store: Drawings) -> Optional[GreyPage]:
    now = ctx.now_local
    order = f"place {now.toordinal()}"      # each day in its own order, so no place comes back
    place = _rotate(page["places"], order, n)
    ink = store.mask(f"grey/{place['picture']}.png")
    if ink is None:
        return None
    before = _rotate(page["places"], order, n - 1)
    return GreyPage("hiding", headline(page, n, now, sky),
                    place["floor"] if now.hour < 12 else place["hint"],
                    page["last"].format(answer=before["answer"]),
                    own_quote(page, n, now, sky), ink)


def _above(page: dict, n: int, sky: str, ha: dict, ctx: RenderContext,
           store: Drawings) -> Optional[GreyPage]:
    now = ctx.now_local
    chosen = _rotate(page["pictures"], "above", n)
    name = f"grey/{chosen['picture']}-{'fog' if sky == 'fog' else 'cloud'}"
    ink, cover = store.mask(f"{name}-ink.png"), store.mask(f"{name}-cover.png")
    if ink is None or cover is None:
        return None
    height = round(sun_at(ctx.now_utc, store.latitude, store.longitude).elevation)
    setting = parse_iso((ha.get("sun") or {}).get("nextSetting"))
    aside = "" if setting is None else f"Sunset {fmt_clock(setting, tz=ctx.zone).split(' ')[0]}."
    return GreyPage("above", headline(page, n, now, sky, sun=next_sun(ha, ctx, store)),
                    _rotate(page["captions"], "caption", n).format(height=height), aside,
                    own_quote(page, n, now, sky), ink, cover, tuple(chosen["perch"]))


_SETTERS = {"cartoon": _cartoon, "hiding": _hiding, "above": _above}


def next_sun(ha: dict, ctx: RenderContext, store: Drawings) -> str:
    """When the forecast next has the sun out, as a sentence. Empty when it doesn't say.

    Today needs two such hours in a row, so one brighter hour in a grey afternoon isn't a promise.
    """
    forecast = (ha.get("weather") or {}).get("forecast") or {}
    today, before = ctx.now_local.date(), None
    for slot in forecast.get("hourly") or []:
        when = parse_iso(slot.get("datetime"))
        if when is None or when <= ctx.now_utc or when.astimezone(ctx.zone).date() != today:
            continue
        out = (str(slot.get("condition") or "").lower() in _SUNNY
               and sun_at(when, store.latitude, store.longitude).elevation >= LOWEST_SUN)
        if out and before is not None:
            return f"Down here, by about {fmt_clock(before, tz=ctx.zone).replace(':00', '')}."
        before = when if out else None
    ahead = [(day, str(slot.get("condition") or "").lower())
             for slot in forecast.get("daily") or []
             if (day := forecast_day_date(slot.get("datetime"), ctx.zone)) and day > today]
    for day, condition in ahead:
        wait = (day - today).days
        if condition in _SUNNY and wait < 7:
            return f"Down here, not before {'tomorrow' if wait == 1 else f'{day:%A}'}."
    return "Down here, not this week." if len(ahead) >= 5 else ""
