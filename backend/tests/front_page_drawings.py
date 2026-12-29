"""A stand-in drawings folder: plain boxes in the real files' places, sizes and format.

The real drawings show a home and are never committed, so tests make their own. The masks
are simple, but the manifest is the one ``scripts/eink_drawings/build.py`` writes.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

from backend.services.eink import ha_client as hc
from backend.services.eink.pillow import drawings

SIZES = {"L": (250, 234), "M": (240, 214), "S": (162, 170), "XL": drawings.PICTURE_SIZE}
LATITUDE, LONGITUDE = 42.36, -71.06


def _mask(path: Path, size: tuple[int, int], *boxes: tuple[int, int, int, int]) -> None:
    image = Image.new("1", size)
    pen = ImageDraw.Draw(image)
    for box in boxes:
        pen.rectangle(box, fill=1)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def _picks(path: Path, size: tuple[int, int], boxes: list[tuple[int, int, int, int]]) -> None:
    image = Image.new("L", size)
    pen = ImageDraw.Draw(image)
    for i, box in enumerate(boxes):
        pen.rectangle(box, fill=i + 1)
    image.save(path)


def make(folder: Path) -> Path:
    """Write a complete folder and return it."""
    picture, (w, h) = drawings.PICTURE_SIZE, drawings.PICTURE_SIZE
    house = (180, 60, 420, 180)
    folder.mkdir(parents=True, exist_ok=True)
    areas = sorted(hc._ROOM_LIGHTS)
    marks, picks = {}, {}
    windows = [(10 + 16 * i, 100, 20 + 16 * i, 112) for i in range(len(areas))]

    for name in ("day-plain", "day-rain", "day-snow", "north-body", "east-body", "gone",
                 "night-rain", "night-snow", "house-laundry-day", "house-laundry-night",
                 "house-kitchen-day", "house-kitchen-night"):
        _mask(folder / f"{name}.png", picture, house)
    for name in ("night", "house-laundry", "house-kitchen"):
        picks[name] = areas
        _picks(folder / f"{name}-picks.png", picture, windows)

    for room, kinds in (("laundry", ["dryer", "washer"]), ("kitchen", ["dishwasher"]),
                        ("sauna", ["sauna"])):
        for tag in ("XL", "M", "S") if room == "sauna" else ("L", "M", "S"):
            name, (rw, rh) = f"{room}-{tag}", SIZES[tag]
            r = rh * 0.12
            _mask(folder / f"{name}.png", (rw, rh), (4, rh // 3, rw - 6, rh // 3 + 2),
                  (4, rh - 8, rw - 6, rh - 6))
            faces = {}
            for i, kind in enumerate(kinds):
                x, y = rw * (i + 1) / (len(kinds) + 1), rh * 0.65
                faces[kind] = tuple(round(v) for v in (x - r, y - r, x + r, y + r))
                marks.setdefault(name, {}).update({
                    f"{kind}-c": [x, y], f"{kind}-r": [x + r, y], f"{kind}-u": [x, y - r]})
            picks[name] = kinds
            _picks(folder / f"{name}-picks.png", (rw, rh), list(faces.values()))
            for a in (0, 1):
                for b in (0, 1):
                    for c in (0, 1):
                        marks[name][f"box-{a}{b}{c}"] = [
                            4 + a * (rw * 0.7) + b * rw * 0.2, rh - 6 - c * rh * 0.7 - b * rh * 0.2]
            marks[name]["roof"] = [rw / 2, rh * 0.3]

    days = []
    for d, declination in enumerate(drawings.DECLINATIONS):
        reach = drawings.slots(declination, LATITUDE)
        for slot in reach:
            _mask(folder / drawings.shadow_file(d, slot), picture, house, (20, 180, 300, 230))
        days.append({"first": reach[0], "last": reach[-1],
                     "east_from": 12 if declination > -10 else None, "points": "1" * len(reach)})
    axes = [[-0.75, -1.6], [-2.0, 0.6], [0.0, -1.35]]
    view = {"pointer": [0, 24, 32], "ground": -2, "origin": [390, 120], "axes": axes}
    gap = [[260, 180], [300, 186], [300, 156], [260, 150]]
    (folder / drawings.MANIFEST).write_text(json.dumps({
        "version": drawings.VERSION, "latitude": LATITUDE, "longitude": LONGITUDE,
        "views": {"north": view, "east": view}, "days": days, "marks": marks, "picks": picks,
        "gaps": {"laundry": gap, "kitchen": gap}}))
    return folder


# Invented pages for a grey day, in the shape of the private ``grey/pages.json``.
GREY_BOOK = {
    "version": drawings.GREY_VERSION, "minutes": 15,
    "pages": [
        {"kind": "cartoon", "deck": "From the cat, {where}.",
         "heads": [{"head": ["Grey, with", "lunch."], "from": 11, "until": 13},
                   {"head": ["Still", "grey."]}, {"head": ["More of", "the same."]}],
         "scenes": [
             {"picture": "cartoon-hall", "where": "in the hall", "lines": [
                 {"text": "It's wet out.", "sky": ["wet"]}, {"text": "I've seen drier.", "sky": ["wet"]},
                 {"text": "It isn't wet out.", "sky": ["dry", "fog"]}]},
             {"picture": "cartoon-porch", "where": "on the porch", "lines": [
                 {"text": "Good morning.", "until": 12}, {"text": "Good afternoon.", "from": 12}]},
             {"picture": "cartoon-roof", "where": "on the roof", "lines": [
                 {"text": "Only in fog.", "sky": ["fog"]}]}],
         "quotes": [{"text": "A line for the cat.", "byline": "Nobody"}]},
        {"kind": "hiding", "last": "Last time: {answer}.",
         "heads": [{"head": ["Lost:", "one cat."], "deck": "Answers to nothing."},
                   {"head": ["Have you", "seen it?"], "deck": "It has seen you."}],
         "places": [{"picture": f"hiding-{n}", "floor": f"Floor {n}.", "hint": f"Hint {n}.",
                     "answer": f"place {n}"} for n in range(5)],
         "quotes": [{"text": "A line for the lost.", "byline": "Nobody"}]},
        {"kind": "above", "deck": "Clear above. {sun}",
         "heads": [{"head": ["Sunny,", "elsewhere."]}],
         "pictures": [{"picture": "above-sit", "perch": [305, 90]}],
         "captions": ["The sun is {height}\u00b0 high."],
         "quotes": [{"text": "A line for June.", "byline": "Nobody", "months": [6]}]},
    ],
}


def add_grey(folder: Path) -> Path:
    """Add the grey-day pages to a folder that ``make`` wrote."""
    picture = drawings.PICTURE_SIZE
    names = ["above-sit-cloud-ink", "above-sit-fog-ink"]
    names += [f"cartoon-{room}-{sky}" for room in ("hall", "porch", "roof") for sky in ("dry", "wet")]
    for name in names:
        _mask(folder / "grey" / f"{name}.png", picture, (180, 160, 420, 260))
    for n in range(5):
        _mask(folder / "grey" / f"hiding-{n}.png", picture, (40 + 60 * n, 40, 60 + 60 * n, 60))
    for sky in ("cloud", "fog"):
        _mask(folder / "grey" / f"above-sit-{sky}-cover.png", picture, (0, 200, 495, 295))
    (folder / drawings.GREY_PAGES).write_text(json.dumps(GREY_BOOK))
    return folder


def _sunny_book() -> dict:
    """Invented sunny pages: two rooms the sun visits in turn, and a few scenes."""
    seasons, suns = [-23.4, 0, 23.4], {}
    for d in range(len(seasons)):
        for step in range(-10, 11):
            suns[f"{d:02d}_{step:+03d}"] = {
                "light": {"den": 30 if step <= 2 else 1, "attic": 25 if step >= 0 else 0},
                "spots": [[f"spot-{room}-{step % 3}", room] for room, here in
                          (("den", step <= 2), ("attic", step >= 0)) if here]}
    return {
        "version": drawings.GREY_VERSION, "minutes": 15,
        "rooms": {"den": ["the den", "in the den"], "attic": ["the attic", "up in the attic"]},
        "pages": [
            {"kind": "shadow"},
            {"kind": "field", "deck": "From the cat, {where}.", "outdoors": [6, 7],
             "heads": [{"head": ["Bright", "enough."]}, {"head": ["Cat's", "out."], "out": True},
                       {"head": ["Cat's", "in."], "out": False},
                       {"head": ["Bright,", "and cold."], "below": 40}],
             "scenes": [
                 *({"picture": f"field-{n}", "where": f"in room {n}", "parts": ["am", "noon", "pm"],
                    "lines": [{"text": f"Line {n}."}, {"text": f"Cold line {n}.", "below": 40}]}
                   for n in range(9)),
                 {"picture": "field-dawn", "where": "outside", "out": True, "parts": ["am"],
                  "lines": [{"text": "Early."}]},
                 {"picture": "field-pond", "where": "in the pond", "out": True, "months": [7],
                  "parts": ["am", "noon", "pm"], "lines": [{"text": "Wet."}]}],
             "quotes": [{"text": "A line for the cat.", "byline": "Nobody"}]},
            {"kind": "spot", "last": "The last of it.", "seasons": seasons, "pace": 5, "suns": suns,
             "heads": [{"head": ["Best", "seat."], "deck": "The sun is {there}."},
                       {"head": ["Warm", "patch."], "deck": "It has found {room}."}],
             "captions": [["Here until {until}.", "Then {next}."]],
             "quotes": [{"text": "A line for the sun.", "byline": "Nobody"}]},
            {"kind": "path", "deck": "A dot an hour.", "horizon": 262, "pictures": ["path-roof"],
             "heads": [{"head": ["The way", "today."]}],
             "captions": [["{length} of daylight.", "{change}"], ["Up {height}\u00b0.", "{peak}"],
                          ["{shade}", "{sunset}"]],
             "change": ["{minutes} less.", "No change.", "{minutes} more."],
             "peak": ["Peaks at {noon}.", "Peaked at {noon}."],
             "shade": ["Short shadow.", "Shadow as tall as you.", "Shadow {times} times you."],
             "quotes": [{"text": "A line for June.", "byline": "Nobody", "months": [6]}]},
        ]}


SUNNY_BOOK = _sunny_book()


def add_sunny(folder: Path) -> Path:
    """Add the sunny pages to a folder that ``make`` wrote."""
    picture, sunny = drawings.PICTURE_SIZE, folder / "sunny"
    for i, name in enumerate([f"field-{n}" for n in range(9)] + ["field-dawn", "field-pond"]):
        for j, part in enumerate(("am", "noon", "pm")):
            _mask(sunny / f"{name}-{part}.png", picture, (20 + 40 * i, 60 + 50 * j, 50 + 40 * i, 90 + 50 * j))
    for i, room in enumerate(("den", "attic")):
        for n in range(3):
            _mask(sunny / f"spot-{room}-{n}.png", picture, (40 + 200 * i, 40 + 60 * n, 120 + 200 * i, 80 + 60 * n))
    _mask(sunny / "path-roof-ink.png", picture, (190, 210, 300, 264))
    _mask(sunny / "path-roof-cover.png", picture, (188, 208, 302, 266))
    (folder / drawings.SUNNY_PAGES).write_text(json.dumps(SUNNY_BOOK))
    return folder
