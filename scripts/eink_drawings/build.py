#!/usr/bin/env python3
"""Build the front page's drawings of the house from its Blender model.

    .venv/bin/python scripts/eink_drawings/build.py \
        --model /path/to/house.blend --latitude 00.00 --longitude -00.00 --out FOLDER

The drawings show a real home. Keep FOLDER out of Git, and copy it to the folder that
``EINK_DRAWINGS_PATH`` names on the server. ``scene.py`` draws the raw passes in Blender; this
script inks them, packs them as 1-bit PNGs and writes the manifest the renderer reads. The
new folder replaces the old one only when everything has been built and read back.

The grey-day and sunny pages are drawn elsewhere, because their words and rooms are private.
``--grey`` and ``--sunny`` name their folders, each with its ``pages.json``; without them, those
in FOLDER already are kept.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from backend.services.eink.pillow import drawings  # noqa: E402
from backend.services.eink.sky_position import place_sun  # noqa: E402

PICTURE = drawings.PICTURE_SIZE
# (compass bearing, height) of the viewer. Rooms and the house around them share one view, 23
# degrees off the wall they come out of, and one light from the left.
STREET, STREET_LIGHT = (202, 22), (254, 44)
KITCHEN_WALL, KITCHEN_LIGHT = (292, 22), (344, 44)

DIAL = {
    "north": dict(view=(335, 52), at=(9, 62, 0), width=226, shift=(10, -6), pointer="roof"),
    "east": dict(view=(100, 52), at=(38, 62, 0), width=226, shift=(40, 0), pointer="chimney"),
}
ROOM_SIZES = {"L": (250, 234, 31.6), "M": (240, 214, 29.4), "S": (162, 170, 19.8)}


def jobs(latitude: float, workers: int) -> tuple[list[list[dict]], list[dict]]:
    """Work for each Blender process, and the suns of each stored day."""
    rooms = []
    for tag, (w, h, scale) in ROOM_SIZES.items():
        for room, at, wide in (("laundry", (0.62, 1.75, 2.5), 1), ("kitchen", (0.62, 1.75, 2.5), 1),
                               ("sauna", (1.15, 4.7, 3.75), 1.72)):
            if (room, tag) != ("sauna", "L"):  # the sauna alone gets the whole picture
                rooms.append(dict(name=f"{room}-{tag}", room=room, size=(w, h), at=at,
                                  width=w / scale * wide))
    rooms.append(dict(name="sauna-XL", room="sauna", size=PICTURE, at=(1.0, 4.7, 4.3), width=19.2))
    for job in rooms:
        job.update(view=STREET, line=2, picks=True, suns={"shade": STREET_LIGHT})

    house = [
        dict(name="house-laundry", view=STREET, at=(24, 40, 6), width=122, shift=(142, 4),
             gap="second_floor_laundry_room", without=("olar", "slat", "Dormer", "Awning"),
             suns={"shade": STREET_LIGHT}),
        dict(name="house-kitchen", view=KITCHEN_WALL, at=(15, 50, 6), width=150, shift=(128, -8),
             gap="kitchen", without=("olar", "Dormer"), suns={"shade": KITCHEN_LIGHT}),
        dict(name="night", view=(20, 9), at=(32, 58, 10), width=104),
    ]
    for job in house:
        job.update(size=PICTURE, line=2, picks=True)

    days, shadow_jobs = [], [[] for _ in range(workers)]
    for d, declination in enumerate(drawings.DECLINATIONS):
        reach = drawings.slots(declination, latitude)
        days.append({"first": reach[0], "last": reach[-1],
                     "suns": {s: place_sun(declination, s * drawings.HOUR_STEP, latitude)
                              for s in reach}})
    dials = [dict(name=side, size=PICTURE, line=2, axes=True, without=("olar",),
                  **{k: v for k, v in dial.items() if k != "pointer"})
             for side, dial in DIAL.items()]
    for side in DIAL:
        # A day is only turned east at or after noon, so half the slots need no east drawing.
        wanted = [(f"{d:02d}_{s}", sun) for d, day in enumerate(days)
                  for s, sun in day["suns"].items() if side == "north" or s >= 0]
        for i in range(workers):
            base = next(job for job in dials if job["name"] == side)
            shadow_jobs[i].append({**base, "lines": False, "axes": False,
                                   "suns": dict(wanted[i::workers])})
    return [rooms, house + dials, *shadow_jobs], days


def draw(blender: str, model: str, raw: Path, groups: list[list[dict]]) -> None:
    running = []
    for i, group in enumerate(groups):
        path = raw / f"jobs-{i}.json"
        path.write_text(json.dumps(group))
        log = open(raw / f"blender-{i}.log", "w")
        running.append((i, subprocess.Popen(
            [blender, "-b", model, "--python-exit-code", "1", "-P", str(HERE / "scene.py"),
             "--", str(raw), str(path)], stdout=log, stderr=subprocess.STDOUT)))
    failed = [i for i, process in running if process.wait() != 0]
    if failed:
        tail = (raw / f"blender-{failed[0]}.log").read_text()[-2500:]
        raise SystemExit(f"Blender failed on group {failed[0]}:\n{tail}")


# ── Inking ─────────────────────────────────────────────────────────────


def either(a, b):
    return ImageChops.lighter(a, b)


def both(a, b):
    return ImageChops.darker(a, b)


def solid(lines: Image.Image, shade: Image.Image) -> Image.Image:
    """Lines and shadow in one ink. A line is cut out in white only well inside a shadow, so an
    edge between light and dark never breaks up."""
    deep = shade.filter(ImageFilter.BoxBlur(4)).point(lambda v: 255 if v > 204 else 0)
    return both(either(lines, shade), ImageChops.invert(both(lines, deep)))


def falling(kind: str, keep_off: Image.Image) -> Image.Image:
    """Rain or snow over a picture, clear of what is in `keep_off`."""
    rnd, k = random.Random(8), 4
    w, h = keep_off.size
    sheet = Image.new("L", (w * k, h * k))
    pen = ImageDraw.Draw(sheet)
    for gy in range(0, h, 17):
        for gx in range(0, w, 30):
            x, y = gx + rnd.uniform(0, 22), gy + rnd.uniform(0, 12)
            if kind == "rain":
                pen.line([(x * k, y * k), ((x - 4) * k, (y + 11) * k)], fill=255, width=7)
            else:
                r = rnd.choice((1.6, 2.2, 2.8)) * k
                pen.ellipse([x * k - r, y * k - r, x * k + r, y * k + r], fill=255)
    marks = sheet.resize((w, h), Image.Resampling.BOX).point(lambda v: 255 if v > 127 else 0)
    return both(marks, ImageChops.invert(keep_off.filter(ImageFilter.MaxFilter(9))))


def dashed(lines: Image.Image) -> Image.Image:
    stripes = Image.new("L", lines.size)
    stripes.putdata([255 if (x + y) % 9 < 5 else 0
                     for y in range(lines.height) for x in range(lines.width)])
    return both(lines, stripes)


def pack(raw: Path, out: Path, days: list[dict], latitude: float, longitude: float) -> dict:
    """Ink every pass into `out` and return the manifest."""
    def grey(name: str) -> Image.Image:
        return Image.open(raw / f"{name}.png").convert("L")

    def keep(name: str, mask: Image.Image) -> None:
        path = out / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        mask.convert("1", dither=Image.Dither.NONE).save(path, optimize=True)

    def facts(name: str) -> dict:
        return json.loads((raw / f"{name}.json").read_text())

    marks, picks, gaps, views = {}, {}, {}, {}

    def keep_picks(name: str) -> None:
        picks[name] = facts(name)["picks"]
        grey(f"{name}-picks").save(out / f"{name}-picks.png", optimize=True)

    for path in sorted(raw.glob("*-shade.png")):
        name = path.name.removesuffix("-shade.png")
        lines, body = grey(f"{name}-lines"), grey(f"{name}-body")
        inked = solid(lines, grey(f"{name}-shade"))
        keep_picks(name)
        if name.startswith("house-"):
            p = facts(name)["points"]
            order = (("000", "100", "101", "001") if name == "house-laundry"
                     else ("010", "000", "001", "011"))
            gaps[name.removeprefix("house-")] = [p[key] for key in order]
            keep(f"{name}-day", inked)
            keep(f"{name}-night", both(body, ImageChops.invert(lines)))
        else:
            keep(name, inked)
            marks[name] = facts(name)["points"]
    keep("gone", ImageChops.offset(dashed(grey("house-laundry-lines")), -52, 0))

    keep_picks("night")
    glass = grey("night-picks").point(lambda v: 255 if v else 0)
    for kind in ("rain", "snow"):
        # The house is as dark as the sky, so only its windows need keeping clear.
        keep(f"night-{kind}", falling(kind, glass))

    bodies = {}
    for side, dial in DIAL.items():
        f, bodies[side] = facts(side), grey(f"{side}-body")
        origin = f["points"]["0"]
        views[side] = {
            "pointer": f["pointers"][dial["pointer"]], "ground": f["ground"], "origin": origin,
            "axes": [[f["points"][a][i] - origin[i] for i in (0, 1)] for a in "xyz"]}
        keep(f"{side}-body", bodies[side])
    plain = grey("north-lines")
    keep("day-plain", plain)
    for kind in ("rain", "snow"):
        keep(f"day-{kind}", either(plain, falling(kind, bodies["north"])))

    def tip(side: str, sun) -> tuple[bool, bool]:
        """Whether the pointer's shadow ends in the picture, and whether the house hides it."""
        v = views[side]
        view = drawings.View(tuple(v["pointer"]), v["ground"], tuple(v["origin"]),
                             tuple(tuple(a) for a in v["axes"]))
        x, y = view.shadow_tip(*sun)
        w, h = PICTURE
        inside = 8 < x < w - 8 and 4 < y < h - 24
        hidden = 0 <= x < w and 0 <= y < h and bodies[side].getpixel((int(x), int(y))) > 0
        return inside, hidden

    entries = []
    for d, day in enumerate(days):
        turn = next((s for s, sun in day["suns"].items() if s >= 0 and tip("north", sun)[1]), None)
        points = ""
        for s, sun in day["suns"].items():
            side = "east" if turn is not None and s >= turn else "north"
            inside, hidden = tip(side, sun)
            points += "1" if inside and not hidden else "0"
            keep(drawings.shadow_file(d, s).removesuffix(".png"),
                 solid(grey(f"{side}-lines"), grey(f"{side}-{d:02d}_{s}")))
        entries.append({"first": day["first"], "last": day["last"], "east_from": turn,
                        "points": points})
    return {"version": drawings.VERSION, "latitude": latitude, "longitude": longitude,
            "views": views, "days": entries, "marks": marks, "picks": picks, "gaps": gaps}


