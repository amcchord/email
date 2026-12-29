"""The front page: a newspaper for the house, in one ink at 800x480.

The masthead, the headline column with its quote, and the strip along the bottom never
move. The picture on the left is rebuilt from what the machines are doing:

* nothing on: the house from above, its real shadow falling at the hour, or after dark only
  the windows of rooms that have a light on; the shadow takes turns with the pages in
  ``sunny_days``, and on a grey day those in ``grey_days`` have the picture to themselves;
* one room busy: that room slides out of the house along its own sight lines;
* two or three rooms busy: the rooms side by side, each machine showing its own state.

``front_states`` decides who leads and what each machine says. ``drawings`` holds the
pictures, which are kept outside the repository; without them the page sets the headline
where the picture would be. The quote is on every page.

Everything is drawn as set bits on a 1-bit sheet, so text and masks stay crisp and nothing
depends on the panel's palette until the last line of ``render_dashboard``.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any, Optional

from PIL import Image, ImageChops, ImageDraw, ImageFont

from backend.config import get_settings

from ..sky_position import (MoonPosition, SunPosition, horizon_crossing, moon_at, place_sun,
                            sun_at)
from . import drawings, flavor, fonts, front_states, grey_days, sunny_days
from .editorial import _WI_CODEPOINT, _WI_FALLBACK
from .front_states import LOST, NEEDS, NEXT, ON, WAITING, Machine
from .grey_days import GreyPage
from .helpers import fmt_clock, forecast_day_date, parse_iso
from .palette import Palette
from .render_ctx import RenderContext, build_render_context

INK, PAPER = 1, 0
SIZE = (800, 480)
LEFT, RIGHT = 20, 780
PICTURE_X, PICTURE_Y = 20, 108
PICTURE_W, PICTURE_H = drawings.PICTURE_SIZE
CAPTION = 427                            # baseline of the line under the picture
COLUMN_X, COLUMN_TOP, COLUMN_FOOT = 540, 112, 430
COLUMN_W = RIGHT - COLUMN_X
STRIP = 440

MOTTO = "\u201cAll the news that fits the house.\u201d"
NAMES = {"washer": "Washer", "dryer": "Dryer", "dishwasher": "Dishwasher", "sauna": "Sauna"}
# Rooms in the order they stand on the page, and the machines in each from left to right.
ROOMS = {"laundry": ("washer", "dryer"), "kitchen": ("dishwasher",), "sauna": ("sauna",)}
_COUNTS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_CLEAR_SKY = {"sunny", "clear", "clear-night", "partlycloudy", "windy"}
_RAIN = {"rainy", "pouring", "lightning-rainy", "hail"}
_SNOW = {"snowy", "snowy-rainy"}

Font = ImageFont.FreeTypeFont
Point = tuple[float, float]


def bold(size: int) -> Font:
    return fonts.serif(size, weight="bold")


def bold_italic(size: int) -> Font:
    return fonts.serif(size, weight="bold", italic=True)


def italic(size: int) -> Font:
    return fonts.serif(size, italic=True)


# ── The sheet ──────────────────────────────────────────────────────────


class Sheet:
    """A 1-bit page. Coordinates are panel pixels and text sits on its baseline."""

    def __init__(self) -> None:
        self.ink = Image.new("1", SIZE, PAPER)
        self.draw = ImageDraw.Draw(self.ink)

    def text(self, x: float, y: float, words: str, font: Font, *, ink: int = INK,
             align: str = "l", tracking: int = 0) -> None:
        x -= {"l": 0, "r": 1, "m": 0.5}[align] * width(words, font, tracking)
        for part in (words if tracking else [words]):
            self.draw.text((round(x), round(y)), part, font=font, fill=ink, anchor="ls")
            x += font.getlength(part) + tracking

    def label(self, x: float, y: float, words: str) -> float:
        """Small tracked capitals in the pixel face; returns where they end."""
        font = fonts.pix_trmnl(16, bold=True)
        self.text(x, y, words.upper(), font, tracking=2)
        return x + width(words.upper(), font, 2)

    def rect(self, x0: float, y0: float, x1: float, y1: float, ink: int = INK) -> None:
        self.draw.rectangle([round(x0), round(y0), round(x1) - 1, round(y1) - 1], fill=ink)

    def rule(self, x0: float, x1: float, y: float, weight: int = 1) -> None:
        self.rect(x0, y, x1, y + weight)

    def double_rule(self, x0: float, x1: float, y: float) -> None:
        self.rule(x0, x1, y, 3)
        self.rule(x0, x1, y + 5)

    def paste(self, mask: Image.Image, x: float, y: float, ink: int = INK) -> None:
        self.ink.paste(ink, (round(x), round(y)), mask)

    def shape(self, points: Sequence[Point], ink: int = INK) -> None:
        self._smooth(points, 0, lambda pen, to: pen.polygon([to(p) for p in points], fill=255),
                     ink)

    def line(self, points: Sequence[Point], weight: float, ink: int = INK) -> None:
        def stroke(pen, to):
            r = weight * 2
            pen.line([to(p) for p in points], fill=255, width=max(1, round(weight * 4)),
                     joint="curve")
            for x, y in (to(points[0]), to(points[-1])):
                pen.ellipse([x - r, y - r, x + r, y + r], fill=255)
        self._smooth(points, weight, stroke, ink)

    def dot(self, x: float, y: float, r: float, ink: int = INK) -> None:
        def disc(pen, to):
            (x0, y0), (x1, y1) = to((x - r, y - r)), to((x + r, y + r))
            pen.ellipse([x0, y0, x1, y1], fill=255)
        self._smooth([(x - r, y - r), (x + r, y + r)], 0, disc, ink)

    def cross(self, lines: Sequence[tuple[Point, Point]], weight: float) -> None:
        """Lines that show on both: dark over paper, light over ink."""
        mask = Image.new("1", SIZE, 0)
        pen = ImageDraw.Draw(mask)
        for a, b in lines:
            pen.line([a, b], fill=1, width=max(1, round(weight)))
        self.ink.paste(ImageChops.logical_xor(self.ink, mask))
        self.draw = ImageDraw.Draw(self.ink)

    def _smooth(self, points: Sequence[Point], reach: float,
                paint: Callable[[ImageDraw.ImageDraw, Callable], None], ink: int) -> None:
        """Paint at four times the size, then set each pixel that is mostly covered."""
        pad = math.ceil(reach) + 2
        x0 = math.floor(min(p[0] for p in points)) - pad
        y0 = math.floor(min(p[1] for p in points)) - pad
        w = math.ceil(max(p[0] for p in points)) + pad - x0
        h = math.ceil(max(p[1] for p in points)) + pad - y0
        big = Image.new("L", (w * 4, h * 4))
        paint(ImageDraw.Draw(big), lambda p: ((p[0] - x0) * 4, (p[1] - y0) * 4))
        small = big.resize((w, h), Image.Resampling.BOX)
        self.paste(small.point(lambda v: 255 if v > 127 else 0, mode="1"), x0, y0, ink)


# ── Measuring ──────────────────────────────────────────────────────────


def width(words: str, font: Font, tracking: int = 0) -> float:
    if not tracking:
        return font.getlength(words)
    return sum(font.getlength(c) for c in words) + tracking * max(0, len(words) - 1)


def wrap(words: str, font: Font, room: float) -> list[str]:
    """Lines no wider than `room`; a no-break space holds its words together."""
    lines, line = [], ""
    for word in words.split(" "):
        longer = f"{line} {word}".strip()
        if line and font.getlength(longer) > room:
            lines.append(line)
            line = word
        else:
            line = longer
    return [*lines, line]


def _held(words: str) -> str:
    """Keep a time with its AM or PM and a count with its unit, and use printers' quotes."""
    for loose in (" AM", " PM", " min", " to go"):
        words = words.replace(loose, loose.replace(" ", "\u00a0"))
    return words.replace("'", "\u2019")


