"""The pages that take turns on a quiet grey day.

The pages here are invented. To run the layout checks on the real ones as well, name the
drawings folder in ``EINK_TEST_DRAWINGS``.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
from datetime import datetime, timedelta

import pytest

from backend.services.eink.pillow import drawings, front_page, grey_days
from backend.services.eink.pillow.palette import get_palette
from backend.services.eink.pillow.render_ctx import build_render_context
from backend.services.eink.sky_position import sun_at
from backend.tests import front_page_drawings
from backend.tests.front_page_house import ZONE, House

REAL = os.environ.get("EINK_TEST_DRAWINGS", "")
NOON = datetime(2027, 1, 12, 12, 0, tzinfo=ZONE)
QUARTER = timedelta(minutes=15)


@pytest.fixture(scope="session")
def pristine(tmp_path_factory):
    return front_page_drawings.add_grey(
        front_page_drawings.make(tmp_path_factory.mktemp("grey") / "drawings"))


@pytest.fixture
def folder(tmp_path, pristine):
    """A folder to damage at will. It leaves out the shadows, which no grey day needs."""
    return shutil.copytree(pristine, tmp_path / "drawings",
                           ignore=shutil.ignore_patterns("shadows"))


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


def _choose(folder, when: datetime, sky: str = "cloudy", **kw):
    shape = House(when, sky=sky).shape()
    return grey_days.choose(shape, _context(shape), drawings.load(str(folder)), **kw)


def _set(folder, house: House) -> front_page.Sheet:
    shape = house.shape()
    return front_page.set_page(shape, _context(shape), drawings.load(str(folder)))


def _rewrite(folder, change) -> None:
    book = copy.deepcopy(front_page_drawings.GREY_BOOK)
    change(book)
    path = folder / drawings.GREY_PAGES
    path.write_text(json.dumps(book))
    os.utime(path, ns=(1, 1))


# ── Whose turn it is ───────────────────────────────────────────────────


def test_the_three_pages_take_turns_every_quarter_hour(folder):
    kinds = [_choose(folder, NOON + QUARTER * i).kind for i in range(12)]
    assert sorted(kinds[:3]) == ["above", "cartoon", "hiding"]
    assert kinds == kinds[:3] * 4
    for minute in (1, 7, 14):
        assert _choose(folder, NOON + timedelta(minutes=minute)).kind == kinds[0]


@pytest.mark.parametrize("sky, shown", [
    ("cloudy", True), ("fog", True), ("rainy", True), ("pouring", True), ("lightning-rainy", True),
    ("snowy", False), ("sunny", False), ("partlycloudy", False), ("", False), ("unknown", False)])
def test_only_a_grey_sky_brings_them_out(folder, sky, shown):
    assert (_choose(folder, NOON, sky) is not None) is shown


def test_they_wait_for_daylight_and_for_the_machines(folder, words):
    _set(folder, House(NOON.replace(hour=20), sky="cloudy"))
    assert any(w.startswith("Lights on") for w in words)
    words.clear()
    _set(folder, House(NOON, sky="cloudy").washing())
    assert "Washer" in words and not {"Still", "Lost:", "Sunny,"} & set(words)


def test_a_waiting_wash_keeps_its_line_and_the_cartoon_steps_aside(folder, words):
    for i in range(6):
        words.clear()
        _set(folder, House(NOON + QUARTER * i, sky="cloudy").washed(200))
        assert "Washer" in words and "since" in words
        assert not any(w.startswith("\u201cIt isn") or w.startswith("Last time") for w in words)
    kinds = [_choose(folder, NOON + QUARTER * i, captioned=False).kind for i in range(4)]
    assert kinds in (["hiding", "above"] * 2, ["above", "hiding"] * 2)


# ── What each one says ─────────────────────────────────────────────────


def _of_kind(folder, kind: str, sky: str = "cloudy", start: datetime = NOON, count: int = 6):
    pages = [_choose(folder, start + QUARTER * i, sky) for i in range(3 * count)]
    return [p for p in pages if p.kind == kind]


def test_a_cartoon_only_says_what_is_true_now(folder):
    wet = {p.caption for p in _of_kind(folder, "cartoon", "rainy")}
    dry = {p.caption for p in _of_kind(folder, "cartoon")}
    assert wet == {"\u201cIt's wet out.\u201d", "\u201cI've seen drier.\u201d",
                   "\u201cGood afternoon.\u201d"}
    assert dry == {"\u201cIt isn't wet out.\u201d", "\u201cGood afternoon.\u201d"}
    morning = _of_kind(folder, "cartoon", start=NOON.replace(hour=8, minute=30), count=3)
    assert "\u201cGood morning.\u201d" in {p.caption for p in morning}


def test_a_cartoon_window_shows_the_weather(folder):
    front_page_drawings._mask(folder / "grey" / "cartoon-hall-wet.png", drawings.PICTURE_SIZE)
    front_page_drawings._mask(folder / "grey" / "cartoon-porch-wet.png", drawings.PICTURE_SIZE)
    assert all(p.ink.getbbox() is None for p in _of_kind(folder, "cartoon", "pouring"))
    assert all(p.ink.getbbox() for p in _of_kind(folder, "cartoon", "fog"))


def test_the_hiding_place_is_new_each_time_and_then_told(folder):
    turns = _of_kind(folder, "hiding", count=5)
    assert len({p.ink.tobytes() for p in turns}) == 5, "a place came back early"
    for turn, after in zip(turns, turns[1:]):
        number = turn.caption.removeprefix("Hint ").removesuffix(".")
        assert after.aside == f"Last time: place {number}."


def test_each_day_has_its_own_order_of_places(folder):
    days = [[p.caption for p in _of_kind(folder, "hiding", start=NOON + timedelta(days=d), count=5)]
            for d in range(6)]
    assert all(sorted(day) == sorted(days[0]) for day in days)
    assert len({tuple(day) for day in days}) > 1


def test_the_clue_gets_warmer_after_noon(folder):
    morning = _of_kind(folder, "hiding", start=NOON.replace(hour=9), count=1)[0]
    assert morning.caption.startswith("Floor ")
    assert _of_kind(folder, "hiding", count=1)[0].caption.startswith("Hint ")


def test_a_page_brings_its_own_quote_every_other_time(folder):
    lost = [p.quote for p in _of_kind(folder, "hiding", count=6)]
    assert [bool(q) for q in lost] in ([True, False] * 3, [False, True] * 3)
    assert all(p.quote is None for p in _of_kind(folder, "above")), "a line for June in January"


def test_nothing_repeats_until_everything_has_run(folder):
    heads = [p.headline for p in _of_kind(folder, "hiding", count=8)]
    assert all(a != b for a, b in zip(heads, heads[1:]))


# ── The sun behind the cloud ───────────────────────────────────────────


@pytest.mark.parametrize("month", [1, 3, 6, 10, 12])
def test_the_hidden_sun_crosses_the_picture_from_left_to_right(folder, month, monkeypatch):
    spots = []
    monkeypatch.setattr(front_page.Sheet, "dot",
                        lambda self, x, y, r, ink=1: spots.append((x, y)) if r == 24 else None)
    for hour in range(9, 16):
        for page_time in (datetime(2027, month, 15, hour, tzinfo=ZONE) + QUARTER * i for i in range(3)):
            if _choose(folder, page_time).kind == "above":
                _set(folder, House(page_time, sky="cloudy"))
    assert len(spots) == 7
    assert [x for x, _ in spots] == sorted(x for x, _ in spots)
    left, top = front_page.PICTURE_X, front_page.PICTURE_Y
    assert all(left + 42 < x < left + 496 - 26 and y - 42 > top for x, y in spots)


def test_the_height_is_the_real_one(folder):
    page = _of_kind(folder, "above", count=1)[0]
    times = [NOON + QUARTER * i for i in range(3)]
    heights = {round(sun_at(t, front_page_drawings.LATITUDE, front_page_drawings.LONGITUDE).elevation)
               for t in times}
    assert page.caption in {f"The sun is {h}\u00b0 high." for h in heights}
    assert page.aside == "Sunset 4:33."


def _forecast(daily=(), hourly=()) -> dict:
    return {"weather": {"state": "cloudy", "forecast": {
        "daily": [{"datetime": f"2027-01-{d}", "condition": c} for d, c in daily],
        "hourly": [{"datetime": f"2027-01-{when}-05:00", "condition": c} for when, c in hourly]}}}


@pytest.mark.parametrize("forecast, said", [
    ({}, ""),
    (_forecast(daily=[(12, "sunny"), (13, "rainy")]), ""),
    (_forecast(daily=[(12, "cloudy"), (13, "partlycloudy")]), "Down here, not before tomorrow."),
    (_forecast(daily=[(13, "rainy"), (14, "fog"), (15, "sunny")]), "Down here, not before Friday."),
    (_forecast(daily=[(d, "rainy") for d in range(13, 19)]), "Down here, not this week."),
    (_forecast(daily=[(d, "rainy") for d in range(13, 19)] + [(19, "sunny")]),
     "Down here, not this week."),
    (_forecast(daily=[(13, "sunny")], hourly=[("12T11:00:00", "sunny"), ("12T14:00:00", "sunny"),
                                              ("12T15:00:00", "partlycloudy")]),
     "Down here, by about 2 PM."),
    (_forecast(daily=[(14, "sunny")], hourly=[("12T13:00:00", "partlycloudy"), ("12T14:00:00", "cloudy"),
                                              ("12T15:00:00", "sunny"), ("12T16:30:00", "sunny")]),
     "Down here, not before Thursday."),
    (_forecast(hourly=[("12T19:00:00", "clear"), ("13T10:00:00", "sunny")]), ""),
])
def test_the_forecast_says_when_the_sun_is_back(folder, forecast, said):
    context = _context(House(NOON, sky="cloudy").shape())
    assert grey_days.next_sun(forecast, context, drawings.load(str(folder))) == said


# ── Enough of everything ───────────────────────────────────────────────


@pytest.mark.skipif(not REAL, reason="EINK_TEST_DRAWINGS names no folder")
@pytest.mark.parametrize("month, sky", [(1, "cloudy"), (3, "rainy"), (6, "cloudy"), (6, "fog"),
                                        (6, "rainy"), (9, "cloudy"), (12, "rainy")])
def test_no_picture_comes_twice_in_a_day(month, sky):
    store = drawings.load(REAL)
    for day in range(10, 20):
        seen = []
        for i in range(96):
            when = datetime(2027, month, day, 0, 5, tzinfo=ZONE) + QUARTER * i
            if sun_at(when, store.latitude, store.longitude).elevation >= drawings.LOWEST_SUN:
                seen.append(_choose(REAL, when, sky).ink.tobytes())
        assert len(seen) > 25
        assert len(set(seen)) == len(seen), f"{day}/{month}, {sky}"


# ── When something is wrong with the folder ────────────────────────────


def test_an_unreadable_picture_gives_its_turn_to_the_next_page(folder):
    turn = next(NOON + QUARTER * i for i in range(3)
                if _choose(folder, NOON + QUARTER * i).kind == "above")
    (folder / "grey" / "above-sit-cloud-ink.png").write_bytes(b"not a picture")
    os.utime(folder / drawings.MANIFEST, ns=(1, 1))
    assert _choose(folder, turn).kind == "cartoon"


@pytest.mark.parametrize("contents", ["", "[]", "{}", '{"version": 99}',
                                      '{"version": 1}', '{"version": 1, "minutes": 0, "pages": []}',
                                      '{"version": 1, "minutes": 15, "pages": [{"kind": "crossword"}]}'])
def test_pages_that_cannot_be_read_leave_the_plain_picture(folder, words, contents):
    path = folder / drawings.GREY_PAGES
    path.write_text(contents)
    os.utime(path, ns=(1, 1))
    _set(folder, House(NOON, sky="cloudy"))
    assert "Too grey for a shadow. Sunset 4:33." in words


def test_a_folder_without_grey_pages_is_as_it_was(tmp_path, words):
    folder = front_page_drawings.make(tmp_path / "older")
    assert drawings.load(str(folder)).grey is None
    _set(folder, House(NOON, sky="cloudy"))
    assert "Too grey for a shadow. Sunset 4:33." in words


def test_new_words_are_noticed_without_a_restart(folder):
    assert _of_kind(folder, "above", count=1)[0].caption.startswith("The sun is ")
    _rewrite(folder, lambda book: book["pages"][2].update(captions=["New words."]))
    assert _of_kind(folder, "above", count=1)[0].caption == "New words."


# ── Every word there is ────────────────────────────────────────────────


@pytest.mark.parametrize("source", ["stand-ins", "real"])
def test_every_page_has_its_picture_and_every_word_fits(folder, source):
    if source == "real":
        if not REAL or not os.path.exists(os.path.join(REAL, drawings.GREY_PAGES)):
            pytest.skip("EINK_TEST_DRAWINGS names no folder with grey-day pages")
        folder = REAL
    store = drawings.load(str(folder))
    book = {page["kind"]: page for page in store.grey["pages"]}
    cartoon, hiding, above = book["cartoon"], book["hiding"], book["above"]
    pictures = [f"{s['picture']}-{sky}" for s in cartoon["scenes"] for sky in ("dry", "wet")]
    pictures += [p["picture"] for p in hiding["places"]]
    pictures += [f"{p['picture']}-{sky}-{part}" for p in above["pictures"]
                 for sky in ("cloud", "fog") for part in ("ink", "cover")]
    for name in pictures:
        assert store.mask(f"grey/{name}.png").size == drawings.PICTURE_SIZE, name

    room, face = front_page.PICTURE_W, front_page.italic
    for scene in cartoon["scenes"]:
        for line in scene["lines"]:
            assert face(16).getlength(f"\u201c{line['text']}\u201d") <= room, line
    longest = max((page["answer"] for page in hiding["places"]), key=len)
    for place in hiding["places"]:
        for clue in (place["floor"], place["hint"]):
            both = clue + hiding["last"].format(answer=longest)
            assert face(16).getlength(both) <= room - 16, clue

    decks = [cartoon["deck"].format(where=max((s["where"] for s in cartoon["scenes"]), key=len)),
             above["deck"].format(sun="Down here, not before Wednesday.")]
    own = [quote for page in book.values() for quote in page["quotes"]]
    own.append({"text": "The longest line the hourly quote may ever be runs to one hundred and "
                        "eighty characters, which is about this long, and it has to sit "
                        "comfortably beside the longest headline.", "byline": "A Rather Long Name"})
    for page in book.values():
        for head in page["heads"]:
            for quote in own:
                for deck in [head["deck"]] if "deck" in head else decks:
                    line = {"kind": "quote", "text": quote["text"], "byline": quote["byline"]}
                    upright, slanted = head["head"]
                    set_as = front_page._column(front_page.Sheet(), (upright, f" {slanted}", deck), line)
                    assert set_as["quote"] >= 15 and set_as["headline"] >= 30, (head, quote)


@pytest.mark.parametrize("source", ["stand-ins", "real"])
def test_nothing_leaves_its_place_all_day_in_any_season(folder, source):
    if source == "real" and not REAL:
        pytest.skip("EINK_TEST_DRAWINGS names no folder")
    folder = REAL if source == "real" else folder
    for month, sky in ((1, "cloudy"), (4, "rainy"), (6, "fog"), (9, "pouring"), (12, "cloudy")):
        for i in range(0, 44):
            when = datetime(2027, month, 9 + i % 7, 7, 10, tzinfo=ZONE) + QUARTER * i
            ink = _set(folder, House(when, sky=sky)).ink
            for box in ((0, 102, 800, 106), (20, 436, 780, 439), (0, 104, 6, 438),
                        (784, 104, 800, 438), (522, 104, 531, 438)):
                assert ink.crop(box).getbbox() is None, (when, sky, box)
