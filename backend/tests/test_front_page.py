"""The front page's layout in every state, with and without its drawings.

The drawings here are stand-ins from ``front_page_drawings``. To run the layout tests on the
real ones as well, name their folder in ``EINK_TEST_DRAWINGS``.
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from backend.config import get_settings
from backend.services.eink import ha_client as hc
from backend.services.eink import last_heard
from backend.services.eink.pillow import drawings, flavor, front_page, render
from backend.services.eink.pillow.palette import get_palette
from backend.services.eink.pillow.render import render_eink_image
from backend.services.eink.pillow.render_ctx import build_render_context
from backend.services.eink.sky_position import sun_at
from backend.services.terminal import renderer
from backend.services.terminal.variants import BW_800
from backend.tests import front_page_drawings
from backend.tests.front_page_house import AFTERNOON, EVENING, ZONE, House

REAL = os.environ.get("EINK_TEST_DRAWINGS", "")
# As long as the hourly quote is allowed to be.
LONGEST = ("The longest line the hourly quote may ever be runs to one hundred and eighty characters, "
           "which is about this long, and it has to sit comfortably beside the longest headline.")
JUNE = datetime(2027, 6, 21, 15, 20, tzinfo=ZONE)


def _gone(**extra) -> dict:
    return {**hc.unavailable_ha_shape(fetched_at=EVENING), **extra}


STATES = {
    "quiet_day": lambda: House(AFTERNOON).shape(),
    "quiet_summer_afternoon": lambda: House(JUNE, outside=84).shape(),
    "quiet_grey_day": lambda: House(AFTERNOON, sky="cloudy").shape(),
    "quiet_rain": lambda: House(AFTERNOON, sky="pouring").shape(),
    "quiet_snow": lambda: House(AFTERNOON, sky="snowy").shape(),
    "quiet_night": lambda: House().shape(),
    "quiet_wet_night": lambda: House(sky="rainy", lights=()).shape(),
    "washer": lambda: House(AFTERNOON).washing().shape(),
    "washer_done": lambda: House().washed(35).shape(),
    "washer_done_long_ago": lambda: House().washed(200).shape(),
    "washer_dryer": lambda: House().washing(left=52).drying().shape(),
    "washer_waits_for_dryer": lambda: House().drying("cooling", since=50).washed(12).shape(),
    "washer_dryer_dishwasher": lambda: House().washing().drying().dishes().shape(),
    "dishwasher": lambda: House(AFTERNOON).dishes(left=131).shape(),
    "dishes_done": lambda: House().dishes("finished", left=None).shape(),
    "sauna": lambda: House().sauna().shape(),
    "sauna_no_forecast": lambda: House().sauna(forecast=False).shape(),
    "sauna_ready": lambda: House().sauna(172, ready_ago=5).shape(),
    "sauna_wash": lambda: House().sauna(118, left=37).washing(left=26).shape(),
    "everything": lambda: (House().sauna().washed(12).drying("cooling", since=50).dishes()
                           .pool().shape()),
    "everything_wants_someone": lambda: (House().sauna(172, ready_ago=5).washed(8).dried(20)
                                         .dishes("finished", left=None).shape()),
    "paused_and_reserved": lambda: (House().washing("pause").dishes("delayedstart", left=300)
                                    .shape()),
    "error": lambda: House().set(hc._WASHER_STATUS, "error").drying().shape(),
    "washer_lost": lambda: House().silent(hc._WASHER_STATUS, "rinsing", 18).shape(),
    "sauna_lost": lambda: House().silent(hc._SAUNA_ID, "heat", 18).shape(),
    "brief_silence": lambda: House().silent(hc._WASHER_STATUS, "rinsing", 2).shape(),
    "deep_cold": lambda: House(datetime(2026, 9, 30, 18, 40, tzinfo=ZONE), sky="partlycloudy",
                               outside=-12).shape(),
    "unavailable": lambda: _gone(lastHeard="2026-12-29T00:52:00+00:00"),
    "unavailable_since_when": lambda: _gone(),
}


@pytest.fixture(scope="session")
def stand_ins(tmp_path_factory):
    return str(front_page_drawings.make(tmp_path_factory.mktemp("drawings")))


@pytest.fixture(params=["stand-ins", "none", "real"])
def folder(request, stand_ins):
    if request.param == "real" and not REAL:
        pytest.skip("EINK_TEST_DRAWINGS names no folder")
    return {"stand-ins": stand_ins, "none": "", "real": REAL}[request.param]


@pytest.fixture
def spy(monkeypatch):
    """Records every run of type and every quote set on the page."""
    seen = SimpleNamespace(type=[], quotes=[])
    text, quote = front_page.Sheet.text, front_page._set_quote

    def record_text(self, x, y, words, font, **kw):
        wide = front_page.width(words, font, kw.get("tracking", 0))
        left = x - {"l": 0, "r": 1, "m": 0.5}[kw.get("align", "l")] * wide
        box = font.getbbox(words, anchor="ls")
        seen.type.append((words, left + min(0, box[0]), y + box[1], left + wide, y + box[3]))
        return text(self, x, y, words, font, **kw)

    def record_quote(sheet, x, y, room, height, line, body):
        seen.quotes.append((line, body))
        return quote(sheet, x, y, room, height, line, body)

    monkeypatch.setattr(front_page.Sheet, "text", record_text)
    monkeypatch.setattr(front_page, "_set_quote", record_quote)
    return seen


def _set(shape: dict, folder: str) -> front_page.Sheet:
    ctx = build_render_context(shape, get_palette("front_page", "bw"), tz_name="America/New_York")
    return front_page.set_page(shape, ctx, drawings.load(folder))


def _bare(sheet: front_page.Sheet, box: tuple[int, int, int, int]) -> bool:
    return sheet.ink.crop(box).getbbox() is None


def _whole(line: dict, lines: list[str]) -> bool:
    return " ".join(lines).replace("\u00a0", " ") == front_page._quote_words(line).replace(
        "\u00a0", " ")


# ── Layout ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("words", ["hourly", "longest"])
def test_every_state_keeps_to_its_place_with_a_whole_quote(state, words, folder, spy):
    shape = STATES[state]()
    if words == "longest":
        shape["dashboardSnippet"] = {"kind": "quote", "text": LONGEST,
                                     "byline": "Someone With A Rather Long Name"}
    sheet = _set(shape, folder)

    assert _bare(sheet, (0, 102, 800, 106)), "ink between the masthead and the page"
    assert _bare(sheet, (20, 436, 780, 439)), "ink on the strip's rule"
    assert _bare(sheet, (0, 104, 6, 438)) and _bare(sheet, (784, 104, 800, 438)), "ink in a margin"
    if folder:
        assert _bare(sheet, (522, 104, 531, 438)), "the picture and the column touch"
    for run, left, top, right, bottom in spy.type:
        assert left >= 0 and top >= 0 and right <= 785 and bottom <= 480, f"{run!r} leaves the page"
    (line, (size, lines)), = spy.quotes
    assert size >= 15 and _whole(line, lines)


def test_the_longest_headlines_still_leave_room_for_the_longest_quotes():
    words = dict(finish="11:58 PM", remaining="1h12m", relative="in 1h", cycle_no=999, kwh="12.0",
                 program="Auto 45-65", progress=88, weekday="Wednesday", daypart="late-night",
                 ready="11:58 PM", ready_in="1 h 12 min", ready_f=165, room="142°", to_go=23,
                 status="3 of 3 elements on; door closed.")
    fill = flavor._safe_format
    heads = {(fill(v.head_pre, words), fill(v.head_italic, words), fill(v.deck, words))
             for table in (flavor.WASHER_VARIANTS, flavor.DRYER_VARIANTS, flavor.DISHWASHER_VARIANTS)
             for variants in table.values() for v in variants}
    heads |= {(a, b, fill(max(decks, key=len), words))
              for tiers, decks in ((flavor._WASHER_DONE, flavor._WASHER_DONE_DECKS),
                                   (flavor._DRYER_DONE, flavor._DRYER_DONE_DECKS))
              for _, pool in tiers for a, b in pool}
    heads |= {(fill(a, words), fill(b, words), fill(max(flavor._SAUNA_READY_DECKS, key=len), words))
              for a, b in flavor._SAUNA_HEADS + flavor._SAUNA_READY_HEADS}
    quotes = sorted(flavor.FALLBACK_QUOTES, key=lambda q: -len(q["text"]))[:2]
    quotes.append({"text": LONGEST, "byline": "Someone With A Rather Long Name"})
    heads |= {(a, b, max(flavor._CALM_DECKS, key=len))
              for a, b in flavor._CALM_HEADS + flavor._CALM_EVENING_HEADS + flavor._CALM_IDLE_HEADS}
    assert len(heads) > 140 and 170 < len(LONGEST) <= 180
    for head in heads:
        for quote in quotes:
            line = {"kind": "quote", **quote}
            chosen = front_page._column(front_page.Sheet(), head, line)
            _, lines = front_page._quote_lines(
                line, front_page.COLUMN_W - 8, 400, chosen["quote"], largest=chosen["quote"])
            assert chosen["quote"] >= 15 and _whole(line, lines), head


def test_a_quote_beyond_any_limit_is_cut_and_marked(spy, stand_ins):
    shape = STATES["everything"]()
    shape["dashboardSnippet"] = {"kind": "quote", "text": "word " * 200, "byline": "A"}
    sheet = _set(shape, stand_ins)
    assert spy.quotes[0][1][1][-1].endswith("\u2026\u201d")
    assert _bare(sheet, (522, 436, 780, 439))


def test_an_observation_stands_upright_without_quotation_marks(spy, stand_ins):
    shape = House(AFTERNOON).shape(quote=("The rain has stopped.", "house notes"), kind="observation")
    _set(shape, stand_ins)
    assert spy.quotes[0][1][1] == ["The rain has", "stopped."]


# ── The masthead and the strip ─────────────────────────────────────────


def _words(spy) -> list[str]:
    return [run[0] for run in spy.type]


def test_the_clock_and_the_outside_reading_are_in_the_masthead(spy, stand_ins):
    _set(House(AFTERNOON, outside=31).shape(), stand_ins)
    assert {"2:10", "PM", "31°", "CAMBRIDGE", "SATURDAY, JANUARY 2",
            "The afternoon edition"} <= set(_words(spy))


def test_the_strip_gives_the_next_three_days_and_two_rooms(spy, stand_ins):
    _set(House(AFTERNOON).shape(), stand_ins)
    words = _words(spy)
    assert [w for w in ("Sat", "Sun", "Mon", "Tue") if w in words] == ["Sun", "Mon", "Tue"]
    assert {"51°/38°", "Nursery", "68°", "Primary", "65°"} <= set(words)


def test_a_heating_pool_takes_the_last_cell_until_it_is_nearly_there(spy, stand_ins):
    _set(House().pool(78, 83).shape(), stand_ins)
    assert "Pool" in _words(spy) and "Primary" not in _words(spy)
    spy.type.clear()
    _set(House().pool(82.5, 83).shape(), stand_ins)
    assert "Primary" in _words(spy) and "Pool" not in _words(spy)


def test_missing_readings_are_dashes(spy, stand_ins):
    house = House(AFTERNOON).set(hc._TEMP_NURSERY, "unavailable")
    _set(house.shape(), stand_ins)
    assert "\u2014" in _words(spy)


# ── The picture ────────────────────────────────────────────────────────


def test_the_page_turns_with_the_minute():
    shape = House(AFTERNOON).shape()
    later = {**shape, "fetchedAt": (AFTERNOON + timedelta(minutes=1)).isoformat()}
    assert render._ha_hash(shape, minute=True) != render._ha_hash(later, minute=True)
    assert render._ha_hash(shape) == render._ha_hash(later)  # other designs keep their cache


@pytest.mark.parametrize("sky, said", [
    ("sunny", "The roof\u2019s shadow points at the hour. Sunset 4:23."),
    ("cloudy", "Too grey for a shadow. Sunset 4:23."),
    ("snowy", "Too grey for a shadow. Sunset 4:23."),
])
def test_only_a_clear_sky_gets_a_shadow(spy, stand_ins, sky, said):
    _set(House(AFTERNOON, sky=sky).shape(), stand_ins)
    assert said in _words(spy)


def test_summer_afternoons_are_seen_from_the_east_by_the_chimney(spy, stand_ins):
    _set(House(JUNE).shape(), stand_ins)
    assert any(w.startswith("The chimney\u2019s shadow") for w in _words(spy))


def test_hours_are_marked_only_for_the_side_in_view(spy, stand_ins):
    _set(House(JUNE.replace(hour=9)).shape(), stand_ins)
    morning = {w for w in _words(spy) if w.isdigit() and len(w) < 3}
    spy.type.clear()
    _set(House(JUNE.replace(hour=17)).shape(), stand_ins)
    evening = {w for w in _words(spy) if w.isdigit() and len(w) < 3}
    assert morning and not morning & evening


@pytest.mark.parametrize("lights, said", [
    ((), "Every light is off. Sunrise 7:12."),
    (("light.kitchen",), "Lights on in one room. Sunrise 7:12."),
    (("light.kitchen", "light.gym"), "Lights on in two rooms. Sunrise 7:12."),
])
def test_the_night_page_counts_the_lights(spy, stand_ins, lights, said):
    _set(House(lights=lights).shape(), stand_ins)
    assert any(w.startswith(said[:-3]) for w in _words(spy))


def test_only_lit_rooms_are_drawn_at_night(stand_ins):
    dark = _set(House(sky="cloudy", lights=()).shape(), stand_ins).ink
    lit = _set(House(sky="cloudy", lights=("light.kitchen",)).shape(), stand_ins).ink
    column = sorted(hc._ROOM_LIGHTS).index("kitchen")
    at = (front_page.PICTURE_X + 14 + 16 * column, front_page.PICTURE_Y + 105)
    assert dark.getpixel(at) and not lit.getpixel(at)


def test_unknown_lights_are_not_called_off(spy, stand_ins):
    shape = {**House().shape(), "litRooms": None}
    _set(shape, stand_ins)
    assert not any("light" in w.lower() for w in _words(spy))


def test_an_old_wash_is_a_line_under_the_quiet_house(spy, stand_ins):
    _set(House().washed(200).shape(), stand_ins)
    words = _words(spy)
    assert "Washer" in words and "since" in words
    assert not any(w.startswith("Lights on") for w in words)


# ── The drawings folder ────────────────────────────────────────────────


def test_a_missing_folder_sets_the_page_without_a_picture(spy, tmp_path):
    assert drawings.load("") is None
    assert drawings.load(str(tmp_path / "nowhere")) is None
    _set(House().washing().shape(), str(tmp_path / "nowhere"))
    assert "Washer" in _words(spy) and len(spy.quotes) == 1


@pytest.mark.parametrize("manifest", ["", "{}", '{"version": 999}', "[]", '{"version": 1}'])
def test_a_folder_this_code_cannot_read_counts_as_missing(tmp_path, manifest):
    (tmp_path / drawings.MANIFEST).write_text(manifest)
    assert drawings.load(str(tmp_path)) is None


@pytest.mark.parametrize("state, name", [
    ("quiet_night", "night-picks.png"), ("quiet_grey_day", "day-plain.png"),
    ("washer", "laundry-L.png"), ("washer", "house-laundry-day.png"),
    ("washer_done", "house-laundry-picks.png"), ("everything", "sauna-S.png"),
    ("sauna", "sauna-XL.png"), ("unavailable", "gone.png"),
])
def test_one_unreadable_drawing_costs_only_the_picture(tmp_path, spy, state, name):
    folder = front_page_drawings.make(tmp_path / "damaged")
    (folder / name).write_bytes(b"not a picture")
    sheet = _set(STATES[state](), str(folder))
    assert spy.quotes
    assert _bare(sheet, (20, 436, 780, 439))
    x = front_page.COLUMN_X - 20
    assert not _bare(sheet, (x, 110, x + 1, 430)), "the page without a picture has its rule"


def test_a_missing_shadow_shows_the_house_without_one(tmp_path, spy):
    folder = front_page_drawings.make(tmp_path / "few")
    for path in (folder / "shadows").iterdir():
        path.unlink()
    _set(House(AFTERNOON).shape(), str(folder))
    assert "Sunset 4:23." in _words(spy)


def test_replacing_the_folder_is_noticed(tmp_path):
    folder = front_page_drawings.make(tmp_path / "drawings")
    first = drawings.load(str(folder))
    manifest = folder / drawings.MANIFEST
    changed = {**json.loads(manifest.read_text()), "latitude": 10.0}
    manifest.write_text(json.dumps(changed))
    os.utime(manifest, ns=(1, 1))
    assert drawings.load(str(folder)).latitude == 10.0 != first.latitude


def test_each_day_draws_the_nearest_shadow(stand_ins):
    store = drawings.load(stand_ins)
    for month in range(1, 13):
        for hour in range(9, 16):
            sun = sun_at(datetime(2027, month, 21, hour, tzinfo=ZONE), store.latitude,
                         store.longitude)
            day = min(drawings.DECLINATIONS, key=lambda d: abs(d - sun.declination))
            assert abs(day - sun.declination) <= 1.6
            assert store.shadow(sun) is not None
    low = sun_at(datetime(2027, 1, 2, 7, 20, tzinfo=ZONE), store.latitude, store.longitude)
    assert store.shadow(low) is None


# ── Through the service ────────────────────────────────────────────────


def _device(design: str) -> SimpleNamespace:
    return SimpleNamespace(content_config={"design": design})


@pytest.fixture
def service(monkeypatch, stand_ins):
    """The panel renderer with Home Assistant, the quote table and Redis faked."""
    calls = SimpleNamespace(fetches=[], heard=[], shape=House().washing().shape())

    async def fetch(_settings, **kwargs):
        calls.fetches.append(kwargs)
        return calls.shape

    async def no_snippet(_tz):
        return None

    async def remember(user_id, when):
        calls.heard.append((user_id, when))

    async def recall(_user_id):
        return "2026-12-29T00:52:00+00:00"

    monkeypatch.setattr(renderer, "fetch_and_shape", fetch)
    monkeypatch.setattr(renderer, "get_current_snippet_dict", no_snippet)
    monkeypatch.setattr(renderer.last_heard, "remember", remember)
    monkeypatch.setattr(renderer.last_heard, "recall", recall)
    monkeypatch.setattr(get_settings(), "eink_drawings_path", stand_ins)
    render._cache.clear()
    return calls


def _bmp(design: str) -> bytes:
    settings = SimpleNamespace(user_id=7, timezone="America/New_York")
    body, _ = asyncio.run(renderer.render_dashboard_bmp(
        BW_800, device=_device(design), settings=settings))
    return body


def test_a_panel_set_to_the_front_page_gets_it(service):
    body = _bmp("front_page")
    assert len(body) == BW_800.bytes_total
    assert service.fetches == [{"machine_history": True}]
    assert service.heard == [(7, service.shape["fetchedAt"])]


def test_other_designs_ask_home_assistant_for_nothing_new(service):
    front = _bmp("front_page")
    service.fetches.clear(), service.heard.clear()
    assert _bmp("editorial") != front
    assert (service.fetches, service.heard) == ([{}], [])


def test_the_front_page_is_off_until_a_panel_asks_for_it():
    assert renderer._resolve_design(SimpleNamespace(content_config={})) == "editorial"
    assert renderer._resolve_design(None) == "editorial"


def test_a_silent_house_says_when_it_was_last_heard(service, spy):
    service.shape = None
    assert len(_bmp("front_page")) == BW_800.bytes_total
    assert "Last heard from on Monday, December 28." in _words(spy)


def test_a_house_heard_from_today_gives_the_time(spy, stand_ins):
    _set(STATES["unavailable"](), stand_ins)
    assert "Last heard from at 7:52 PM." in _words(spy)


def test_the_front_page_renders_when_the_folder_is_missing(service, monkeypatch):
    monkeypatch.setattr(get_settings(), "eink_drawings_path", "/nowhere")
    assert len(_bmp("front_page")) == BW_800.bytes_total


def test_colour_panels_get_the_same_page_in_ink():
    image = render_eink_image("front_page", "six", House().shape(), tz_name="America/New_York",
                              use_cache=False)
    assert {color for _, color in image.getcolors()} == {(255, 255, 255), (17, 17, 17)}


def test_last_heard_never_raises_when_redis_is_down(monkeypatch):
    def broken():
        raise ConnectionError("no redis")

    monkeypatch.setattr(last_heard, "_client", broken)
    asyncio.run(last_heard.remember(7, "2026-12-29T00:52:00+00:00"))
    assert asyncio.run(last_heard.recall(7)) is None