def headline_lines(upright: str, slanted: str, size: int, room: float,
                   ) -> list[list[tuple[float, str, Font]]]:
    """A headline that turns italic: each line as (offset, word, font)."""
    lines, line, end = [], [], 0.0
    for words, font in ((upright, bold(size)), (slanted, bold_italic(size))):
        for word in words.strip(" ").split(" "):
            if not word:
                continue
            space = font.getlength(" ") if line else 0
            if line and end + space + font.getlength(word) > room:
                lines.append(line)
                line, end, space = [], 0.0, 0
            line.append((end + space, word, font))
            end += space + font.getlength(word)
    return [*lines, line]


# ── The page ───────────────────────────────────────────────────────────


def render_dashboard(img: Image.Image, ha: dict, P: Palette, *,
                     tz_name: Optional[str] = None) -> None:
    ha = ha or {}
    ctx = build_render_context(ha, P, tz_name=tz_name)
    store = drawings.load(get_settings().eink_drawings_path)
    img.paste(P.ink, (0, 0), set_page(ha, ctx, store).ink)


def set_page(ha: dict, ctx: RenderContext, store: Optional[drawings.Drawings]) -> Sheet:
    """Set the page on a clean sheet. `store` is None when there are no drawings."""
    sheet = Sheet()
    machines = front_states.arrange(ha, ctx)
    headline, quote = _headline(ha, ctx, machines), _quote(ha, ctx)
    page = _quiet_page(ha, ctx, store, machines)
    if page is not None:
        headline, quote = page.headline, page.quote or quote
    _masthead(sheet, ha, ctx)
    before = sheet.ink.copy()
    if store is not None and _picture(sheet, ha, ctx, store, machines, page):
        _column(sheet, headline, quote)
    else:
        sheet.paste(Image.new("1", SIZE, 1), 0, 0, PAPER)
        sheet.paste(before, 0, 0)
        _without_picture(sheet, headline, quote, machines)
    _strip(sheet, ha, ctx, store)
    return sheet


def _quiet_page(ha: dict, ctx: RenderContext, store: Optional[drawings.Drawings],
                machines: list[Machine]) -> Optional[GreyPage]:
    """The page for a quiet hour of daylight, unless it is the plain picture's turn."""
    if (store is None or ha.get("unavailable") or any(m.claims_picture for m in machines)
            or _after_dark(ctx, store)):
        return None
    return (grey_days.choose(ha, ctx, store, captioned=not machines)
            or sunny_days.choose(ha, ctx, store, captioned=not machines))


def _after_dark(ctx: RenderContext, store: drawings.Drawings) -> bool:
    """The sun is down, or too low for the day pictures."""
    sun = sun_at(ctx.now_utc, store.latitude, store.longitude)
    return sun.elevation < drawings.LOWEST_SUN


def _headline(ha: dict, ctx: RenderContext, machines: list[Machine]) -> tuple[str, str, str]:
    if ha.get("unavailable"):
        return "No news", " from the house.", "Home Assistant isn't answering."
    if machines and machines[0].claims_picture:
        return machines[0].headline
    calm = flavor.calm_copy(ctx, ha)
    deck = machines[0].headline[2] if machines else calm["deck"]
    return calm["head_pre"], calm["head_italic"], deck


def _quote(ha: dict, ctx: RenderContext) -> dict[str, str]:
    """This hour's line, or one from the standing collection."""
    line = ha.get("dashboardSnippet")
    text = str(line.get("text") or "").strip() if isinstance(line, dict) else ""
    if not text:
        return flavor.fallback_idle_snippet(ctx)
    return {"kind": str(line.get("kind") or "quote"), "text": text,
            "byline": str(line.get("byline") or "").strip()}


