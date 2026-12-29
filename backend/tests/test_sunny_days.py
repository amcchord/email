"""The pages that take turns with the house's shadow on a quiet sunny day.

The pages here are invented. To run the checks on the real ones as well, name the drawings
folder in ``EINK_TEST_DRAWINGS``.
"""
from __future__ import annotations

import copy
import json
import math
import os
import shutil
from datetime import datetime, timedelta

import pytest

from backend.services.eink.pillow import drawings, front_page, sunny_days
from backend.services.eink.pillow.palette import get_palette
from backend.services.eink.pillow.render_ctx import build_render_context
from backend.services.eink.sky_position import sun_at
from backend.tests import front_page_drawings
from backend.tests.front_page_house import ZONE, House

REAL = os.environ.get("EINK_TEST_DRAWINGS", "")
if REAL and not os.path.exists(os.path.join(REAL, drawings.SUNNY_PAGES)):
    REAL = ""
NOON = datetime(2027, 1, 12, 12, 0, tzinfo=ZONE)
QUARTER = timedelta(minutes=15)
needs_real = pytest.mark.skipif(not REAL, reason="EINK_TEST_DRAWINGS names no sunny pages")


@pytest.fixture(scope="session")
def pristine(tmp_path_factory):
    return front_page_drawings.add_sunny(front_page_drawings.add_grey(
        front_page_drawings.make(tmp_path_factory.mktemp("sunny") / "drawings")))


@pytest.fixture
def folder(tmp_path, pristine):
    """A folder to damage at will."""
    return shutil.copytree(pristine, tmp_path / "drawings", copy_function=os.link)


@pytest.fixture
def words(monkeypatch):
    seen, text = [], front_page.Sheet.text

    def record(self, x, y, run, font, **kw):
        seen.append(run)
        return text(self, x, y, run, font, **kw)

    monkeypatch.setattr(front_page.Sheet, "text", record)
    return seen


def _context(shape: dict):
    return build_render_context(shape, get_palette("front_page", "bw"),
                                tz_name="America/New_York")


def _choose(folder, when: datetime, sky: str = "sunny", outside: float = 41, **kw):
    shape = House(when, sky=sky, outside=outside).shape()
    return sunny_days.choose(shape, _context(shape), drawings.load(str(folder)), **kw)


def _set(folder, house: House) -> front_page.Sheet:
    shape = house.shape()
    return front_page.set_page(shape, _context(shape), drawings.load(str(folder)))


def _kind(folder, when: datetime, **kw) -> str:
    page = _choose(folder, when, **kw)
    return page.kind if page else "shadow"


def _rewrite(folder, change) -> None:
    book = copy.deepcopy(front_page_drawings.SUNNY_BOOK)
    change({page["kind"]: page for page in book["pages"]})
    path = folder / drawings.SUNNY_PAGES
    path.unlink()  # a link to the pristine copy
    path.write_text(json.dumps(book))
    os.utime(path, ns=(1, 1))


def _of_kind(folder, kind: str, start: datetime = NOON, hours: int = 4, **kw):
    found = [(start + QUARTER * i, _choose(folder, start + QUARTER * i, **kw)) for i in range(4 * hours)]
    return [(when, page) for when, page in found if page and page.kind == kind]


# ── Whose turn it is ───────────────────────────────────────────────────


def test_every_hour_has_the_shadow_and_the_three_pages(folder):
    kinds = [_kind(folder, NOON.replace(hour=9) + QUARTER * i) for i in range(24)]
    for hour in range(6):
        assert sorted(kinds[4 * hour:4 * hour + 4]) == ["field", "path", "shadow", "spot"]
    assert all(a != b for a, b in zip(kinds, kinds[1:]))
    assert len({kinds.index("shadow", 4 * hour) % 4 for hour in range(4)}) > 1, "tied to the hour"
    assert _kind(folder, NOON.replace(hour=9, minute=14)) == kinds[0]