def add_pages(folder: Path, new: Path, name: str) -> int:
    """Copy the grey-day or sunny pages in, refusing any picture that isn't a mask of the size."""
    pictures = sorted(folder.glob("*.png"))
    for path in pictures:
        with Image.open(path) as picture:
            if picture.mode != "1" or picture.size != PICTURE:
                raise SystemExit(f"{path} is {picture.mode} {picture.size}, not a 1-bit {PICTURE}")
    book = json.loads((folder / "pages.json").read_text(encoding="utf-8"))
    if book.get("version") != drawings.GREY_VERSION:
        raise SystemExit(f"{folder}/pages.json isn't version {drawings.GREY_VERSION}")
    (new / name).mkdir()
    for path in [*pictures, folder / "pages.json"]:
        shutil.copyfile(path, new / name / path.name)
    return len(pictures)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", required=True, help="the house's .blend file (only read)")
    parser.add_argument("--latitude", required=True, type=float)
    parser.add_argument("--longitude", required=True, type=float)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--grey", type=Path, help="folder of grey-day pages to include")
    parser.add_argument("--sunny", type=Path, help="folder of sunny pages to include")
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--workers", type=int, default=4, help="Blender processes for shadows")
    args = parser.parse_args()

    started = time.monotonic()
    groups, days = jobs(args.latitude, args.workers)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as raw, tempfile.TemporaryDirectory(
            dir=args.out.parent, prefix=".eink-drawings-") as new:
        draw(args.blender, os.path.abspath(args.model), Path(raw), groups)
        manifest = pack(Path(raw), Path(new), days, args.latitude, args.longitude)
        (Path(new) / drawings.MANIFEST).write_text(json.dumps(manifest))
        for name, given in (("grey", args.grey), ("sunny", args.sunny)):
            pages = given or args.out / name
            if given or pages.is_dir():
                print(f"{add_pages(pages, Path(new), name)} {name}-day drawings from {pages}")
        built = drawings.load(new)
        files = sorted(p for p in Path(new).rglob("*.png"))
        if built is None or any(built.mask(str(p.relative_to(new))) is None for p in files):
            raise SystemExit("The new drawings don't read back; the old folder is unchanged.")
        size = sum(p.stat().st_size for p in Path(new).rglob("*") if p.is_file())
        os.chmod(new, 0o755)
        if args.out.exists():
            if not (args.out / drawings.MANIFEST).is_file():
                raise SystemExit(f"{args.out} exists and isn't a drawings folder; not replacing it.")
            shutil.rmtree(args.out)
        shutil.copytree(new, args.out)
    shadows = sum(day["last"] - day["first"] + 1 for day in days)
    print(f"{len(files)} drawings, {shadows} of them shadows, {size / 1e6:.1f} MB in {args.out} "
          f"({time.monotonic() - started:.0f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