def _masthead(sheet: Sheet, ha: dict, ctx: RenderContext) -> None:
    now = ctx.now_local
    clock, half = fmt_clock(now).split(" ")
    sheet.text(LEFT - 2, 55, clock, bold(54))
    sheet.text(LEFT + 4 + width(clock, bold(54)), 55, half,
               fonts.serif(22, weight="semibold", italic=True))
    sheet.text(400, 53, "CAMBRIDGE", bold(46), align="m", tracking=3)

    weather = ha.get("weather") or {}
    outside = weather.get("outdoorTemp")
    outside = weather.get("temperature") if outside is None else outside
    if outside is not None and not ha.get("unavailable"):
        reading = f"{round(outside)}\u00b0"
        size = _fit([reading], bold, (54, 46, 40), 118)
        sheet.text(RIGHT + 2, 55, reading, bold(size), align="r")
        if weather.get("state"):
            glyph = _glyph(str(weather["state"]).lower(), night=_is_dark(ha))
            sheet.text(RIGHT - 6 - width(reading, bold(size)), 50, glyph,
                       fonts.icon_weather(32), align="r")
    sheet.double_rule(LEFT, RIGHT, 64)

    words = flavor.calm_copy(ctx, ha)["kicker"].capitalize()  # "The evening edition"
    face = fonts.serif(18, weight="semibold", italic=True)
    end = sheet.label(LEFT, 91, f"{now:%A, %B} {now.day}")
    start = RIGHT - width(words, face)
    sheet.text(start, 91, words, face)
    if start - end > width(MOTTO, italic(18)) + 24:
        sheet.text((start + end) / 2, 91, MOTTO, italic(18), align="m")
    sheet.rule(LEFT, RIGHT, 100)


def _glyph(state: str, *, night: bool = False) -> str:
    if night and state in ("sunny", "clear"):
        state = "clear-night"
    return _WI_CODEPOINT.get(state, _WI_FALLBACK)


def _is_dark(ha: dict) -> bool:
    return (ha.get("sun") or {}).get("state") == "below_horizon"


def _fit(words: Sequence[str], face: Callable[[int], Font], sizes: Sequence[int],
         room: float) -> int:
    """The first size at which the words, set one after another, fit."""
    return next((s for s in sizes if sum(face(s).getlength(w) for w in words) <= room), sizes[-1])


# ── Headline, deck and quote ───────────────────────────────────────────

# (headline size, most headline lines, smallest quote, sentences of deck). Tried in order, so
# the headline gives way first, then the deck. The quote never does.
_SETTINGS = ((38, 3, 22, 2), (36, 3, 21, 2), (34, 3, 20, 2), (34, 3, 20, 1), (32, 4, 19, 1),
             (30, 4, 18, 1), (28, 4, 18, 1), (28, 4, 17, 0), (26, 4, 16, 0), (24, 4, 15, 0))
_LARGEST_QUOTE = 30


def _column(sheet: Sheet, headline: tuple[str, str, str], quote: dict[str, str]) -> dict:
    """Headline, deck, double rule, quote. Returns what it settled on, for the tests."""
    upright, slanted, deck = (_held(part) for part in headline)
    sentences = [s if s.endswith(".") else f"{s}." for s in deck.split(". ") if s.strip()]
    for size, most, smallest, keep in _SETTINGS:
        lines = headline_lines(upright, slanted, size, COLUMN_W)
        under = wrap(" ".join(sentences[:keep]), italic(18), COLUMN_W) if keep else []
        under = [line for line in under if line]
        y = COLUMN_TOP + size * 0.76 + (len(lines) - 1) * size * 1.08
        rule = y + 23 * len(under) + (18 if under else 15)
        body = _quote_lines(quote, COLUMN_W - 8, COLUMN_FOOT - rule - 10, smallest)
        if len(lines) <= most and len(under) <= 3 and body:
            break
    else:  # longer than anything the service writes: cut the quote rather than lose it
        body = _quote_lines(quote, COLUMN_W - 8, COLUMN_FOOT - rule - 10, smallest, cut=True)

    for i, line in enumerate(lines):
        for offset, word, font in line:
            sheet.text(COLUMN_X + offset, COLUMN_TOP + size * 0.76 + i * size * 1.08, word, font)
    for i, line in enumerate(under):
        sheet.text(COLUMN_X, y + 26 + 23 * i, line, italic(18))
    sheet.double_rule(COLUMN_X, RIGHT, rule)
    _set_quote(sheet, COLUMN_X + 8, rule + 10, COLUMN_W - 8, COLUMN_FOOT - rule - 10, quote, body)
    return {"headline": size, "deck": keep, "quote": body[0]}


def _quote_face(quote: dict[str, str]) -> Callable[[int], Font]:
    """A quotation slants; an observation about the hour stands up like any other fact."""
    slanted = quote.get("kind") == "quote"
    return lambda size: fonts.serif(size, weight="semibold", italic=slanted)


def _quote_words(quote: dict[str, str]) -> str:
    words = quote["text"].replace("'", "\u2019").replace("\n", " ")
    words = words.replace(" \u2014", "\u00a0\u2014")  # a dash never starts a line
    return f"\u201c{words}\u201d" if quote.get("kind") == "quote" else words


def _quote_height(lines: list[str], size: int, quote: dict[str, str]) -> float:
    return len(lines) * size * 1.2 + (26 if quote.get("byline") else 0)