@pytest.mark.parametrize("sky, shown", [
    ("sunny", True), ("partlycloudy", True), ("windy", True), ("clear", True), ("cloudy", False),
    ("rainy", False), ("snowy", False), ("fog", False), ("", False), ("unknown", False)])
def test_only_a_sky_with_the_sun_in_it_brings_them_out(folder, sky, shown):
    assert any(_choose(folder, NOON + QUARTER * i, sky) for i in range(4)) is shown


def test_the_shadow_keeps_its_own_page(folder, words):
    when = next(NOON + QUARTER * i for i in range(4) if _kind(folder, NOON + QUARTER * i) == "shadow")
    _set(folder, House(when, sky="sunny"))
    assert any(w.endswith("\u2019s shadow points at the hour. Sunset 4:33.") for w in words)


def test_they_wait_for_daylight_and_for_the_machines(folder, words):
    for i in range(4):
        _set(folder, House(NOON.replace(hour=20) + QUARTER * i, sky="sunny"))
        _set(folder, House(NOON + QUARTER * i, sky="sunny").washing())
    assert not {"Bright", "Best", "The way", "Warm"} & set(" ".join(words).split("  "))
    assert not any("daylight" in w or w.startswith(("Here until", "\u201cLine")) for w in words)


def test_a_waiting_wash_keeps_its_line_and_the_captioned_scene_steps_aside(folder, words):
    kinds = {_kind(folder, NOON + QUARTER * i, captioned=False) for i in range(6)}
    assert kinds == {"shadow", "spot", "path"}
    for i in range(6):
        words.clear()
        _set(folder, House(NOON + QUARTER * i, sky="sunny").washed(200))
        assert "Washer" in words and "since" in words
        assert not any(w.startswith(("Here until", "\u201cLine")) for w in words)


# ── The captioned scenes ───────────────────────────────────────────────


def test_no_scene_comes_back_until_all_have_been(folder):
    morning = NOON.replace(hour=8)
    shown = [page.ink.tobytes() for _, page in _of_kind(folder, "field", morning, hours=8)]
    assert len(shown) == 8 and len(set(shown)) == 8


def test_a_picture_stays_for_its_whole_quarter_of_an_hour(folder):
    for i in range(32):
        when = NOON.replace(hour=8) + QUARTER * i
        pages = [_choose(folder, when + timedelta(minutes=m)) for m in (0, 4, 10, 14)]
        assert len({page and page.ink.tobytes() for page in pages}) == 1, when


def test_a_scene_waits_for_its_light_and_its_season(folder):
    def where(start):
        return {page.headline[2] for d in range(12) for _, page in
                _of_kind(folder, "field", start + timedelta(days=d), hours=3)}

    dawn, pond = "From the cat, outside.", "From the cat, in the pond."
    assert dawn in where(NOON.replace(hour=8)) and dawn not in where(NOON)
    assert pond in where(datetime(2027, 7, 5, 5, tzinfo=ZONE)) and pond not in where(NOON)


def test_summer_starts_out_of_doors(folder):
    sunrise = datetime(2027, 7, 5, 5, 30, tzinfo=ZONE)
    first = [page.headline[2] for _, page in _of_kind(folder, "field", sunrise, hours=3)][:2]
    assert sorted(first) == ["From the cat, in the pond.", "From the cat, outside."]


def test_what_it_says_goes_with_the_weather_and_the_place(folder):
    def said(outside):
        pages = [page for d in range(6) for _, page in
                 _of_kind(folder, "field", NOON.replace(hour=8) + timedelta(days=d), hours=6, outside=outside)]
        return pages, {p.caption for p in pages}, {p.headline[1] for p in pages}

    pages, captions, heads = said(outside=70)
    assert not any("Cold" in c for c in captions) and " and cold." not in heads
    assert all(p.headline[1] != (" in." if p.headline[2].endswith("outside.") else " out.") for p in pages)
    _, captions, heads = said(outside=20)
    assert any("Cold" in c for c in captions) and " and cold." in heads
    _, captions, _ = said(outside=None)
    assert not any("Cold" in c for c in captions), "no reading isn't a cold one"


# ── Where the sun is ───────────────────────────────────────────────────


def test_it_says_how_long_the_sun_stays_and_where_it_goes_next(folder):
    # The den has sun until step 2, so it goes at hour angle 12.5, fifty minutes past solar noon.
    pages = [(when, page) for when, page in _of_kind(folder, "spot", NOON.replace(hour=9), hours=3)]
    assert len(pages) == 3
    noon = NOON - timedelta(minutes=4 * sun_at(NOON, front_page_drawings.LATITUDE,
                                               front_page_drawings.LONGITUDE).hour_angle)
    gone = noon + timedelta(minutes=50)
    for _, page in pages:
        clock = page.caption.removeprefix("Here until ").removesuffix(".")
        hour, minute = map(int, clock.split(":"))
        assert minute % 10 == 0
        wait = datetime(2027, 1, 12, hour % 12 + 12, minute, tzinfo=ZONE) - gone
        assert timedelta(0) <= wait < timedelta(minutes=10)
        assert page.aside == "Then the attic."
        assert page.headline[2] in {"The sun is in the den.", "It has found the den."}


def test_the_last_sun_of_the_day_says_so(folder):
    _, page = _of_kind(folder, "spot", NOON.replace(hour=14), hours=1)[0]
    assert (page.caption, page.aside) == ("The last of it.", "Sunset 4:33.")


def test_it_visits_the_rooms_in_turn(folder):
    start = NOON.replace(hour=11, minute=45)  # both rooms have sun for the next hour or so
    rooms = [page.headline[2].split(" ")[-1] for _, page in _of_kind(folder, "spot", start, hours=1)]
    rooms += [page.headline[2].split(" ")[-1] for _, page in
              _of_kind(folder, "spot", start + timedelta(hours=1), hours=2)]
    assert "attic." in rooms


def test_an_hour_with_no_sun_indoors_gives_its_turn_away(folder):
    _rewrite(folder, lambda pages: pages["spot"].update(suns={}))
    kinds = [_kind(folder, NOON + QUARTER * i) for i in range(4)]
    assert "spot" not in kinds and len(kinds) == 4


# ── The sun's path ─────────────────────────────────────────────────────


@pytest.mark.parametrize("month, day", [(1, 12), (3, 20), (5, 1), (6, 21), (9, 9), (12, 21)])
def test_the_sun_stays_in_the_picture_and_crosses_it(folder, month, day, monkeypatch):
    spots = []
    monkeypatch.setattr(front_page, "_sun", lambda sheet, x, y, r: spots.append((x, y, r)))
    start = datetime(2027, month, day, 8, tzinfo=ZONE)
    times = [when for when, _ in _of_kind(folder, "path", start, hours=8)]
    for when in times:
        _set(folder, House(when, sky="sunny"))
    assert len(spots) == len(times) >= 8  # it takes the turns of a page that can't be set
    assert [x for x, _, _ in spots] == sorted(x for x, _, _ in spots)
    left, top = front_page.PICTURE_X, front_page.PICTURE_Y
    for x, y, r in spots:
        assert left + 1.75 * r < x < left + 496 - 1.75 * r and top + 1.75 * r < y < top + 262