def _quote_lines(quote: dict[str, str], room: float, height: float, smallest: int, *,
                 largest: int = _LARGEST_QUOTE, cut: bool = False,
                 ) -> Optional[tuple[int, list[str]]]:
    """The largest setting of the quote that fits, or None."""
    face, words = _quote_face(quote), _quote_words(quote)
    for size in range(largest, smallest - 1, -1):
        lines = wrap(words, face(size), room)
        if (_quote_height(lines, size, quote) <= height
                and all(face(size).getlength(line) <= room + 1 for line in lines)):
            return size, lines
    if not cut:
        return None
    fits = max(1, int((height - 26) // (smallest * 1.2)))
    lines = wrap(words, face(smallest), room)[:fits]
    lines[-1] = lines[-1].rstrip(" ,;.\u201d") + "\u2026" + "\u201d" * (quote["kind"] == "quote")
    return smallest, lines


def _set_quote(sheet: Sheet, x: float, y: float, room: float, height: float,
               quote: dict[str, str], body: tuple[int, list[str]]) -> None:
    """Set it centred in its space, the opening mark hanging outside the column."""
    size, lines = body
    font = _quote_face(quote)(size)
    baseline = y + max(0, (height - _quote_height(lines, size, quote)) / 2) + size * 0.78
    for i, line in enumerate(lines):
        hang = font.getlength("\u201c") if i == 0 and line.startswith("\u201c") else 0
        sheet.text(x - hang, baseline + i * size * 1.2, line, font)
    if quote.get("byline"):
        foot = baseline + (len(lines) - 1) * size * 1.2 + size * 0.42 + 22
        byline = f"\u2014 {quote['byline']}"
        sheet.text(x + room, foot, byline, italic(_fit([byline], italic, (18, 16, 14), room)),
                   align="r")


# ── The strip ──────────────────────────────────────────────────────────


def _strip(sheet: Sheet, ha: dict, ctx: RenderContext,
           store: Optional[drawings.Drawings]) -> None:
    """The next days and the rooms we watch; when the house is silent, what the sky will do."""
    sheet.rule(LEFT, RIGHT, STRIP, 2)
    cells = _sky_cells(ctx, store) if ha.get("unavailable") else _house_cells(ha, ctx)
    if not cells:
        return
    wide, narrow = 168, 128
    widths = [wide if glyph else narrow for glyph, _, _ in cells]
    spare = (RIGHT - LEFT - sum(widths)) / len(cells)
    x = float(LEFT)
    for i, ((glyph, name, value), w) in enumerate(zip(cells, widths)):
        start, x = x + (12 if i else 0), x + w + spare
        end = x - (0 if i == len(cells) - 1 else 12)
        if i:
            sheet.rect(start - 12, STRIP + 9, start - 11, STRIP + 32)
        if glyph:
            sheet.text(start, STRIP + 28, glyph, fonts.icon_weather(20))
            start += 32
        sheet.text(start, STRIP + 29, name, italic(19))
        size = _fit([value], bold, (21, 19, 17, 15), end - start - width(name, italic(19)) - 6)
        sheet.text(end, STRIP + 29, value, bold(size), align="r")


def _house_cells(ha: dict, ctx: RenderContext) -> list[tuple[str, str, str]]:
    def degrees(value: Any) -> str:
        return "\u2014" if value is None else f"{round(value)}\u00b0"

    cells = []
    daily = ((ha.get("weather") or {}).get("forecast") or {}).get("daily") or []
    for slot in daily:
        day = forecast_day_date(slot.get("datetime"), ctx.zone)
        if day is None or day <= ctx.now_local.date() or slot.get("temperature") is None:
            continue
        low = slot.get("templow")
        reading = degrees(slot["temperature"]) + ("" if low is None else f"/{degrees(low)}")
        cells.append((_glyph(str(slot.get("condition") or "").lower()), f"{day:%a}", reading))
    temps, pool = ha.get("temps") or {}, ha.get("pool") or {}
    rooms = [("", "Nursery", degrees(temps.get("nursery"))),
             ("", "Primary", degrees(temps.get("primaryBedroom")))]
    water, goal = pool.get("current"), pool.get("target")
    if pool.get("heating") and water is not None and (goal is None or goal - water > 1):
        rooms[-1] = ("", "Pool", degrees(water))
    return [*cells[:3], *rooms]


def _sky_cells(ctx: RenderContext, store: Optional[drawings.Drawings],
               ) -> list[tuple[str, str, str]]:
    now, cells = ctx.now_local, []
    if store is not None:
        for rising, name in ((True, "Sunrise"), (False, "Sunset")):
            when, day = _crossing(now, store, rising=rising), ""
            if when is not None and when < now:
                when, day = _crossing(now + timedelta(days=1), store, rising=rising), " tomorrow"
            if when is not None:
                cells.append(("", name + day, fmt_clock(when)))
    days = 366 if now.year % 4 == 0 and (now.year % 100 or now.year % 400 == 0) else 365
    return [*cells, ("", "Day", f"{now.timetuple().tm_yday} of {days}")]


def _crossing(day: datetime, store: drawings.Drawings, *, rising: bool) -> Optional[datetime]:
    return horizon_crossing(day, store.latitude, store.longitude, rising=rising)


# ── The picture ────────────────────────────────────────────────────────


def _picture(sheet: Sheet, ha: dict, ctx: RenderContext, store: drawings.Drawings,
             machines: list[Machine], page: Optional[GreyPage] = None) -> bool:
    """Draw the picture and what is under it. False when a drawing it needs can't be read."""
    if ha.get("unavailable"):
        return _silent_house(sheet, ha, ctx, store)
    busy = [m for m in machines if m.claims_picture]
    rooms = [room for room in ROOMS if any(m.room == room for m in busy)]
    if not rooms:
        return _quiet_house(sheet, ha, ctx, store, machines, page)
    # A machine that no longer claims the picture still shows in a room that is out anyway.
    shown = {room: _in_order(m for m in machines if m.room == room) for room in rooms}
    if len(rooms) == 1:
        room, items = rooms[0], shown[rooms[0]]
        drawn = (_room(sheet, store, "sauna", "XL", PICTURE_X, PICTURE_Y, items)
                 if room == "sauna" else _pulled_out(sheet, ha, store, room, items))
        share = PICTURE_W / len(items)
        for i, item in enumerate(items):
            _row(sheet, item, PICTURE_X + 4 + i * share + (5 if i else 0), CAPTION,
                 share - 8 - (15 if len(items) > 1 else 0))
        return drawn
    if len(rooms) == 2:
        size, step, top, first, pitch, room_width = "M", 256, 34, 392, 31, 232
    else:
        size, step, top, first, pitch, room_width = "S", 167, 28, 340, 52, 150
    for i, room in enumerate(rooms):
        x = PICTURE_X + i * step
        if not _room(sheet, store, room, size, x, PICTURE_Y + top, shown[room]):
            return False
        for j, item in enumerate(shown[room]):
            _row(sheet, item, x + 4, first + j * pitch, room_width, stacked=size == "S")
    return True


def _in_order(machines) -> list[Machine]:
    order = [kind for kinds in ROOMS.values() for kind in kinds]
    return sorted(machines, key=lambda m: order.index(m.kind))


def _quiet_house(sheet: Sheet, ha: dict, ctx: RenderContext, store: drawings.Drawings,
                 waiting: list[Machine], page: Optional[GreyPage]) -> bool:
    sky = str((ha.get("weather") or {}).get("state") or "").lower()
    if page is not None:
        caption = _by_page(sheet, ctx, store, page)
    elif _after_dark(ctx, store):
        caption = _by_night(sheet, ha, ctx, store, sky)
    else:
        caption = _by_day(sheet, ha, ctx, store, sky,
                          sun_at(ctx.now_utc, store.latitude, store.longitude))
    if caption is None:
        return False
    if waiting:
        share = PICTURE_W / len(waiting)
        for i, item in enumerate(waiting):
            _row(sheet, item, PICTURE_X + 4 + i * share, CAPTION, share - 12)
    elif page is not None:
        _page_caption(sheet, page)
    else:
        sheet.text(PICTURE_X, CAPTION, caption, italic(19))
    return True


def _by_day(sheet: Sheet, ha: dict, ctx: RenderContext, store: drawings.Drawings, sky: str,
            sun: SunPosition) -> Optional[str]:
    """The house from above. With the sun out its shadow is the one falling now."""
    setting = _sun_time(ha, ctx, "nextSetting", "Sunset")
    shadow = store.shadow(sun) if sky in _CLEAR_SKY else None
    if shadow is not None:
        sheet.paste(shadow.picture, PICTURE_X, PICTURE_Y)
        if shadow.points:
            _hours(sheet, ctx, store, shadow)
            pointer = "roof" if shadow.side == "north" else "chimney"
            caption = f"The {pointer}\u2019s shadow points at the hour."
        else:
            caption = "Long shadows."
    else:
        weather = "rain" if sky in _RAIN else "snow" if sky in _SNOW else "plain"
        picture = store.mask(f"day-{weather}.png")
        if picture is None:
            return None
        sheet.paste(picture, PICTURE_X, PICTURE_Y)
        caption = "Too grey for a shadow." if sky not in _CLEAR_SKY else ""
    _frame(sheet)
    return f"{caption} {setting}".strip()


def _by_page(sheet: Sheet, ctx: RenderContext, store: drawings.Drawings, page: GreyPage) -> str:
    if page.cover is not None:
        (_sun_path if page.kind == "path" else _hidden_sun)(sheet, ctx, store, page)
        sheet.paste(page.cover, PICTURE_X, PICTURE_Y, PAPER)
    sheet.paste(page.ink, PICTURE_X, PICTURE_Y)
    _frame(sheet)
    return page.caption


def _page_caption(sheet: Sheet, page: GreyPage) -> None:
    """A clue on the left and its companion on the right, or a cartoon's caption in the middle."""
    caption, aside = _held(page.caption), _held(page.aside)
    if page.kind in ("cartoon", "field"):
        size = _fit([caption], italic, (22, 21, 20, 19, 18, 17, 16), PICTURE_W)
        sheet.text(PICTURE_X + PICTURE_W / 2, CAPTION + 1, caption, italic(size), align="m")
        return
    size = _fit([caption, aside], italic, (19, 18, 17, 16), PICTURE_W - 16)
    sheet.text(PICTURE_X, CAPTION, caption, italic(size))
    sheet.text(PICTURE_X + PICTURE_W, CAPTION, aside, italic(size), align="r")


def _hidden_sun(sheet: Sheet, ctx: RenderContext, store: drawings.Drawings,
                page: GreyPage) -> None:
    """The sun behind the grey, on today's path with a dot for each hour.

    The viewer looks south. The path fills the picture's width whatever the season; it climbs
    out of the cloud on the left and goes down behind the roof on the right.
    """
    midnight = ctx.now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    spots = {}
    for minute in range(0, 24 * 60, 12):
        sun = sun_at(midnight + timedelta(minutes=minute), store.latitude, store.longitude)
        if sun.elevation > 0:
            spots[minute] = sun
    now = sun_at(ctx.now_utc, store.latitude, store.longitude)
    east = min(s.azimuth for s in spots.values())
    west = max(s.azimuth for s in spots.values())
    noon = max(s.elevation for s in spots.values())

    def place(sun: SunPosition) -> Point:
        x = 34 + (PICTURE_W - 64) * (sun.azimuth - east) / (west - east)
        t = min(1.0, max(0.0, (x - 60) / 240))
        base = 190 - 82 * t * t * (3 - 2 * t)
        return x, base - (base - 47) * min(1.0, sun.elevation / noon)

    x0, y0 = place(now)
    numbered: list[Point] = []
    for minute, sun in sorted(spots.items(), key=lambda s: (s[0] % 60 != 0, s[0] != 720, s[0])):
        x, y = place(sun)
        if (math.dist((x, y), (x0, y0)) < 47 or math.dist((x, y), page.perch) < 32
                or minute % 60 == 0 and math.dist((x, y - 15), (x0, y0)) < 54):
            continue
        if minute % 60:
            if all(math.dist((x, y), other) > 7 for other in numbered):
                sheet.dot(PICTURE_X + x, PICTURE_Y + y, 1.1)
            continue
        sheet.dot(PICTURE_X + x, PICTURE_Y + y, 3.2)
        if all(math.dist((x, y), other) >= 24 for other in numbered):
            numbered.append((x, y))
            sheet.text(PICTURE_X + x, PICTURE_Y + y - 9, str((minute // 60 - 1) % 12 + 1),
                       bold(18), align="m")
    _sun(sheet, PICTURE_X + x0, PICTURE_Y + y0, 24)


def _sun(sheet: Sheet, x: float, y: float, r: float) -> None:
    for i in range(24):
        a, reach = math.pi * i / 12, r * (1.46 if i % 2 else 1.75)
        sheet.line([(x + 1.21 * r * math.cos(a), y + 1.21 * r * math.sin(a)),
                    (x + reach * math.cos(a), y + reach * math.sin(a))], 0.9)
    sheet.dot(x, y, r)
    sheet.dot(x, y, r - 2.4, PAPER)


SOLSTICES = {"June 21": 23.44, "Dec 21": -23.44}
_ACROSS, _UP = 1.9, 2.9  # pixels to a degree of bearing and of height


def _sun_path(sheet: Sheet, ctx: RenderContext, store: drawings.Drawings, page: GreyPage) -> None:
    """The sun on today's path, to scale, between the paths of the shortest and longest days.

    The viewer looks due south over the house, which is pasted in front afterwards.
    """
    midnight = ctx.now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    now = sun_at(ctx.now_utc, store.latitude, store.longitude)

    def place(azimuth: float, elevation: float) -> Point:
        return (PICTURE_X + PICTURE_W / 2 + (azimuth - 180) * _ACROSS,
                PICTURE_Y + page.horizon - elevation * _UP)

    def path(declination: float, step: float) -> list[Point]:
        turns = [i * step for i in range(-int(180 / step), int(180 / step) + 1)]
        spots = [place_sun(declination, turn, store.latitude) for turn in turns]
        return [place(*spot) for spot in spots if spot[1] >= 0]

    today = path(now.declination, 1)
    names: list[tuple[float, str, Font]] = [
        (end[0], fmt_clock(when, tz=ctx.zone).split(" ")[0], bold(18))
        for end, rising in ((today[0], True), (today[-1], False))
        if (when := horizon_crossing(midnight, store.latitude, store.longitude, rising=rising))]
    for name, declination in SOLSTICES.items():
        if abs(declination - now.declination) < 2.5:
            continue  # today's path is as good as this one
        other = path(declination, 0.25)
        spot = other[0]
        for point in other:
            if math.dist(point, spot) >= 6:
                spot = point
                sheet.dot(*point, 1.1)
        names.append((other[-1][0], name, italic(17)))
    sheet.line(today, 2.0)
    sheet.rect(PICTURE_X, PICTURE_Y + page.horizon, PICTURE_X + PICTURE_W,
               PICTURE_Y + page.horizon + 2)
    taken: list[tuple[float, float]] = []
    for x, words, font in names:  # today's times come first, so a date gives way to them
        half = width(words, font) / 2
        x = min(max(x, PICTURE_X + 8 + half), PICTURE_X + PICTURE_W - 8 - half)
        if all(x + half + 6 < a or x - half - 6 > b for a, b in taken):
            taken.append((x - half, x + half))
            sheet.text(x, PICTURE_Y + page.horizon + 20, words, font, align="m")

    here, numbered = place(now.azimuth, now.elevation), []
    for hour in sorted(range(24), key=lambda h: (h != 12, h)):
        sun = sun_at(midnight + timedelta(hours=hour), store.latitude, store.longitude)
        x, y = place(sun.azimuth, sun.elevation)
        if sun.elevation < 1 or math.dist((x, y), here) < 33:
            continue
        sheet.dot(x, y, 3.2)
        # The number stands off the path on its outer side.
        near = place_sun(sun.declination, sun.hour_angle + 0.5, store.latitude)
        ahead = place(*near)
        run = math.dist((x, y), ahead)
        nx, ny = x + 16 * (ahead[1] - y) / run, y - 14 * (ahead[0] - x) / run + 6
        box = tuple(int(v) for v in (nx - 10 - PICTURE_X, ny - 15 - PICTURE_Y,
                                     nx + 10 - PICTURE_X, ny + 2 - PICTURE_Y))
        if (sun.elevation > 4 and page.cover.crop(box).getbbox() is None
                and math.dist((nx, ny - 7), here) > 36
                and all(math.dist((nx, ny), other) >= 21 for other in numbered)):
            numbered.append((nx, ny))
            sheet.dot(nx, ny - 6, 10, PAPER)  # clear of another day's path
            sheet.text(nx, ny, str((hour - 1) % 12 + 1), bold(18), align="m")
    _sun(sheet, *here, 17)


def _hours(sheet: Sheet, ctx: RenderContext, store: drawings.Drawings,
           shadow: drawings.Shadow) -> None:
    """Mark where the shadow's tip falls at each hour today that this view can show."""
    view, body = store.views[shadow.side], store.mask(f"{shadow.side}-body.png")
    midnight = ctx.now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    font, numbered = bold(20), []
    # Seen from the north the hours run across the lawn, from the east they come down it.
    dx, dy, apart = (0, 21, 27) if shadow.side == "north" else (15, 7, 21)
    for hour in sorted(range(5, 21), key=lambda h: (h != 12, h)):  # noon gets its number first
        sun = sun_at(midnight + timedelta(hours=hour), store.latitude, store.longitude)
        if sun.elevation < drawings.LOWEST_SUN:
            continue
        if ("east" if store.turns_east(sun) else "north") != shadow.side:
            continue
        x, y = view.shadow_tip(sun.azimuth, sun.elevation)
        if not (12 < x < PICTURE_W - 12 and 4 < y < PICTURE_H - 25):
            continue
        if body is not None and body.getpixel((int(x), int(y))):
            continue  # behind the house
        sheet.dot(PICTURE_X + x, PICTURE_Y + y, 3.5, _against(shadow.picture, x, y, 4))
        if all(math.dist((x, y), other) >= apart for other in numbered):
            numbered.append((x, y))
            _number(sheet, shadow.picture, x + dx, y + dy, str((hour - 1) % 12 + 1), font)


def _against(picture: Image.Image, x: float, y: float, reach: int) -> int:
    """Paper on a mostly dark patch of the picture, ink on a mostly light one."""
    patch = picture.crop((int(x) - reach, int(y) - reach, int(x) + reach, int(y) + reach))
    return PAPER if sum(patch.convert("L").histogram()[128:]) * 2 > reach * reach * 4 else INK


def _number(sheet: Sheet, picture: Image.Image, x: float, y: float, words: str,
            font: Font) -> None:
    ink = _against(picture, x, y - 7, 9)
    for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (-1, -1), (1, 1), (-1, 1), (1, -1)):
        sheet.text(PICTURE_X + x + dx, PICTURE_Y + y + dy, words, font, ink=1 - ink, align="m")
    sheet.text(PICTURE_X + x, PICTURE_Y + y, words, font, ink=ink, align="m")


def _by_night(sheet: Sheet, ha: dict, ctx: RenderContext, store: drawings.Drawings,
              sky: str) -> Optional[str]:
    """A dark page where only rooms with a light on are drawn, under the real moon."""
    lit = ha.get("litRooms")
    windows = store.picked("night", lit or [])
    if windows is None:
        return None
    sheet.rect(PICTURE_X, PICTURE_Y, PICTURE_X + PICTURE_W, PICTURE_Y + PICTURE_H)
    weather = "rain" if sky in _RAIN else "snow" if sky in _SNOW else ""
    falling = store.mask(f"night-{weather}.png") if weather else None
    if falling is not None:
        sheet.paste(falling, PICTURE_X, PICTURE_Y, PAPER)
    sheet.paste(windows, PICTURE_X, PICTURE_Y, PAPER)
    moon = moon_at(ctx.now_utc, store.latitude, store.longitude)
    if sky in _CLEAR_SKY and moon.elevation > 0 and moon.lit > 0.02:
        _moon(sheet, PICTURE_X + 70, PICTURE_Y + 64, 30, moon)

    rising = _sun_time(ha, ctx, "nextRising", "Sunrise")
    if lit is None:
        return rising
    if not lit:
        return f"Every light is off. {rising}".strip()
    count = _COUNTS[len(lit)] if len(lit) < len(_COUNTS) else str(len(lit))
    return f"Lights on in {count} room{'s' if len(lit) != 1 else ''}. {rising}".strip()


def _moon(sheet: Sheet, x: float, y: float, r: float, moon: MoonPosition) -> None:
    """The lit part of the disc: its bright edge out, the shadow's edge back."""
    side = 1 if moon.waxing else -1
    turn = 1 - 2 * moon.lit  # 1 at new, 0 at a half, -1 at full
    arc = [math.pi * i / 40 for i in range(41)]
    edge = [(x + side * r * math.sin(a), y - r * math.cos(a)) for a in arc]
    edge += [(x + side * r * turn * math.sin(a), y - r * math.cos(a)) for a in reversed(arc)]
    sheet.shape(edge, PAPER)


def _sun_time(ha: dict, ctx: RenderContext, key: str, name: str) -> str:
    when = parse_iso((ha.get("sun") or {}).get(key))
    return "" if when is None else f"{name} {fmt_clock(when, tz=ctx.zone).split(' ')[0]}."


def _frame(sheet: Sheet) -> None:
    x0, y0, x1, y1 = PICTURE_X, PICTURE_Y, PICTURE_X + PICTURE_W, PICTURE_Y + PICTURE_H
    for box in ((x0, y0, x1, y0 + 2), (x0, y1 - 2, x1, y1), (x0, y0, x0 + 2, y1),
                (x1 - 2, y0, x1, y1)):
        sheet.rect(*box)


def _silent_house(sheet: Sheet, ha: dict, ctx: RenderContext, store: drawings.Drawings) -> bool:
    """Home Assistant isn't answering, so the house is only an outline."""
    picture = store.mask("gone.png")
    if picture is None:
        return False
    sheet.paste(picture, PICTURE_X, PICTURE_Y)
    sheet.text(PICTURE_X, CAPTION, _last_heard(ha, ctx), italic(19))
    return True


def _last_heard(ha: dict, ctx: RenderContext) -> str:
    when = parse_iso(ha.get("lastHeard"))
    if when is None:
        return ""
    when = when.astimezone(ctx.zone)
    if when.date() == ctx.now_local.date():
        return f"Last heard from at {fmt_clock(when)}."
    return f"Last heard from on {when:%A, %B} {when.day}."


# ── Rooms and machines ─────────────────────────────────────────────────


def _pulled_out(sheet: Sheet, ha: dict, store: drawings.Drawings, room: str,
                items: list[Machine]) -> bool:
    """One busy room, slid out of the house along its own sight lines."""
    house, dark = f"house-{room}", _is_dark(ha)
    walls = store.mask(f"{house}-{'night' if dark else 'day'}.png")
    windows = store.picked(house, ha.get("litRooms") or []) if dark else None
    if walls is None or (dark and windows is None):
        return False
    sheet.paste(walls, PICTURE_X, PICTURE_Y)
    if windows is not None:
        sheet.paste(ImageChops.logical_and(windows, walls), PICTURE_X, PICTURE_Y, PAPER)

    x, y = PICTURE_X, PICTURE_Y + 58
    corner = {key.removeprefix("box-"): (x + p[0], y + p[1])
              for key, p in store.marks(f"{room}-L").items() if key.startswith("box-")}
    gap = [(PICTURE_X + p[0], PICTURE_Y + p[1]) for p in store.gaps[room]]
    sheet.shape(gap, PAPER)
    sheet.line([*gap, gap[0]], 1.4)
    sheet.cross([(a, corner[key]) for a, key in zip(gap, ("000", "100", "101", "001"))], 1)
    sheet.shape([corner[key] for key in ("000", "100", "110", "111", "011", "001")], PAPER)
    drawn = _room(sheet, store, room, "L", x, y, items)
    for a, b in (("000", "001"), ("001", "101"), ("101", "100"), ("001", "011"), ("101", "111")):
        sheet.draw.line([corner[a], corner[b]], fill=INK)
    return drawn


def _room(sheet: Sheet, store: drawings.Drawings, room: str, size: str, x: float, y: float,
          items: list[Machine]) -> bool:
    """A room with every machine in it wearing its own state."""
    name = f"{room}-{size}"
    picture = store.mask(f"{name}.png")
    if picture is None:
        return False
    sheet.paste(picture, x, y)
    marks = {key: (x + p[0], y + p[1]) for key, p in store.marks(name).items()}
    present = {m.kind: m for m in items}
    for kind in ROOMS[room]:
        face = [marks[f"{kind}-{part}"] for part in "cru"]
        machine = present.get(kind)
        if machine is not None and machine.state != LOST:
            glass = store.picked(name, {kind})
            if glass is not None:
                sheet.paste(glass, x, y)
        _face(sheet, kind, face, machine)
    ready = present.get("sauna")
    if ready is not None and ready.state == NEEDS:
        _steam(sheet, marks["roof"], {"S": 0.55, "M": 0.8, "XL": 1.15}[size])
    return True


def _ring(face: list[Point], share: float, turn: float = 360) -> list[Point]:
    """Points round a circle drawn on a machine's front, clockwise from its top."""
    c, r, u = face
    points = []
    for i in range(65):
        a = math.radians(turn * i / 64)
        points.append(tuple(c[k] + share * ((r[k] - c[k]) * math.sin(a)
                                            + (u[k] - c[k]) * math.cos(a)) for k in (0, 1)))
    return points


def _face(sheet: Sheet, kind: str, face: list[Point], machine: Optional[Machine]) -> None:
    """Dark glass with a light reading when it is on; clear glass when it isn't."""
    (x, y), r = face[0], math.dist(face[0], face[2])
    if machine is None:
        if kind in ("washer", "dryer"):
            for a in (-0.16, 0.16):  # a glint
                sheet.line([(x + r * (a + 0.22), y - r * 0.42), (x + r * (a - 0.2), y + r * 0.42)],
                           1.5)
        return
    if machine.state == LOST:
        ink = INK
    else:
        ink = PAPER
        if kind != "dishwasher":
            sheet.shape(_ring(face, 0.97 if kind != "sauna" else 0.92))
    if machine.face == front_states.TICK:
        sheet.line([(x - r * 0.36, y + r * 0.02), (x - r * 0.08, y + r * 0.32),
                    (x + r * 0.42, y - r * 0.3)], max(3, r * 0.15), ink)
        return
    if machine.face == front_states.PAUSED:
        for side in (-0.2, 0.2):
            sheet.rect(x + r * (side - 0.1), y - r * 0.36, x + r * (side + 0.1), y + r * 0.36, ink)
        return
    # Hours and minutes need the whole face, so a long cycle goes without its ring.
    ringed = (machine.progress is not None and kind != "sauna" and machine.state == ON
              and len(machine.face) <= 3)
    room = r * (1.16 if ringed else 1.62)
    size = _fit([machine.face], bold, range(round(r * 1.1), 7, -1), room)
    # A degree sign hangs past the figures, so centre the figures and not the pair.
    hang = width("\u00b0", bold(size)) * 0.35 if machine.face.endswith("\u00b0") else 0
    sheet.text(x + hang, y + size * 0.34, machine.face, bold(size), ink=ink, align="m")
    if ringed:
        turn = 3.6 * min(100, max(4, machine.progress))
        sheet.line(_ring(face, 0.81, turn), max(2.2, r * 0.125), ink)


def _steam(sheet: Sheet, at: Point, scale: float) -> None:
    for dx in (-26, 0, 26):
        wisp = [(at[0] + dx * scale + 5 * scale * math.sin(q / 3.2),
                 at[1] - 6 * scale - q * 1.9 * scale) for q in range(16)]
        sheet.line(wisp, 5.5 * scale, PAPER)
        sheet.line(wisp, 3 * scale)


def _row(sheet: Sheet, machine: Machine, x: float, y: float, room: float, *,
         stacked: bool = False) -> None:
    """A machine in words: what, how, when. White on black means someone is wanted."""
    size, small = (19, 17) if stacked else (21, 18)
    ink = INK
    if machine.state == NEEDS:
        ink = PAPER
        sheet.rect(x - 4, y - size * 0.95, x + room + 4, y + size * (1.24 if stacked else 0.32))
    name, when = NAMES[machine.kind], machine.when
    if machine.state == NEXT and not stacked and (
            width(name, bold(size)) + width(when, bold(size))
            + width(machine.line, italic(small)) + 30 > room):
        when = ""  # what it is waiting for matters more than since when
    lead = {ON: "by", WAITING: "at"}.get(machine.state, "since") if when else ""
    if stacked and machine.state != ON:
        lead = ""
    used = width(name, bold(size)) + width(when, bold(size)) + 8
    if lead and used + width(lead, italic(small)) + 5 > room:
        lead = ""
    sheet.text(x, y, name, bold(size), ink=ink)
    sheet.text(x + room, y, when, bold(size), ink=ink, align="r")
    if lead:
        sheet.text(x + room - width(when, bold(size)) - 5, y, lead, italic(small), ink=ink,
                   align="r")
        used += width(lead, italic(small)) + 5
    if stacked:
        sheet.text(x, y + size * 0.98, machine.line, italic(small), ink=ink)
    elif used + width(machine.line, italic(small)) + 9 <= room:
        sheet.text(x + width(name, bold(size)) + 9, y, machine.line, italic(small), ink=ink)


# ── Without a picture ──────────────────────────────────────────────────


def _without_picture(sheet: Sheet, headline: tuple[str, str, str], quote: dict[str, str],
                     machines: list[Machine]) -> None:
    """The headline where the picture would be, the machines under it, the quote beside it."""
    upright, slanted, deck = (_held(part) for part in headline)
    shown = machines[:4]
    foot = CAPTION - 34 * len(shown) - (16 if shown else 0)
    for size in (76, 68, 60, 54, 48, 42, 36, 32):
        lines = headline_lines(upright, slanted, size, PICTURE_W)
        under = [line for line in wrap(deck, italic(24), PICTURE_W) if line]
        if len(lines) * size * 1.05 + 30 * len(under) + 12 <= foot - COLUMN_TOP:
            break
    y = COLUMN_TOP + size * 0.76
    for line in lines:
        for offset, word, font in line:
            sheet.text(PICTURE_X + offset, y, word, font)
        y += size * 1.05
    y += 24 - size * 0.62
    for line in under:
        sheet.text(PICTURE_X, y, line, italic(24))
        y += 30
    if shown:
        sheet.rule(PICTURE_X, PICTURE_X + PICTURE_W, foot)
    for i, machine in enumerate(shown):
        _row(sheet, machine, PICTURE_X + 4, foot + 32 + i * 34, PICTURE_W - 8)
    sheet.rect(COLUMN_X - 20, COLUMN_TOP - 4, COLUMN_X - 19, COLUMN_FOOT)
    room, height = COLUMN_W - 8, COLUMN_FOOT - COLUMN_TOP
    body = _quote_lines(quote, room, height, 15, largest=34, cut=True)
    _set_quote(sheet, COLUMN_X + 8, COLUMN_TOP, room, height, quote, body)