def test_the_path_reports_true_figures(folder):
    said = {}
    for when, page in _of_kind(folder, "path", NOON.replace(hour=9), hours=6):
        said[page.caption] = (when, page.aside)
    heights = {c: v for c, v in said.items() if c.startswith("Up ")}
    lengths = {c: v for c, v in said.items() if "daylight" in c}
    shadows = {c: v for c, v in said.items() if "hadow" in c}
    assert heights and lengths and shadows
    for caption, (when, aside) in heights.items():
        sun = sun_at(when, front_page_drawings.LATITUDE, front_page_drawings.LONGITUDE)
        assert caption == f"Up {round(sun.elevation)}\u00b0."
        tense = "Peaked" if sun.hour_angle > 0 else "Peaks"
        assert aside in (f"{tense} at 11:52.", f"{tense} at 11:53.")  # it is half past the minute
    assert set(lengths) == {"9 hours 21 minutes of daylight."}
    assert {aside for _, aside in lengths.values()} == {"A minute more."}
    for caption, (when, _) in shadows.items():
        sun = sun_at(when, front_page_drawings.LATITUDE, front_page_drawings.LONGITUDE)
        assert caption == f"Shadow {1 / math.tan(math.radians(sun.elevation)):.1f} times you."


# ── When something is wrong with the folder ────────────────────────────


def test_an_unreadable_picture_gives_its_turn_to_the_next_page(folder):
    when = _of_kind(folder, "path")[0][0]
    (folder / "sunny" / "path-roof-ink.png").unlink()
    os.utime(folder / drawings.MANIFEST, ns=(1, 1))
    assert _kind(folder, when) != "path"


@pytest.mark.parametrize("contents", ["", "[]", "{}", '{"version": 99}', '{"version": 1}',
                                      '{"version": 1, "minutes": 0, "pages": []}',
                                      '{"version": 1, "minutes": 15, "pages": []}',
                                      '{"version": 1, "minutes": 15, "pages": [{"kind": "crossword"}]}'])
def test_pages_that_cannot_be_read_leave_the_shadow(folder, words, contents):
    path = folder / drawings.SUNNY_PAGES
    path.unlink()
    path.write_text(contents)
    os.utime(path, ns=(1, 1))
    for i in range(4):
        words.clear()
        _set(folder, House(NOON + QUARTER * i, sky="sunny"))
        assert any("shadow" in w for w in words)


def test_a_folder_without_sunny_pages_is_as_it_was(tmp_path, words):
    folder = front_page_drawings.make(tmp_path / "older")
    assert drawings.load(str(folder)).sunny is None
    for i in range(4):
        words.clear()
        _set(folder, House(NOON + QUARTER * i, sky="sunny"))
        assert any("shadow" in w for w in words)


def test_new_words_are_noticed_without_a_restart(folder):
    when, _ = _of_kind(folder, "spot", NOON.replace(hour=14), hours=1)[0]
    _rewrite(folder, lambda pages: pages["spot"].update(last="New words."))
    assert _choose(folder, when).caption == "New words."


# ── The real pages ─────────────────────────────────────────────────────


@needs_real
@pytest.mark.parametrize("month", [1, 3, 5, 6, 8, 10, 12])
def test_no_picture_comes_twice_in_a_day(month):
    store = drawings.load(REAL)
    for day in range(10, 15):
        seen, turns = [], 0
        for i in range(96):
            when = datetime(2027, month, day, 0, 5, tzinfo=ZONE) + QUARTER * i
            if sun_at(when, store.latitude, store.longitude).elevation >= drawings.LOWEST_SUN:
                turns += 1
                page = _choose(REAL, when)
                if page and page.kind != "path":  # its sun has moved, whoever is on the roof
                    seen.append(page.ink.tobytes())
        assert turns > 30 and len(seen) >= turns // 2 - 2
        assert len(set(seen)) == len(seen), f"{day}/{month}"


@needs_real
def test_a_summer_day_is_mostly_out_of_doors():
    out = {s["where"]: bool(s.get("out")) for s in drawings.load(REAL).sunny["pages"][1]["scenes"]}
    for month, least, most in ((7, 0.5, 0.8), (1, 0.0, 0.6)):
        seen = [page.headline[2] for d in range(5) for _, page in
                _of_kind(REAL, "field", datetime(2027, month, 5 + d, 8, tzinfo=ZONE), hours=8)]
        share = sum(any(deck.endswith(f"{where}.") and here for where, here in out.items())
                    for deck in seen) / len(seen)
        assert least <= share <= most, (month, share)


@needs_real
def test_every_page_has_its_pictures():
    store = drawings.load(REAL)
    book = {page["kind"]: page for page in store.sunny["pages"]}
    names = [f"{s['picture']}-{part}" for s in book["field"]["scenes"] for part in s["parts"]]
    names += [spot[0] for sun in book["spot"]["suns"].values() for spot in sun["spots"]]
    names += [f"{p}-{part}" for p in book["path"]["pictures"] for part in ("ink", "cover")]
    for name in names:
        assert drawings.Drawings.mask.__wrapped__(store, f"sunny/{name}.png").size == drawings.PICTURE_SIZE
    rooms = {room for sun in book["spot"]["suns"].values() for room in (*sun["light"], *(s[1] for s in sun["spots"]))}
    assert rooms <= set(store.sunny["rooms"])
    for scene in book["field"]["scenes"]:
        assert any(not set(line) - {"text"} for line in scene["lines"]), scene["picture"]


@needs_real
def test_every_word_fits():
    store = drawings.load(REAL)
    book, rooms = {page["kind"]: page for page in store.sunny["pages"]}, store.sunny["rooms"]
    room, face = front_page.PICTURE_W, front_page.italic
    for scene in book["field"]["scenes"]:
        for line in scene["lines"]:
            assert face(16).getlength(f"\u201c{line['text']}\u201d") <= room, line
    longest = max((name for name, _ in rooms.values()), key=face(16).getlength)
    for caption, aside in book["spot"]["captions"]:
        assert face(16).getlength(caption.format(until="12:50") + aside.format(next=longest)) <= room - 16
    path = book["path"]
    facts = {"length": "15 hours 17 minutes", "change": path["change"][2].format(minutes="3 minutes"),
             "height": 71, "peak": path["peak"][1].format(noon="12:50"), "sunset": "Sunset 8:25.",
             "shade": max((s.format(times="19.1") for s in path["shade"]), key=len)}
    for pair in path["captions"]:
        assert face(16).getlength("".join(part.format(**facts) for part in pair)) <= room - 16

    where = max((s["where"] for s in book["field"]["scenes"]), key=face(16).getlength)
    own = [quote for page in book.values() for quote in page.get("quotes", ())]
    own.append({"text": "The longest line the hourly quote may ever be runs to one hundred and "
                        "eighty characters, which is about this long, and it has to sit "
                        "comfortably beside the longest headline.", "byline": "A Rather Long Name"})
    for page in book.values():
        for head in page.get("heads", ()):
            deck = head.get("deck") or page["deck"]
            decks = {deck.format(where=where, room=name, there=there) for name, there in rooms.values()}
            for quote in own:
                for deck in decks:
                    line = {"kind": "quote", "text": quote["text"], "byline": quote["byline"]}
                    upright, slanted = head["head"]
                    set_as = front_page._column(front_page.Sheet(), (upright, f" {slanted}", deck), line)
                    assert set_as["quote"] >= 15 and set_as["headline"] >= 30, (head, deck, quote)


@pytest.mark.parametrize("source", ["stand-ins", "real"])
def test_nothing_leaves_its_place_all_day_in_any_season(folder, source):
    if source == "real" and not REAL:
        pytest.skip("EINK_TEST_DRAWINGS names no sunny pages")
    folder = REAL if source == "real" else folder
    for month in (1, 5, 6, 9, 12):
        for i in range(48):
            when = datetime(2027, month, 9 + i % 7, 7, 10, tzinfo=ZONE) + QUARTER * i
            ink = _set(folder, House(when, sky="sunny")).ink
            for box in ((0, 102, 800, 106), (20, 436, 780, 439), (0, 104, 6, 438),
                        (784, 104, 800, 438), (522, 104, 531, 438)):
                assert ink.crop(box).getbbox() is None, (when, box)
